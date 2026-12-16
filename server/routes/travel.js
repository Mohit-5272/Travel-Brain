const router = require("express").Router();
const { randomUUID, createHmac } = require("node:crypto");
const { requireOwner } = require("../middleware/session");
const runner = require("../services/pythonRunner");
const db = require("../db/trips");

router.use(requireOwner);

function streamResult(turn, send, res) {
  return new Promise((resolve, reject) => {
    let finished = false;
    let expectsItinerary;
    const handle = runner.streamTravelAgent({
      ...turn,
      onLine(event) {
        if (finished) return;
        if (event.type === "progress") {
          if (event.agent === "router") {
            expectsItinerary = event.data?.active_agents?.includes("itinerary");
          } else if (event.agent === "itinerary" && expectsItinerary === false) {
            console.warn("[travel] unexpected_itinerary");
          }
          send(event);
        }
        if (event.type === "done" || event.type === "error") {
          finished = true;
          resolve(event);
        }
      },
      onError: reject,
      onClose: () => reject(new Error("Planner exited without a result")),
    });
    res.once("close", () => {
      if (!finished) {
        finished = true;
        handle.kill();
        reject(new Error("Client disconnected"));
      }
    });
  });
}

async function plan(req, res, streaming) {
  const { message, thread_id: supplied } = (streaming ? req.query : req.body) || {};
  function send(event) {
    if (!res.destroyed && !res.writableEnded) res.write("data: " + JSON.stringify(event) + "\n\n");
  }
  function fail(status, error, code, missing = []) {
    if (code === "INVALID_THREAD" || code === "BUSY") console.warn("[travel] resume_denied", code);
    const result = { type: "error", success: false, error, code, missing };
    if (streaming) send(result);
    else res.status(status).json(result);
  }
  if (streaming) {
    res.set({ "Content-Type": "text/event-stream", "X-Accel-Buffering": "no" });
    res.flushHeaders();
  }
  const timer = streaming && setInterval(() => {
    if (!res.destroyed) res.write(": keep-alive\n\n");
  }, 15000);
  let claimed = false;
  let turn;
  try {
    if (typeof message !== "string" || !message.trim()) return fail(400, "Message cannot be empty.");
    if (supplied != null && typeof supplied !== "string") return fail(400, "Invalid thread.");
    const databaseUrl = req.session.database_url || process.env.DATABASE_URL;
    const databaseId = createHmac("sha256", process.env.SESSION_SECRET || req.sessionID)
      .update("trip-database-v1:" + databaseUrl).digest("hex");
    turn = {
      owner: req.session.ownerId, message: message.trim(), resume: Boolean(supplied),
      threadId: supplied || "user_" + randomUUID(), runId: randomUUID(),
      databaseUrl, databaseId, groqApiKey: req.session.groq_api_key || null,
    };
    if (turn.resume) {
      const claim = await db.claimTrip(turn);
      if (claim.busy) return fail(409, "This trip is already being updated.", "BUSY");
      if (!claim.checkpointId) return fail(404, "Trip unavailable. Start a new trip.", "INVALID_THREAD");
      turn.checkpointId = claim.checkpointId;
      claimed = true;
    }
    if (res.destroyed) return;
    const result = streaming ? await streamResult(turn, send, res) : await runner.runTravelAgent(turn);
    if (result.code === "INVALID_THREAD") return fail(409, result.error, result.code);
    if (result.success === false || result.type === "error") {
      return fail(result.missing?.length ? 428 : 500, "Planning failed.", "PLANNING_FAILED", result.missing);
    }
    const { checkpoint_id: checkpointId, ...snapshot } = result;
    if (snapshot.thread_id !== turn.threadId || !checkpointId) {
      return fail(500, "Could not verify the trip. Start a new trip.", "INVALID_THREAD");
    }
    snapshot.save_id = turn.runId;
    if (streaming) send(snapshot);
    let saved = false;
    try {
      await db.saveTrip(turn, snapshot, checkpointId);
      saved = true;
      claimed = false;
    } catch (err) {
      console.warn("[travel] save_failed", err.code || "unavailable");
    }
    if (streaming) send({ type: saved ? "trip_saved" : "trip_save_failed" });
    else res.json({ ...snapshot, saved });
  } catch {
    if (!res.destroyed) fail(503, "Planning service unavailable. Please try again.");
  } finally {
    clearInterval(timer);
    if (claimed) await db.releaseTrip(turn).catch(() => console.warn("Trip lease will expire"));
    if (streaming && !res.destroyed) res.end();
  }
}

router.post("/", (req, res) => plan(req, res, false));
router.get("/stream", (req, res) => plan(req, res, true));
module.exports = router;
