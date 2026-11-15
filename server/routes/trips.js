/**
 * server/routes/trips.js
 *
 * REST endpoints for the saved trips sidebar.
 *
 * GET    /api/trips       — list all saved trips (metadata only, max 5)
 * GET    /api/trips/:id   — get one full trip by UUID
 * DELETE /api/trips/:id   — delete one trip by UUID
 */

const express = require("express");
const { listTrips, getTripById, deleteTripById } = require("../db/trips");

const router = express.Router();

// ── GET /api/trips ────────────────────────────────────────────────────────────
// Returns metadata for all saved trips (no full_result to keep it lean).
router.get("/", async (req, res) => {
  try {
    const trips = await listTrips();
    res.json({ trips });
  } catch (err) {
    console.error("[/api/trips] Failed to list trips:", err.message);
    res.status(500).json({ error: "Could not load trip history." });
  }
});

// ── GET /api/trips/:id ────────────────────────────────────────────────────────
// Returns the full trip record including full_result for restoration.
router.get("/:id", async (req, res) => {
  try {
    const trip = await getTripById(req.params.id);
    if (!trip) {
      return res.status(404).json({ error: "Trip not found." });
    }
    res.json(trip);
  } catch (err) {
    console.error("[/api/trips/:id] Failed to fetch trip:", err.message);
    res.status(500).json({ error: "Could not load trip." });
  }
});

// ── DELETE /api/trips/:id ─────────────────────────────────────────────────────
// Permanently deletes a saved trip.
router.delete("/:id", async (req, res) => {
  try {
    await deleteTripById(req.params.id);
    res.json({ success: true });
  } catch (err) {
    console.error("[/api/trips/:id DELETE] Failed to delete trip:", err.message);
    res.status(500).json({ error: "Could not delete trip." });
  }
});

module.exports = router;

