/**
 * Travel routes
 *
 * POST /api/travel         — blocking: spawns Python, waits for full result
 * GET  /api/travel/stream  — streaming: SSE, emits one event per LangGraph node
 */

const express = require("express");
const { v4: uuidv4 } = require("uuid");
const { runTravelAgent, streamTravelAgent } = require("../services/pythonRunner");
const { saveTrip } = require("../db/trips");

const router = express.Router();

// ─────────────────────────────────────────────────────────────────────────────
// POST /api/travel  (original blocking endpoint — unchanged)
// ─────────────────────────────────────────────────────────────────────────────
router.post("/", async (req, res) => {
  try {
    const { message, thread_id } = req.body || {};

    if (!message || !message.trim()) {
      return res.status(400).json({
        success: false,
        error: "Message cannot be empty.",
      });
    }

    // Credentials: session overrides → .env fallback (handled in Python)
    const groqApiKey = req.session.groq_api_key || null;
    const databaseUrl = req.session.database_url || null;

    const result = await runTravelAgent({
      message: message.trim(),
      threadId: thread_id || null,
      groqApiKey,
      databaseUrl,
    });

    // The Python script returns { success, ... } — check for failure
    if (result.success === false) {
      const statusCode = result.missing && result.missing.length > 0 ? 428 : 500;
      return res.status(statusCode).json({
        success: false,
        error: result.error || "Planning failed.",
        missing: result.missing || [],
      });
    }

    return res.json({
      success: true,
      thread_id: result.thread_id,
      answer: result.answer,
      flight_results: result.flight_results || "",
      hotel_results: result.hotel_results || "",
      weather_results: result.weather_results || "",
      itinerary: result.itinerary || "",
      llm_calls: result.llm_calls || 0,
    });
  } catch (err) {
    console.error("Travel planning error:", err.message);

    return res.status(500).json({
      success: false,
      error: err.message || "An unexpected error occurred.",
    });
  }
});

// ─────────────────────────────────────────────────────────────────────────────
// GET /api/travel/stream  (SSE streaming endpoint — new)
//
// Query params: message (required), thread_id (optional)
//
// The response is text/event-stream.  Each event data field is a JSON object:
//   { type: "progress", agent: "flight", status: "done", data: { preview: "..." } }
//   { type: "done", thread_id, answer, flight_results, ... }
//   { type: "error", error: "...", missing: [...] }
// ─────────────────────────────────────────────────────────────────────────────
router.get("/stream", (req, res) => {
  const { message, thread_id } = req.query;

  if (!message || !message.trim()) {
    // SSE errors must still be sent as event-stream data
    res.setHeader("Content-Type", "text/event-stream");
    res.setHeader("Cache-Control", "no-cache");
    res.setHeader("Connection", "keep-alive");
    res.flushHeaders();
    res.write(`data: ${JSON.stringify({ type: "error", error: "Message cannot be empty." })}\n\n`);
    return res.end();
  }

  // ── SSE headers ───────────────────────────────────────────────────────────
  res.setHeader("Content-Type", "text/event-stream");
  res.setHeader("Cache-Control", "no-cache");
  res.setHeader("Connection", "keep-alive");
  // Disable Nginx / Express response buffering so events arrive immediately
  res.setHeader("X-Accel-Buffering", "no");
  res.flushHeaders();

  const groqApiKey = req.session?.groq_api_key || null;
  const databaseUrl = req.session?.database_url || null;

  /**
   * Write one SSE event.  The SSE wire format is:
   *   data: <json>\n\n
   */
  function sendEvent(obj) {
    if (!res.writableEnded) {
      res.write(`data: ${JSON.stringify(obj)}\n\n`);
    }
  }

  // Keep-alive: send a comment line every 15s so proxies don't time out
  const keepAlive = setInterval(() => {
    if (!res.writableEnded) {
      res.write(": keep-alive\n\n");
    }
  }, 15000);

  // ── Shared promise so both onLine and onClose can wait on the DB save ────
  // Declared here (outside the callbacks) so onClose() can reference it even
  // when Python exits before onLine's finally() has resolved.
  let saveTripPromise = Promise.resolve();

  // ── Spawn Python streaming process ────────────────────────────────────────
  const handle = streamTravelAgent({
    message: message.trim(),
    threadId: thread_id || null,
    groqApiKey,
    databaseUrl,

    onLine(event) {
      // Forward every JSON line from Python directly as an SSE event
      sendEvent(event);

      // ── When streaming is fully done: save trip then signal the frontend ──
      if (event.type === "done" || event.type === "error") {
        clearInterval(keepAlive);

        if (event.type === "done" && event.thread_id) {
          const destination = event.destination || extractDestination(event.answer);
          const today = new Date().toLocaleDateString("en-US", {
            month: "short", day: "numeric", year: "numeric",
          });
          const title = destination ? `${destination} \u2022 ${today}` : `Trip \u2022 ${today}`;

          // Assign to the shared promise so onClose() can also wait on it
          saveTripPromise = saveTrip({
            threadId:    event.thread_id,
            title,
            destination: destination || "Unknown Destination",
            query:       message.trim(),
            fullResult:  event,
          })
          .then(() => {
            // DB committed — signal the frontend to refresh the sidebar
            if (!res.writableEnded) {
              res.write(`data: ${JSON.stringify({ type: "trip_saved" })}\n\n`);
            }
          })
          .catch((err) => console.error("[travel.js] Failed to save trip:", err.message));
        }

        // End the stream only after the DB write (and trip_saved emit) finish
        saveTripPromise.finally(() => {
          if (!res.writableEnded) res.end();
        });
      }
    },

    onError(err) {
      console.error("[/api/travel/stream] Python error:", err.message);
      sendEvent({
        type: "error",
        error: err.message || "An unexpected error occurred.",
        missing: [],
      });
      clearInterval(keepAlive);
      if (!res.writableEnded) res.end();
    },

    onClose() {
      // Python exited cleanly. Wait for any pending DB save before closing
      // the SSE connection — prevents the race where onClose fires before
      // saveTripPromise (started in onLine) has resolved.
      clearInterval(keepAlive);
      saveTripPromise.finally(() => {
        if (!res.writableEnded) res.end();
      });
    },
  });

  // ── Clean up if the browser disconnects ───────────────────────────────────
  req.on("close", () => {
    clearInterval(keepAlive);
    handle.kill();
  });
});

// ─────────────────────────────────────────────────────────────────────────────
// Helpers
// ─────────────────────────────────────────────────────────────────────────────

/**
 * Fallback: extract a destination name from free-text answer when
 * run_agent.py's `extract_calendar_meta` didn't produce one.
 */
function extractDestination(text = "") {
  const m = text.match(/Your \d+-Day Trip.*?to ([A-Z][a-z]+(?:\s[A-Z][a-z]+)*)/);
  return m ? m[1] : "Unknown Destination";
}

module.exports = router;
