const { Pool } = require("pg");
const { readFileSync } = require("node:fs");
const path = require("node:path");
let pool;

function getPool() {
  if (!process.env.DATABASE_URL) throw new Error("DATABASE_URL is required");
  if (!pool) {
    const connectionString = process.env.DATABASE_URL;
    pool = new Pool({
      connectionString, connectionTimeoutMillis: 10000,
      ssl: !connectionString.includes("sslmode=disable"),
    });
    pool.on("error", err => console.error("PostgreSQL pool error", err.code));
  }
  return pool;
}

async function transaction(work) {
  const client = await getPool().connect();
  try {
    await client.query("BEGIN");
    const result = await work(client);
    await client.query("COMMIT");
    return result;
  } catch (err) {
    await client.query("ROLLBACK");
    throw err;
  } finally {
    client.release();
  }
}

async function ensureTripsTable({ migrateLegacy = false } = {}) {
  const sql = readFileSync(path.join(__dirname, "migrations/002_owned_trips.sql"), "utf8");
  return transaction(async client => {
    if (!migrateLegacy) {
      const { rows } = await client.query("SELECT to_regclass('public.trips') AS existing");
      if (rows[0].existing) {
        // A legacy database requires an explicit, offline migration.
        await client.query("SELECT owner_id, checkpoint_id, database_id, run_id, run_until FROM public.trips LIMIT 0");
        await client.query("SELECT sid, sess, expire FROM public.travel_sessions LIMIT 0");
        return;
      }
    }
    await client.query(sql);
  });
}

function ownerWrite(owner, work) {
  return transaction(async client => {
    await client.query("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", [owner]);
    return work(client);
  });
}

async function listTrips(owner) {
  const result = await getPool().query(
    `SELECT id, thread_id, title, destination, query, created_at FROM public.trips
     WHERE owner_id=$1 ORDER BY created_at DESC, id DESC LIMIT 5`, [owner]);
  return result.rows;
}

async function getTripById(owner, id) {
  const result = await getPool().query(
    `SELECT id, thread_id, title, destination, query, created_at, full_result
     FROM public.trips WHERE owner_id=$1 AND id=$2`, [owner, id]);
  return result.rows[0];
}

function deleteTripById(owner, id) {
  return ownerWrite(owner, async client => {
    const result = await client.query("DELETE FROM public.trips WHERE owner_id=$1 AND id=$2", [owner, id]);
    return result.rowCount === 1;
  });
}

// The lease outlives the runner's ten-minute timeout. A crashed server cannot
// leave a trip locked forever, and only the current lease can publish results.
async function claimTrip({ owner, threadId, databaseId, runId }) {
  const args = [owner, threadId, databaseId];
  const { rows } = await getPool().query(
    `UPDATE public.trips SET run_id=$4, run_until=clock_timestamp()+interval '12 minutes'
     WHERE owner_id=$1 AND thread_id=$2 AND database_id=$3
       AND (run_id IS NULL OR run_until < clock_timestamp()) RETURNING checkpoint_id`,
    [...args, runId]);
  if (rows.length) return { checkpointId: rows[0].checkpoint_id };
  const existing = await getPool().query(
    "SELECT 1 FROM public.trips WHERE owner_id=$1 AND thread_id=$2 AND database_id=$3", args);
  return { busy: existing.rowCount > 0 };
}

async function releaseTrip({ owner, threadId, runId }) {
  await getPool().query(
    "UPDATE public.trips SET run_id=NULL, run_until=NULL WHERE owner_id=$1 AND thread_id=$2 AND run_id=$3",
    [owner, threadId, runId]);
}

function saveTrip({ owner, threadId, databaseId, runId, resume, message }, result, checkpointId) {
  return ownerWrite(owner, async client => {
    const destination = result.destination || "Unknown Destination";
    const title = destination + " • " + new Date().toLocaleDateString("en-US");
    const args = [owner, threadId, databaseId, checkpointId, title, destination, message, result];
    if (resume) {
      const updated = await client.query(
        `UPDATE public.trips SET checkpoint_id=$4, title=$5, destination=$6, query=$7,
         full_result=$8, created_at=clock_timestamp(), run_id=NULL, run_until=NULL
         WHERE owner_id=$1 AND thread_id=$2 AND database_id=$3 AND run_id=$9`, [...args, runId]);
      if (!updated.rowCount) throw new Error("Trip no longer active");
    } else {
      await client.query(
        `INSERT INTO public.trips(owner_id, thread_id, database_id, checkpoint_id, title, destination, query, full_result)
         VALUES ($1,$2,$3,$4,$5,$6,$7,$8)`, args);
    }
    await client.query(
      `DELETE FROM public.trips WHERE owner_id=$1 AND id IN
       (SELECT id FROM public.trips WHERE owner_id=$1 ORDER BY created_at DESC, id DESC OFFSET 5)`, [owner]);
  });
}

module.exports = { getPool, ensureTripsTable, listTrips, getTripById, deleteTripById, claimTrip, releaseTrip, saveTrip };

if (require.main === module && process.argv[2] === "--migrate") {
  require("dotenv").config({ path: path.resolve(__dirname, "../../.env") });
  ensureTripsTable({ migrateLegacy: true })
    .then(() => console.log("Owned trips schema ready"))
    .catch(err => { console.error("Migration failed", err.message); process.exitCode = 1; })
    .finally(() => pool?.end());
}
