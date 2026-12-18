/**
 * TravelBrain AI — Express.js Server
 *
 * Public-facing backend that replaces FastAPI.
 * Calls Python LangChain/LangGraph via child process (no Python web server).
 */

const path = require("path");
const express = require("express");

// Load .env from the project root (one level up from /server)
if (require.main === module) {
  require("dotenv").config({ path: path.resolve(__dirname, "..", ".env") });
}

const { createSessionMiddleware } = require("./middleware/session");
const { createCorsMiddleware } = require("./middleware/cors");
const travelRoutes = require("./routes/travel");
const configRoutes = require("./routes/config");
const healthRoutes = require("./routes/health");
const tripsRoutes = require("./routes/trips");
const { ensureTripsTable } = require("./db/trips");

const app = express();
if (process.env.TRUST_PROXY_HOPS) app.set("trust proxy", Number(process.env.TRUST_PROXY_HOPS));

// ─── Middleware ───────────────────────────────────────────────
app.use(createCorsMiddleware());
app.use(express.json());
app.use(["/api", "/health"], createSessionMiddleware());

// ─── API Routes ──────────────────────────────────────────────
app.use("/api/travel", travelRoutes);
app.use("/api/config", configRoutes);
app.use("/api/trips",  tripsRoutes);
app.use("/health", healthRoutes);

// ─── HEAD / (hosting platform probe) ────────────────────────
app.head("/", (_req, res) => res.sendStatus(200));

// ─── Favicon ─────────────────────────────────────────────────
app.get("/favicon.ico", (_req, res) => res.status(204).end());

// ─── Serve React build in production ─────────────────────────
const clientBuild = path.resolve(__dirname, "..", "client", "dist");

app.use(express.static(clientBuild));

// SPA catch-all: serve index.html for any route not matched above
// Express 5 requires /{*path} instead of * for wildcard catch-all
app.get("/{*path}", (_req, res) => {
  const indexPath = path.join(clientBuild, "index.html");
  res.sendFile(indexPath, (err) => {
    if (err) {
      res.status(200).json({
        status: "ok",
        message: "TravelBrain Express server is running. Build the frontend with: cd client && npm run build",
      });
    }
  });
});

// ─── Start server ────────────────────────────────────────────
const HOST = process.env.HOST || "127.0.0.1";
const PORT = parseInt(process.env.NODE_PORT || process.env.PORT || "5000", 10);

if (require.main === module) ensureTripsTable().then(() => app.listen(PORT, HOST, () => {
  console.log(`
╔══════════════════════════════════════════════╗
║         TravelBrain AI — Express.js          ║
╠══════════════════════════════════════════════╣
║  Server:  http://${HOST}:${PORT}                ║
║  Mode:    ${process.env.NODE_ENV || "development"}                       ║
╚══════════════════════════════════════════════╝
  `);

})).catch(err => {
  console.error("Check database access. For legacy trips see server/db/README.md before starting.", err.code);
  process.exitCode = 1;
});

module.exports = app;
