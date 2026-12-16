import { useState, useEffect, useRef } from "react";
import axios from "axios";
import { useTravel } from "./hooks/useTravel";
import { useTheme } from "./hooks/useTheme";
import { ThemeToggle } from "./components/ThemeToggle.jsx";
import { Hero } from "./components/Hero.jsx";
import { ChatInput } from "./components/ChatInput.jsx";
import { ResultCard, ErrorCard } from "./components/ResultCard.jsx";
import { ProgressCard } from "./components/ProgressCard.jsx";
import { AgentPanel } from "./components/AgentPanel.jsx";
import WorldMapBackground from "./components/WorldMapBackground.jsx";
import FlightPathAnimation from "./components/FlightPathAnimation.jsx";
import { TripSidebar } from "./components/TripSidebar.jsx";

// Agent list is now driven by real streaming state from useTravel — no static mock needed.

export default function App() {
  const { theme, toggle: toggleTheme } = useTheme();
  // `agents` updates live via SSE as each LangGraph node completes
  const { loading, plan, agents, reset: resetTrip, tripSavedCount, threadId,
    restoreTrip, saveState, checkSave } = useTravel();

  // Keys are configured server-side via .env — always ready
  const isReady = true;
  const [messages, setMessages] = useState([]); // { type: "user"|"result"|"error"|"loading", data, query?, kind? }
  const selection = useRef(null);
  const [selecting, setSelecting] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [notice, setNotice] = useState("");
  const [sessionReady, setSessionReady] = useState(false);
  const busy = loading || deleting || saveState === "saving" || saveState === "checking";
  const locked = !sessionReady || busy || selecting || ["unconfirmed", "failed", "invalid"].includes(saveState);

  useEffect(() => () => selection.current?.abort(), []);

  async function handleSelect(trip) {
    if (busy) return;
    selection.current?.abort();
    const request = new AbortController();
    selection.current = request;
    setSelecting(true);
    setNotice("");
    try {
      const { data } = await axios.get(`/api/trips/${trip.id}`, {
        signal: request.signal, withCredentials: true, timeout: 10000,
      });
      if (request.signal.aborted) return;
      if (data.id !== trip.id || data.thread_id !== trip.thread_id) {
        throw new Error("Trip does not match selection");
      }
      restoreTrip(data);
      setMessages([
        { type: "user", data: data.query },
        { type: "result", data: data.full_result, query: data.query },
      ]);
    } catch {
      if (!request.signal.aborted) setNotice("Could not open this trip. Select it again to retry.");
    } finally {
      if (selection.current === request) {
        selection.current = null;
        setSelecting(false);
      }
    }
  }

  const latestQuestion = useRef(null);

  const hasMessages = messages.length > 0;

  // Anchor the latest question and the beginning of its answer, even when
  // the loading panel is replaced with a much taller result.
  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      latestQuestion.current?.scrollIntoView?.({ block: "start", behavior: "smooth" });
    });
    return () => cancelAnimationFrame(frame);
  }, [messages]);

  // ─── Send message ───────────────────────────
  async function handleSend(text) {
    if (locked || selection.current) return;
    setNotice("");

    // Add user message + loading indicator
    setMessages((prev) => [
      ...prev,
      { type: "user", data: text },
      { type: "loading" },
    ]);

    try {
      const result = await plan(text);

      // Replace loading with result
      setMessages((prev) => {
        const filtered = prev.filter((m) => m.type !== "loading");
        return [...filtered, { type: "result", data: result, query: text }];
      });

    } catch (err) {
      // Replace loading with error
      setMessages((prev) => {
        const filtered = prev.filter((m) => m.type !== "loading");
        return [...filtered, { type: "error", data: err.message || String(err), kind: err.kind || "server" }];
      });
    }
  }

  // ─── New trip ───────────────────────────────
  function handleNewTrip() {
    if (loading) return;
    selection.current?.abort();
    selection.current = null;
    setSelecting(false);
    setNotice("");
    resetTrip();
    setMessages([]);
  }

  // ─── Keyboard shortcuts ─────────────────────
  useEffect(() => {
    function handleKey(e) {
      if (e.key === "Escape") setMessages((m) => m); // no-op placeholder
    }
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, []);

  return (
    <>
      {/* World map background with flight path */}
      <WorldMapBackground />
      <FlightPathAnimation />

      {/* ambient background (aurora effect) */}
      <div className="aurora" aria-hidden="true">
        <span className="blob blob-1" />
        <span className="blob blob-2" />
        <span className="blob blob-3" />
        <span className="grid" />
      </div>

      <div className="layout">
        <TripSidebar refreshTrigger={tripSavedCount} onSelectTrip={handleSelect}
          onReady={setSessionReady}
          disabled={busy} selecting={selecting} onDeleting={setDeleting}
          onDeleted={trip => { if (trip.thread_id === threadId) handleNewTrip(); }}
          onDeleteError={() => setNotice("Could not delete this trip. Please try again.")}
        />
        <main className="main">
          {/* topbar */}
          <header className="topbar">
            <a className="brand" href="/">
              <span className="brand-mark" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M17.8 19.2 16 11l3.5-3.5a2.1 2.1 0 0 0-3-3L13 8 4.8 6.2a.8.8 0 0 0-.8 1.3L8 11l-2 2-2.2-.5a.6.6 0 0 0-.6 1L5 16l2.5 1.8a.6.6 0 0 0 1-.6L8 15l2-2 3.5 4a.8.8 0 0 0 1.3-.8Z" />
                </svg>
              </span>
              <span className="brand-text">
                <strong>TravelBrain</strong>
                <em>AI</em>
              </span>
            </a>

            <div className="topbar-actions">
              <button className="btn btn-soft btn-sm" type="button" disabled={loading || deleting} onClick={handleNewTrip}>
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                  <path d="M12 5v14M5 12h14" />
                </svg>
                <span className="btn-label">New trip</span>
              </button>

              <ThemeToggle onToggle={toggleTheme} />
            </div>
          </header>

          {/* conversation area */}
          <div className="conversation">
            {/* Hero — shown when no messages */}
            {!hasMessages && (
              <Hero onSend={handleSend} />
            )}

            {/* Messages */}
            <div className="messages">
              {messages.map((msg, i) => (
                <div key={i} ref={msg.type === "user" && i === messages.length - 2 ? latestQuestion : null}
                     className={`msg${msg.type === "user" ? " msg-user" : ""}`}>
                  {msg.type === "user" && (
                    <div className="bubble-user">{msg.data}</div>
                  )}
                  {msg.type === "result" && (
                    <ResultCard key={msg.data.save_id || msg.data.thread_id} result={msg.data} query={msg.query} />
                  )}
                  {msg.type === "error" && (
                    <ErrorCard
                      message={msg.data}
                      kind={msg.kind}
                    />
                  )}
                  {msg.type === "loading" && (
                    <>
                      {/* agents is live from the SSE stream — updates per node */}
                      <AgentPanel agents={agents} />
                      <ProgressCard agents={agents} />
                    </>
                  )}
                </div>
              ))}
            </div>
          </div>

          {/* composer */}
          <div className={locked ? "is-locked" : ""}>
            <div className="trip-feedback">
              {!sessionReady && <p role="status">Connecting to your trip history…</p>}
              {saveState === "failed" && <p role="alert">This result was not saved. Start a new trip to continue.</p>}
              {saveState === "invalid" && <p role="alert">This conversation is unavailable. Start a new trip.</p>}
              {notice && <p role="alert">{notice}</p>}
              {selecting && <p role="status">Opening trip…</p>}
              {saveState === "saving" && <p role="status">Saving trip…</p>}
              {saveState === "checking" && <p role="status">Checking saved trip…</p>}
              {saveState === "unconfirmed" && (
                <div role="alert">
                  Could not confirm this update was saved. Check again or start a new trip.
                  <button className="btn btn-soft btn-sm" disabled={selecting || deleting} onClick={checkSave}>Check again</button>
                </div>
              )}
            </div>
            <ChatInput
              onSend={handleSend}
              disabled={locked}
            />
          </div>
        </main>
      </div>

      {/* toast placeholder - can be enhanced later */}
    </>
  );
}

