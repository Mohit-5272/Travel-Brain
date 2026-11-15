/**
 * GET / POST / DELETE  /api/config
 *
 * Session credential management — mirrors the original FastAPI config endpoints.
 * Keys are held in server memory for the session only, never echoed back.
 */

const express = require("express");
const {
  checkGroqKey,
  checkDatabaseUrl,
  getCredentialStatus,
} = require("../services/pythonRunner");

const router = express.Router();

/**
 * GET /api/config
 * Return what is configured and where it came from. Never returns secrets.
 */
router.get("/", async (req, res) => {
  try {
    const status = await getCredentialStatus(
      req.session.groq_api_key,
      req.session.database_url
    );
    return res.json(status);
  } catch (err) {
    console.error("Config status error:", err.message);
    return res.status(500).json({ ready: false, missing: [], error: err.message });
  }
});

/**
 * POST /api/config
 * Validate and store credentials for this browser session.
 */
router.post("/", async (req, res) => {
  try {
    const { groq_api_key, database_url } = req.body || {};
    const errors = {};

    // Validate Groq key if provided
    const groqKey = (groq_api_key || "").trim();
    if (groqKey) {
      const result = await checkGroqKey(groqKey);
      if (!result.ok) {
        errors.groq_api_key = result.detail;
      }
    }

    // Validate database URL if provided
    const dbUrl = (database_url || "").trim();
    if (dbUrl) {
      const result = await checkDatabaseUrl(dbUrl);
      if (!result.ok) {
        errors.database_url = result.detail;
      }
    }

    if (Object.keys(errors).length > 0) {
      return res.status(400).json({ success: false, errors });
    }

    // Store in session (merge: null = keep existing, "" = clear, value = set)
    if (groq_api_key !== undefined && groq_api_key !== null) {
      req.session.groq_api_key = groqKey || null;
    }
    if (database_url !== undefined && database_url !== null) {
      req.session.database_url = dbUrl || null;
    }

    // Return updated status
    const status = await getCredentialStatus(
      req.session.groq_api_key,
      req.session.database_url
    );

    return res.json({ success: true, ...status });
  } catch (err) {
    console.error("Config save error:", err.message);
    return res.status(500).json({ success: false, error: err.message });
  }
});

/**
 * DELETE /api/config
 * Clear session keys and fall back to the server's .env.
 */
router.delete("/", async (req, res) => {
  try {
    req.session.groq_api_key = null;
    req.session.database_url = null;

    const status = await getCredentialStatus(null, null);
    return res.json({ success: true, ...status });
  } catch (err) {
    console.error("Config reset error:", err.message);
    return res.status(500).json({ success: false, error: err.message });
  }
});

module.exports = router;
