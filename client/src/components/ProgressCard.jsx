import { useState, useEffect, useRef } from "react";

/**
 * Weight each agent contributes toward 100% completion.
 * Parallel agents (flight+hotel+weather) share ~40% of the bar.
 * Itinerary is the biggest single phase (~40%).
 * Final summary is a quick wrap-up (~20%).
 */
const AGENT_WEIGHT = {
  router:    0.04,
  flight:    0.12,
  hotel:     0.12,
  weather:   0.12,
  visa:      0.10,
  itinerary: 0.32,
  final:     0.18,
};

/**
 * How long (ms) each phase is expected to take — used only for the
 * within-phase time-based creep so the bar doesn't freeze.
 * Creep tops out at 80% of the phase weight, leaving room for the
 * real "done" jump when the event arrives.
 */
const PHASE_ESTIMATE_MS = {
  flight:    15000,
  hotel:     8000,
  weather:   10000,
  itinerary: 28000,
  final:     8000,
};

const PHASE_LABEL = {
  flight:    "Fetching flight options...",
  hotel:     "Searching for hotels...",
  weather:   "Checking weather forecast...",
  visa:      "Checking entry requirements...",
  itinerary: "Building your day-by-day itinerary...",
  final:     "Writing your trip plan...",
};

/**
 * ProgressCard — event-driven progress bar.
 *
 * Props:
 *   agents — array of { id, status } from useTravel, updated as SSE events arrive.
 *
 * Strategy:
 *   1. Completed agents jump the bar by their full weight instantly.
 *   2. Running agents slowly creep the bar forward (max 80% of their weight)
 *      so the bar never freezes during a long phase.
 *   3. The label shows the heaviest currently-running agent's phase name.
 */
export function ProgressCard({ agents = [] }) {
  const [elapsed, setElapsed]         = useState(0);
  const [phaseElapsed, setPhaseElapsed] = useState(0);
  const started      = useRef(Date.now());
  const phaseStarted = useRef(Date.now());
  const prevRunning  = useRef("");

  useEffect(() => {
    const interval = setInterval(() => {
      const now = Date.now();
      setElapsed(now - started.current);
      setPhaseElapsed(now - phaseStarted.current);
    }, 200);
    return () => clearInterval(interval);
  }, []);

  // ── Derive progress from real agent states ──────────────────────────────

  let completedRatio  = 0;
  let runningWeight   = 0;
  let activeLabel     = "Planning your trip...";
  let activeAgentId   = null;

  const runningAgents = agents.filter((a) => a.status === "running");
  const doneAgents    = agents.filter((a) => a.status === "done" || a.status === "retained");

  // Sum weights of all completed / retained agents
  for (const a of doneAgents) {
    completedRatio += AGENT_WEIGHT[a.id] || 0;
  }

  // Find the "heaviest" running agent for the label + creep calculation
  if (runningAgents.length > 0) {
    const heaviest = runningAgents.reduce((best, a) =>
      (AGENT_WEIGHT[a.id] || 0) > (AGENT_WEIGHT[best.id] || 0) ? a : best
    );
    activeLabel   = PHASE_LABEL[heaviest.id] || activeLabel;
    activeAgentId = heaviest.id;
    runningWeight = runningAgents.reduce((s, a) => s + (AGENT_WEIGHT[a.id] || 0), 0);
  }

  // Reset per-phase timer when active agent changes
  if (activeAgentId !== prevRunning.current) {
    phaseStarted.current = Date.now();
    prevRunning.current  = activeAgentId || "";
  }

  // Within-phase creep: covers up to 80% of the running weight
  let creep = 0;
  if (activeAgentId) {
    const estimate   = PHASE_ESTIMATE_MS[activeAgentId] || 15000;
    const fraction   = Math.min(phaseElapsed / estimate, 0.80);
    creep = runningWeight * fraction;
  }

  const ratio = Math.min(completedRatio + creep, 0.97);

  // ── When everything is done or retained, show 100% briefly ──────────────
  const allDone = agents.length > 0 && agents.every((a) => a.status === "done" || a.status === "retained");
  const displayRatio = allDone ? 1.0 : ratio;

  return (
    <article className="card progress-card">
      <div className="progress-head">
        <span className="progress-label">{activeLabel}</span>
        <span className="progress-meta">
          <b>{Math.round(displayRatio * 100)}%</b>
          <span className="progress-sep">·</span>
          <span>{Math.floor(elapsed / 1000)}s</span>
        </span>
      </div>
      <div className="progress-track">
        <div
          className="progress-fill"
          style={{
            width: `${(displayRatio * 100).toFixed(1)}%`,
            transition: "width 0.4s cubic-bezier(0.4, 0, 0.2, 1)",
          }}
        />
      </div>
    </article>
  );
}
