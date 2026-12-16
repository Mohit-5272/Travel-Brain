// PHASE2_TEST_URL must point at a local PostgreSQL role with CREATEDB.
const test = require("node:test");
const assert = require("node:assert/strict");
const { randomUUID } = require("node:crypto");
const { Client } = require("pg");
const { once } = require("node:events");

test("isolated history and planning", { skip: !process.env.PHASE2_TEST_URL }, async t => {
  process.env.NODE_ENV = "test";
  const url = new URL(process.env.PHASE2_TEST_URL);
  assert.ok(["localhost", "127.0.0.1"].includes(url.hostname));
  const admin = new Client({ connectionString: url.href });
  await admin.connect();
  const name = "travel_test_" + randomUUID().replaceAll("-", "");
  await admin.query("CREATE DATABASE " + name);
  url.pathname = "/" + name;
  process.env.DATABASE_URL = url.href;
  process.env.SESSION_SECRET = randomUUID();
  process.env.COOKIE_SECURE = "false";
  process.env.COOKIE_SAMESITE = "lax";
  const db = require("../db/trips");
  const pool = db.getPool();
  let server;
  t.after(async () => {
    server?.close();
    await pool.end();
    await admin.query("DROP DATABASE " + name);
    await admin.end();
  });

  await t.test("fresh, legacy and repeated migration", async () => {
    await db.ensureTripsTable();
    await pool.query("DROP TABLE public.trips; CREATE TABLE public.trips (thread_id text); INSERT INTO public.trips VALUES ('legacy')");
    await assert.rejects(db.ensureTripsTable());
    await db.ensureTripsTable({ migrateLegacy: true });
    await db.ensureTripsTable({ migrateLegacy: true });
    for (const table of ["trips", "trips_backup"]) {
      const result = await pool.query("SELECT * FROM travelbrain_archive." + table);
      assert.deepEqual(result.rows, [{ thread_id: "legacy" }]);
    }
    assert.equal((await pool.query("SELECT * FROM public.trips")).rowCount, 0);
  });

  const runner = require("../services/pythonRunner");
  const memory = new Map();
  let calls = 0;
  runner.runTravelAgent = async turn => {
    calls++;
    if (turn.resume && memory.get(turn.threadId) !== turn.checkpointId) {
      return { type: "error", code: "INVALID_THREAD", error: "Stale checkpoint" };
    }
    const checkpoint = randomUUID();
    memory.set(turn.threadId, checkpoint);
    return { type: "done", success: true, thread_id: turn.threadId, answer: turn.message,
      destination: "Paris", checkpoint_id: checkpoint };
  };
  runner.streamTravelAgent = turn => {
    runner.runTravelAgent(turn).then(turn.onLine);
    return { kill() {} };
  };

  function listen() {
    delete require.cache[require.resolve("../index")];
    server = require("../index").listen(0, "127.0.0.1");
    return once(server, "listening");
  }
  await listen();
  function browser() {
    let cookie = "";
    return async (path = "/trips", body, method = body ? "POST" : "GET") => {
      const response = await fetch("http://127.0.0.1:" + server.address().port + "/api" + path, {
        method, headers: { cookie, "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      const set = response.headers.get("set-cookie");
      if (set) cookie = set.split(";")[0];
      assert.match(response.headers.get("cache-control") || "", /no-store/);
      const data = path.startsWith("/travel/stream")
        ? (await response.text()).split("\n").filter(line => line.startsWith("data: ")).map(line => JSON.parse(line.slice(6)))
        : await response.json();
      return { status: response.status, data };
    };
  }
  const a = browser(), b = browser();
  const post = (client, thread_id) => client("/travel", { message: "Paris", thread_id, owner_id: "ignored" });
  const stream = (client, id = "") => client("/travel/stream?message=Paris&thread_id=" + id);
  const list = async client => (await client()).data.trips;
  const del = (client, id) => client("/trips/" + id, undefined, "DELETE");
  await Promise.all([list(a), list(b)]);
  const first = (await post(a)).data;
  assert.equal(first.saved, true);
  await Promise.all([...Array.from({length: 5}, () => post(a)), post(b), post(b)]);
  const rows = await list(a);
  const trip = rows[4];

  await t.test("owner limits, isolation, and no runner calls for inaccessible IDs", async () => {
    assert.equal(rows.length, 5);
    assert.equal((await list(b)).length, 2);
    const before = calls;
    for (const id of ["legacy", first.thread_id, trip.thread_id]) {
      assert.equal((await post(b, id)).status, 404);
      assert.equal((await stream(b, id)).data[0].code, "INVALID_THREAD");
    }
    assert.equal((await post(a, first.thread_id)).status, 404);
    assert.equal((await b("/trips/" + trip.id)).status, 404);
    assert.equal((await del(b, trip.id)).status, 404);
    assert.deepEqual(await list(a), rows);
    assert.equal(calls, before);
  });

  await t.test("stream commit, ordering, restart, resume and changed DB", async () => {
    const { data } = await stream(a, trip.thread_id);
    assert.deepEqual(data.map(e => e.type), ["done", "trip_saved"]);
    const detail = (await a("/trips/" + trip.id)).data;
    assert.equal(detail.full_result.save_id, data[0].save_id);
    assert.equal((await list(a))[0].id, trip.id);
    assert.equal((await list(a)).length, 5);
    server.close();
    await listen();
    assert.equal((await list(a))[0].id, trip.id);
    const previous = process.env.DATABASE_URL;
    process.env.DATABASE_URL += "&application_name=changed";
    assert.equal((await post(a, trip.thread_id)).status, 404);
    process.env.DATABASE_URL = previous;
    assert.equal((await post(a, trip.thread_id)).data.saved, true);
  });

  await t.test("same-thread exclusion and deletion while planning", async () => {
    const run = runner.runTravelAgent;
    let finish;
    const started = new Promise(resolve => {
      runner.runTravelAgent = turn => new Promise(done => {
        finish = () => done(run(turn));
        resolve();
      });
    });
    const pending = post(a, trip.thread_id);
    await started;
    assert.equal((await post(a, trip.thread_id)).status, 409);
    await del(a, trip.id);
    finish();
    assert.equal((await pending).data.saved, false);
    runner.runTravelAgent = run;
    assert.equal((await post(a, trip.thread_id)).status, 404);
    assert.equal((await list(a)).length, 4);
  });

  await t.test("save failure, stale memory and expiry", async () => {
    const id = (await list(b))[0].thread_id;
    const save = db.saveTrip;
    db.saveTrip = async () => { throw new Error("write failure"); };
    assert.equal((await stream(b, id)).data[1].type, "trip_save_failed");
    db.saveTrip = save;
    assert.equal((await post(b, id)).data.code, "INVALID_THREAD");
    await pool.query("UPDATE travel_sessions SET expire=now()-interval '1 hour'");
    assert.deepEqual(await list(b), []);
    assert.equal((await post(b, id)).status, 404);
  });

  await t.test("HTTPS proxy issues and restores a secure 12-hour cookie", async () => {
    server.close();
    process.env.NODE_ENV = "production";
    process.env.TRUST_PROXY_HOPS = "1";
    process.env.COOKIE_SECURE = "true";
    await listen();
    const endpoint = "http://127.0.0.1:" + server.address().port + "/api/trips";
    const headers = { "X-Forwarded-Proto": "https" };
    const response = await fetch(endpoint, { headers });
    await response.json();
    const cookie = response.headers.get("set-cookie");
    assert.match(cookie, /HttpOnly/);
    assert.match(cookie, /Secure/);
    const expiry = Date.parse(cookie.match(/Expires=([^;]+)/)[1]);
    assert.ok(Math.abs(expiry - Date.now() - 43200000) < 10000);
    headers.cookie = cookie.split(";")[0];
    const next = await fetch(endpoint, { headers });
    assert.equal(next.headers.get("set-cookie").split(";")[0], headers.cookie);
    assert.deepEqual(await next.json(), { trips: [] });
    const result = await pool.query("SELECT sess FROM travel_sessions");
    assert.ok(result.rows.every(row => row.sess.payload && !row.sess.ownerId));
  });
});
