/**
 * server/db/trips.js
 *
 * PostgreSQL helper for the trips table.
 * Uses the same DATABASE_URL env var that the Python LangGraph backend uses.
 *
 * Rules enforced here:
 *   - Maximum 5 saved trips per server instance (FIFO cap).
 *   - When a 6th trip is saved, the oldest is automatically deleted.
 *   - Individual trips can be deleted manually via deleteTripById().
 */

const { Pool } = require("pg");

let pool = null;

function getPool() {
  if (!pool) {
    const url = process.env.DATABASE_URL;
    if (!url) {
      throw new Error("DATABASE_URL is not set — cannot connect to PostgreSQL for trip history.");
    }
    pool = new Pool({
      connectionString: url,
      // Render / Neon / Supabase all require SSL; local dev with sslmode=disable does not
      ssl: url.includes("sslmode=disable") ? false : { rejectUnauthorized: false },
      max: 5,                    // small pool — trips are low-traffic operations
      idleTimeoutMillis: 30000,
    });

    pool.on("error", (err) => {
      console.error("[trips.js] Unexpected PostgreSQL pool error:", err.message);
    });
  }
  return pool;
}

// ─── Schema ───────────────────────────────────────────────────────────────────

/**
 * Creates the trips table and index if they do not already exist.
 * Called once at server startup from index.js (fire-and-forget).
 * Safe to call multiple times — IF NOT EXISTS guards prevent duplicates.
 */
async function ensureTripsTable() {
  const client = await getPool().connect();
  try {
    await client.query(`
      CREATE TABLE IF NOT EXISTS trips (
        id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
        thread_id   VARCHAR(255) NOT NULL,
        title       VARCHAR(255),
        destination VARCHAR(255),
        query       TEXT,
        created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        full_result JSONB        NOT NULL
      );

      CREATE INDEX IF NOT EXISTS trips_created_at_idx ON trips (created_at DESC);
    `);
    console.log("[trips.js] trips table is ready.");
  } catch (err) {
    // Non-fatal — the rest of the app still works without trip history
    console.error("[trips.js] Could not create trips table:", err.message);
  } finally {
    client.release();
  }
}

// ─── CRUD ─────────────────────────────────────────────────────────────────────

const MAX_TRIPS = 5;

/**
 * Saves a completed trip to the database.
 *
 * Problem 8 fix (Multi-Turn_fix.md): UPSERT on thread_id.
 * If a trip for this thread already exists, UPDATE it in-place so that
 * follow-up queries on the same conversation don't create duplicate cards
 * and don't exhaust the 5-trip FIFO cap.
 *
 * For genuinely new threads (first query), INSERT then prune to MAX_TRIPS.
 *
 * @param {{ threadId, title, destination, query, fullResult }} opts
 * @returns {Promise<string>} UUID of the saved trip
 */
async function saveTrip({ threadId, title, destination, query, fullResult }) {
  const client = await getPool().connect();
  try {
    await client.query("BEGIN");

    // Check if this thread already has a saved trip
    const existing = await client.query(
      `SELECT id FROM trips WHERE thread_id = $1`,
      [threadId]
    );

    let savedId;
    if (existing.rows.length > 0) {
      // ── UPDATE existing trip in-place (follow-up query on same thread) ───
      await client.query(
        `UPDATE trips
         SET title = $1, destination = $2, query = $3,
             full_result = $4, created_at = NOW()
         WHERE thread_id = $5`,
        [
          title        || destination || "Trip",
          destination  || "",
          query        || "",
          JSON.stringify(fullResult),
          threadId,
        ]
      );
      savedId = existing.rows[0].id;
    } else {
      // ── INSERT new trip (first query for this thread) ─────────────────────
      const insertRes = await client.query(
        `INSERT INTO trips (thread_id, title, destination, query, full_result)
         VALUES ($1, $2, $3, $4, $5)
         RETURNING id`,
        [threadId, title || destination || "Trip", destination || "", query || "", JSON.stringify(fullResult)]
      );
      savedId = insertRes.rows[0].id;

      // Prune oldest trips so we never exceed MAX_TRIPS distinct threads
      await client.query(
        `DELETE FROM trips
         WHERE id NOT IN (
           SELECT id FROM trips
           ORDER BY created_at DESC
           LIMIT $1
         )`,
        [MAX_TRIPS]
      );
    }

    await client.query("COMMIT");
    return savedId;
  } catch (err) {
    await client.query("ROLLBACK");
    throw err;
  } finally {
    client.release();
  }
}

/**
 * Returns all saved trips sorted by most recent first.
 * Returns only metadata (not the heavy full_result JSONB) to keep the list fast.
 *
 * @returns {Promise<Array>}
 */
async function listTrips() {
  const client = await getPool().connect();
  try {
    const res = await client.query(
      `SELECT id, thread_id, title, destination, query, created_at
       FROM trips
       ORDER BY created_at DESC
       LIMIT $1`,
      [MAX_TRIPS]
    );
    return res.rows;
  } finally {
    client.release();
  }
}

/**
 * Returns the full trip record (including full_result JSONB) for a single trip.
 *
 * @param {string} id  - UUID of the trip
 * @returns {Promise<Object|null>}
 */
async function getTripById(id) {
  const client = await getPool().connect();
  try {
    const res = await client.query(
      `SELECT id, thread_id, title, destination, query, created_at, full_result
       FROM trips
       WHERE id = $1`,
      [id]
    );
    return res.rows[0] || null;
  } finally {
    client.release();
  }
}

/**
 * Permanently deletes a single trip by its UUID.
 *
 * @param {string} id  - UUID of the trip
 */
async function deleteTripById(id) {
  const client = await getPool().connect();
  try {
    await client.query(`DELETE FROM trips WHERE id = $1`, [id]);
  } finally {
    client.release();
  }
}

module.exports = {
  ensureTripsTable,
  saveTrip,
  listTrips,
  getTripById,
  deleteTripById,
};

