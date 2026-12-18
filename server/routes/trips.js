const router = require("express").Router();
const { listTrips, getTripById, deleteTripById } = require("../db/trips");
const { requireOwner } = require("../middleware/session");

router.use(requireOwner);
router.get("/", async (req, res) => {
  res.json({ trips: await listTrips(req.session.ownerId) });
});

function missing(res) {
  return res.status(404).json({ error: "Trip not found." });
}

router.param("id", (_req, res, next, id) => {
  if (!/^[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}$/i.test(id)) return missing(res);
  next();
});

router.get("/:id", async (req, res) => {
  const trip = await getTripById(req.session.ownerId, req.params.id);
  return trip ? res.json(trip) : missing(res);
});

router.delete("/:id", async (req, res) => {
  const deleted = await deleteTripById(req.session.ownerId, req.params.id);
  return deleted ? res.json({ success: true }) : missing(res);
});

router.use((_err, _req, res, _next) => res.status(503).json({ error: "Trip history unavailable." }));
module.exports = router;
