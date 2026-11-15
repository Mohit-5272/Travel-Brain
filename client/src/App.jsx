import { useState, useEffect, useRef } from "react";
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
  const { loading, plan, agents, reset: resetTrip, tripSavedCount } = useTravel();

  // Keys are configured server-side via .env — always ready
  const isReady = true;
  const [messages, setMessages] = useState([]); // { type: "user"|"result"|"error"|"loading", data, query?, kind? }
  // Fallback refresh counter — bumped 800ms after plan() resolves as insurance
  // in case the trip_saved SSE event was missed (e.g. proxy cut the connection).
  const [tripFallbackKey, setTripFallbackKey] = useState(0);

  const conversationRef = useRef(null);

  const hasMessages = messages.length > 0;

  // ─── Scroll to bottom ───────────────────────
  useEffect(() => {
    if (conversationRef.current) {
      requestAnimationFrame(() => {
        conversationRef.current.scrollTo({
          top: conversationRef.current.scrollHeight,
          behavior: "smooth",
        });
      });
    }
  }, [messages]);

  // ─── Send message ───────────────────────────
  async function handleSend(text) {
    if (loading) return;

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

      // Fallback: bump sidebar refresh 800ms after result arrives.
      // Primary refresh comes from trip_saved SSE event (tripSavedCount).
      // This covers the case where the SSE event is missed (proxy / network cut).
      setTimeout(() => setTripFallbackKey((k) => k + 1), 800);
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
        <TripSidebar refreshTrigger={tripSavedCount + tripFallbackKey} onSelectTrip={(trip) => {
          setMessages([
            { type: "user",   data: trip.query },
            { type: "result", data: trip.full_result, query: trip.query },
          ]);
        }} />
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
              <button className="btn btn-soft btn-sm" type="button" onClick={handleNewTrip}>
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                  <path d="M12 5v14M5 12h14" />
                </svg>
                <span className="btn-label">New trip</span>
              </button>

              <ThemeToggle onToggle={toggleTheme} />
            </div>
          </header>

          {/* conversation area */}
          <div className="conversation" ref={conversationRef}>
            {/* Hero — shown when no messages */}
            {!hasMessages && (
              <Hero onSend={handleSend} />
            )}

            {/* Messages */}
            <div className="messages">
              {messages.map((msg, i) => (
                <div key={i} className={`msg${msg.type === "user" ? " msg-user" : ""}`}>
                  {msg.type === "user" && (
                    <div className="bubble-user">{msg.data}</div>
                  )}
                  {msg.type === "result" && (
                    <ResultCard result={msg.data} query={msg.query} />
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
                      <AgentPanel agents={agents} onRetry={() => {}} />
                      <ProgressCard agents={agents} />
                    </>
                  )}
                </div>
              ))}
            </div>
          </div>

          {/* composer */}
          <div className={loading ? "is-locked" : ""}>
            <ChatInput
              onSend={handleSend}
              disabled={loading}
            />
          </div>
        </main>
      </div>

      {/* toast placeholder - can be enhanced later */}
    </>
  );
}

