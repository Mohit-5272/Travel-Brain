/**
 * Session middleware configuration.
 *
 * Mirrors the original Python in-memory session store:
 * - 12-hour TTL with sliding expiry
 * - httpOnly cookie
 * - Session stores groq_api_key and database_url in memory only
 */

const session = require("express-session");

const SESSION_TTL_SECONDS = 12 * 60 * 60; // 12 hours

function createSessionMiddleware() {
  const cookieSameSite =
    process.env.COOKIE_SAMESITE ||
    (process.env.CORS_ORIGINS ? "none" : "lax");

  const cookieSecure =
    process.env.COOKIE_SECURE !== undefined
      ? ["true", "1", "yes"].includes(process.env.COOKIE_SECURE.toLowerCase())
      : cookieSameSite === "none";

  return session({
    name: "travelbrain_session",
    secret: process.env.SESSION_SECRET || "travelbrain-dev-secret-change-in-prod",
    resave: false,
    saveUninitialized: false,
    cookie: {
      maxAge: SESSION_TTL_SECONDS * 1000,
      httpOnly: true,
      sameSite: cookieSameSite,
      secure: cookieSecure,
    },
  });
}

module.exports = { createSessionMiddleware, SESSION_TTL_SECONDS };
