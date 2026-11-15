export function StatusDot({ config }) {
  let state = "checking";
  let text = "Checking…";
  let title = "Checking API status";

  if (config === null) {
    state = "down";
    text = "API unreachable";
    title = "Could not reach the server";
  } else if (config?.ready) {
    state = "ok";
    text = "API connected";
    title = "All keys configured — open settings";
  } else {
    state = "setup";
    text = "No Live API";
    title = "No API keys configured — open settings";
  }

  return (
    <button className="status" data-state={state} type="button" title={title}>
      <span className="status-dot" />
      <span className="status-text">{text}</span>
    </button>
  );
}
