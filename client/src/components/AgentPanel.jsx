/**
 * AgentPanel — Live streaming progress display
 *
 * Renders one row per LangGraph node. Statuses arrive via SSE (useTravel hook):
 *   "waiting"  — grey, not yet started
 *   "running"  — amber pulsing dot, currently executing (real MCP/API call)
 *   "done"     — green checkmark, shows a short preview of the result
 *   "failed"   — red ×, shows the error message
 */

/** Agent icons keyed by agent id */
const ICONS = {
  router:    "🧭",
  flight:    "✈️",
  hotel:     "🏨",
  weather:   "🌤️",
  visa:      "🛂",
  itinerary: "🗺️",
  final:     "📋",
};

function StatusIndicator({ status }) {
  if (status === "running") {
    return (
      <span className="agent-status-badge agent-status-running" aria-label="Running">
        <span className="agent-pulse-dot" />
        <span>Running</span>
      </span>
    );
  }
  if (status === "done") {
    return (
      <span className="agent-status-badge agent-status-done" aria-label="Done">
        <span className="agent-check">✓</span>
        <span>Done</span>
      </span>
    );
  }
  if (status === "retained") {
    return (
      <span className="agent-status-badge agent-status-done" aria-label="Retained" title="Preserved from previous turn">
        <span className="agent-check">✓</span>
        <span>Retained</span>
      </span>
    );
  }
  if (status === "failed") {
    return (
      <span className="agent-status-badge agent-status-failed" aria-label="Failed">
        <span>✗</span>
        <span>Failed</span>
      </span>
    );
  }
  // "waiting" (default)
  return (
    <span className="agent-status-badge agent-status-waiting" aria-label="Waiting">
      <span>·</span>
      <span>Waiting</span>
    </span>
  );
}

function AgentRow({ agent, onRetry }) {
  const icon = ICONS[agent.id] || "🤖";
  const isDone     = agent.status === "done";
  const isRetained = agent.status === "retained";
  const isRunning  = agent.status === "running";
  const isFailed   = agent.status === "failed";

  return (
    <div
      className={`agent-row agent-row-${agent.status}`}
      aria-live={isRunning ? "polite" : undefined}
    >
      {/* Left: icon + name + task */}
      <div className="agent-info">
        <span className="agent-icon" aria-hidden="true">{icon}</span>
        <div className="agent-text">
          <span className="agent-name">{agent.name}</span>
          {/* Show preview when done or retained, error when failed, task otherwise */}
          {(isDone || isRetained) && agent.preview ? (
            <span className="agent-preview">{agent.preview}</span>
          ) : isFailed && agent.error ? (
            <span className="agent-error-text">{agent.error}</span>
          ) : (
            <span className="agent-task">{agent.task}</span>
          )}
        </div>
      </div>

      {/* Right: status badge */}
      <StatusIndicator status={agent.status} />
      {isFailed && onRetry && (
        <button type="button" className="btn btn-soft btn-sm" onClick={() => onRetry(agent.id)}>Retry</button>
      )}
    </div>
  );
}

export function AgentPanel({ agents = [], onRetry }) {
  if (!agents.length) return null;

  return (
    <div className="agent-panel" aria-label="Agent progress" aria-live="polite">
      <div className="agent-panel-header">
        <span className="agent-panel-title">🧠 Planning your trip</span>
      </div>
      <div className="agent-rows">
        {agents.map((agent) => (
          <AgentRow key={agent.id} agent={agent} onRetry={onRetry} />
        ))}
      </div>
    </div>
  );
}
