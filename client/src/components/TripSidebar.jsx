// client/src/components/TripSidebar.jsx
import { useState, useEffect } from "react";
import axios from "axios";

export function TripSidebar({ onSelectTrip, refreshTrigger = 0 }) {
  const [trips, setTrips]         = useState([]);
  const [loading, setLoading]     = useState(true);
  const [collapsed, setCollapsed] = useState(false);

  // Reload the trip list whenever refreshTrigger changes (also runs on mount)
  useEffect(() => {
    setLoading(true);
    axios
      .get("/api/trips")
      .then((res) => setTrips(res.data.trips || []))
      .catch(() => setTrips([]))
      .finally(() => setLoading(false));
  }, [refreshTrigger]);

  async function handleDelete(e, tripId) {
    e.stopPropagation();
    try {
      await axios.delete(`/api/trips/${tripId}`);
      setTrips((prev) => prev.filter((t) => t.id !== tripId));
    } catch (err) {
      console.error("Failed to delete trip:", err.message);
    }
  }

  async function handleSelect(trip) {
    try {
      const res = await axios.get(`/api/trips/${trip.id}`);
      onSelectTrip(res.data);
    } catch (err) {
      console.error("Failed to load trip:", err.message);
    }
  }

  // ── Collapsed view ──────────────────────────────────────────────────────────
  if (collapsed) {
    return (
      <aside className="sidebar sidebar--collapsed">
        <button
          className="sidebar-toggle"
          onClick={() => setCollapsed(false)}
          title="Open trip history"
          aria-label="Open trip history"
        >
          {/* chevron-right */}
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            width="18"
            height="18"
          >
            <path d="M9 18l6-6-6-6" />
          </svg>
        </button>
      </aside>
    );
  }

  // ── Expanded view ───────────────────────────────────────────────────────────
  return (
    <aside className="sidebar">
      <div className="sidebar-header">
        <span className="sidebar-title">Trip History</span>
        <button
          className="icon-btn"
          onClick={() => setCollapsed(true)}
          title="Collapse sidebar"
          aria-label="Collapse sidebar"
        >
          {/* chevron-left */}
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            width="18"
            height="18"
          >
            <path d="M15 18l-6-6 6-6" />
          </svg>
        </button>
      </div>

      {loading && <p className="sidebar-empty">Loading…</p>}
      {!loading && trips.length === 0 && (
        <p className="sidebar-empty">No saved trips yet.</p>
      )}

      <ul className="sidebar-list">
        {trips.map((trip) => (
          <li
            key={trip.id}
            className="sidebar-item"
            onClick={() => handleSelect(trip)}
          >
            <div className="sidebar-item-icon">✈️</div>
            <div className="sidebar-item-body">
              <strong>{trip.destination || trip.title || "Trip"}</strong>
              <small>{new Date(trip.created_at).toLocaleDateString()}</small>
            </div>
            <button
              className="icon-btn sm sidebar-delete"
              title="Delete trip"
              aria-label="Delete trip"
              onClick={(e) => handleDelete(e, trip.id)}
            >
              {/* trash icon */}
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                width="14"
                height="14"
              >
                <polyline points="3 6 5 6 21 6" />
                <path d="M19 6l-1 14H6L5 6" />
                <path d="M10 11v6M14 11v6" />
                <path d="M9 6V4h6v2" />
              </svg>
            </button>
          </li>
        ))}
      </ul>
    </aside>
  );
}

