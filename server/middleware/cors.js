/**
 * CORS middleware configuration.
 *
 * Reads CORS_ORIGINS from .env (comma-separated list of allowed origins).
 * When unset, CORS is not applied (same-origin setup).
 */

const cors = require("cors");

function createCorsMiddleware() {
  const originsEnv = process.env.CORS_ORIGINS || "";
  const origins = originsEnv
    .split(",")
    .map((o) => o.trim())
    .filter(Boolean);

  if (origins.length === 0) {
    // No CORS needed — frontend is on the same origin
    return (_req, _res, next) => next();
  }

  return cors({
    origin: origins,
    credentials: true,
    methods: ["GET", "POST", "DELETE", "OPTIONS"],
    allowedHeaders: ["Content-Type"],
  });
}

module.exports = { createCorsMiddleware };
