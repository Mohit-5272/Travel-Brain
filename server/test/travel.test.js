// Run in a separate Node test worker. No shared project database or API keys.
const test = require("node:test");
const assert = require("node:assert/strict");
const { randomUUID } = require("node:crypto");
const { once } = require("node:events");
const path = require("node:path");
const child = require("node:child_process");
const { Client } = require("pg");
const browserCheck = process.env.TRAVEL_BROWSER && require("./browser");

test("restore Paris after Tokyo across JSON, SSE and separate sessions", {
  skip: !process.env.PHASE2_TEST_URL, timeout: 180000,
}, async t => {
  process.env.NODE_ENV = "test";
  const url = new URL(process.env.PHASE2_TEST_URL);
  assert.ok(["127.0.0.1", "localhost"].includes(url.hostname));
  const admin = new Client({ connectionString: url.href });
  await admin.connect();
  const name = "travel_test_" + randomUUID().replaceAll("-", "");
  await admin.query("CREATE DATABASE " + name);
  url.pathname = "/" + name;
  let server, pool;
  t.after(async () => {
    server?.close();
    await pool?.end();
    await admin.query("DROP DATABASE " + name + " WITH (FORCE)");
    await admin.end();
  });
  Object.assign(process.env, {
    DATABASE_URL: url.href, SESSION_SECRET: randomUUID(), COOKIE_SECURE: "false",
    COOKIE_SAMESITE: "lax", CACHE_ENABLED: "false", LANGCHAIN_TRACING_V2: "false",
    LANGSMITH_TRACING: "false", PYTHON_DOTENV_DISABLED: "1", PYTHONUTF8: "1",
    GROQ_API_KEY: "test", TAVILY_API_KEY: "test", AVIATIONSTACK_API_KEY: "test",
    OPENWEATHER_API_KEY: "test", LANGCHAIN_API_KEY: "", REDIS_URL: "",
  });
  // Keep the production stdin/stdout bridge. Substitute provider calls in the child.
  const spawn = child.spawn;
  t.mock.method(child, "spawn", (command, args, options) => {
    if (browserCheck && command !== "uv") return spawn(command, args, options);
    assert.equal(command, "uv");
    assert.equal(path.basename(args.at(-1)), "run_agent.py");
    const python = path.join(options.cwd, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
    return spawn(python, ["tests/staging_agent.py"], options);
  });

  const db = require("../db/trips");
  pool = db.getPool();
  await db.ensureTripsTable();
  await pool.query(`
    CREATE TABLE writes(thread_id text);
    CREATE FUNCTION audit_write() RETURNS trigger AS $$
    BEGIN INSERT INTO writes VALUES (NEW.thread_id); RETURN NEW; END;
    $$ LANGUAGE plpgsql;
    CREATE TRIGGER audit AFTER INSERT OR UPDATE OF full_result ON trips
    FOR EACH ROW EXECUTE FUNCTION audit_write();
  `);
  server = require("../index").listen(0, "127.0.0.1");
  await once(server, "listening");
  const base = "http://127.0.0.1:" + server.address().port + "/api";
  function session() {
    let cookie;
    return async (route, body, status = 200) => {
      const res = await fetch(base + route, {
        headers: { cookie: cookie || "", "Content-Type": "application/json" },
        method: body ? "POST" : "GET", body: JSON.stringify(body),
      });
      const set = res.headers.get("set-cookie");
      if (set) cookie = set.split(";")[0];
      assert.equal(res.status, status);
      if (!route.startsWith("/travel/stream")) return res.json();
      return (await res.text()).split("\n").filter(s => s.startsWith("data: ")).map(s => JSON.parse(s.slice(6)));
    };
  }
  const a = session(), b = session();
  const paris = "Plan a 5-day trip to Paris from Delhi for 2 people on 2027-05-10";
  const tokyo = "Plan a 3-day trip to Tokyo from Delhi";
  const events = await a("/travel/stream?" + new URLSearchParams({ message: paris }));
  assert.equal(events.at(-1).type, "trip_saved");
  const initial = events.at(-2);
  assert.match(initial.itinerary, /Paris walk 5/);
  assert.equal((await a("/travel", { message: tokyo })).saved, true);
  const list = async client => (await client("/trips")).trips;
  const [japan, france] = await list(a);
  const detail = trip => a("/trips/" + trip.id);
  const before = await detail(japan);
  const restored = await detail(france);
  assert.equal(restored.thread_id, initial.thread_id);
  assert.deepEqual(await list(b), []);
  await b("/trips/" + france.id, undefined, 404);
  await b("/travel", { message: "Find cheaper hotels", thread_id: restored.thread_id }, 404);
  const update = await a("/travel/stream?" + new URLSearchParams({
    message: "Find cheaper hotels", thread_id: restored.thread_id,
  }));
  assert.deepEqual(update.filter(e => e.type === "progress").map(e => e.agent), ["router", "hotel", "final"]);
  assert.equal(update.at(-1).type, "trip_saved");
  const saved = (await detail(france)).full_result;
  assert.equal(saved.save_id, update.at(-2).save_id);
  assert.equal(saved.itinerary, initial.itinerary);
  assert.match(saved.answer, /\$320\.00/);
  assert.match(saved.answer, /Lowest nightly rate found \$80\.00/);
  assert.equal((await pool.query("SELECT * FROM writes WHERE thread_id=$1", [initial.thread_id])).rowCount, 2);
  assert.deepEqual(await detail(japan), before);
  assert.deepEqual((await list(a)).map(row => row.id), [france.id, japan.id]);
  const weather = await a("/travel", { message: "What's the weather?", thread_id: initial.thread_id });
  assert.equal(weather.saved, true);
  assert.deepEqual(weather.turn.research, ["weather"]);
  assert.equal(JSON.parse(weather.weather_results).current.city, "Paris");
  assert.equal(weather.itinerary, initial.itinerary);
  assert.equal(weather.hotel_results, saved.hotel_results);
  assert.match(weather.answer, /Hotels \(4 nights\) \| \$320\.00/);
  assert.equal((await b("/travel", { message: paris })).saved, true);
  const [other] = await list(b);
  assert.notEqual(other.thread_id, initial.thread_id);
  const denied = await a("/travel/stream?message=weather&thread_id=" + other.thread_id);
  assert.equal(denied[0].code, "INVALID_THREAD");
  assert.equal((await list(a)).length, 2);
  const c = session();
  const plan = await c("/travel", { message: "Plan a 5-day trip to Japan from Delhi for 2 people with a budget of $2,000" });
  assert.equal(plan.budget.grand_total_usd, 2612.8);
  assert.equal(plan.budget.shortfall, 612.8);
  const thread_id = plan.thread_id;
  const revised = (await c("/travel/stream?" + new URLSearchParams({
    message: "Find cheaper hotels in Japan", thread_id,
  }))).at(-2);
  assert.equal(revised.budget.grand_total_usd, 2415);
  assert.equal(revised.budget.flights_total_usd, 800);
  assert.equal(revised.budget.cap_usd, 2000);
  const forecast = await c("/travel", { message: "What's the weather?", thread_id });
  assert.deepEqual(forecast.budget, revised.budget);
  const [trip] = await list(c);
  assert.deepEqual((await c("/trips/" + trip.id)).full_result.budget, revised.budget);
  if (browserCheck) {
    await t.test("local browser reload and separate profiles", () => browserCheck(new URL(base).origin));
  }
});
