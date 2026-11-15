/**
 * GET /health
 *
 * Health check endpoint — returns server status, credential readiness,
 * and cache status.
 */

const express = require("express");
const {
  getCredentialStatus,
  getCacheStatus,
} = require("../services/pythonRunner");

const router = express.Router();

router.get("/", async (req, res) => {
  try {
    const [status, cache] = await Promise.all([
      getCredentialStatus(
        req.session ? req.session.groq_api_key : null,
        req.session ? req.session.database_url : null
      ),
      getCacheStatus().catch(() => ({ enabled: false, connected: false })),
    ]);

    return res.json({
      status: "ok",
      message: "AI Travel Planner API is running",
      ready: status.ready,
      missing: status.missing,
      cache,
    });
  } catch (err) {
    console.error("Health check error:", err.message);
    return res.json({
      status: "ok",
      message: "AI Travel Planner API is running",
      ready: false,
      missing: [],
      cache: { enabled: false, connected: false },
    });
  }
});

module.exports = router;
