import { useState, useCallback, useRef, useEffect } from "react";
import axios from "axios";

/**
 * Initial agent states — matches the LangGraph nodes in execution order.
 * Status: "waiting" | "running" | "done" | "failed"
 */
const INITIAL_AGENTS = [
  { id: "router",    node: "router_agent",    name: "Router Agent",    task: "Analysing your request",          status: "waiting", preview: null, error: null },
  { id: "flight",    node: "flight_agent",    name: "Flight Agent",    task: "Finding flight options",          status: "waiting", preview: null, error: null },
  { id: "hotel",     node: "hotel_agent",     name: "Hotel Agent",     task: "Searching for accommodations",    status: "waiting", preview: null, error: null },
  { id: "weather",   node: "weather_agent",   name: "Weather Agent",   task: "Getting weather forecast",        status: "waiting", preview: null, error: null },
  { id: "visa",      node: "visa_agent",      name: "Visa Agent",      task: "Checking entry requirements",     status: "waiting", preview: null, error: null },
  { id: "itinerary", node: "itinerary_agent", name: "Itinerary Agent", task: "Planning your activities",        status: "waiting", preview: null, error: null },
  { id: "final",     node: "final_agent",     name: "Summary Agent",   task: "Writing your final trip plan",    status: "waiting", preview: null, error: null },
];

/**
 * The first 4 data agents (after router) may run in parallel.
 * itinerary and final are sequential after.
 */
const PARALLEL_AGENT_IDS = new Set(["flight", "hotel", "weather", "visa"]);

/**
 * Update agent status and advance the pipeline correctly.
 *
 * Router phase:
 *   - When router finishes, mark data agents (or whichever subset ran) as "running"
 *
 * Parallel phase (flight/hotel/weather/visa):
 *   - Mark the completed agent "done"
 *   - Only start "itinerary" once ALL active parallel agents are done
 *
 * Sequential phase (itinerary → final):
 *   - When itinerary finishes, start final
 */
function updateAgents(prev, agentId, status, preview, errorMsg, activeAgents = null) {
  // 1. Mark the completed agent (ensure preview is strictly string or null, never an object)
  const previewText = typeof preview === "string" ? preview : (preview?.preview || null);
  const updated = prev.map((a) =>
    a.id === agentId
      ? { ...a, status, preview: previewText, error: errorMsg || null }
      : a
  );

  if (status !== "done") return updated;

  // 2. Router done → start data agents that are still "waiting"
  //    Problem 7 fix: if active_agents is provided by the backend, mark agents
  //    NOT in the active list as "retained" (skipped this turn, preserved from prior).
  //    If no active_agents info, fall back to marking all parallel agents as running.
  if (agentId === "router") {
    const activeSet = activeAgents ? new Set(activeAgents) : null;
    return updated.map((a) => {
      if (!PARALLEL_AGENT_IDS.has(a.id) || a.status !== "waiting") return a;
      if (activeSet) {
        return activeSet.has(a.id)
          ? { ...a, status: "running" }
          : { ...a, status: "retained", preview: "Preserved from previous turn" };
      }
      return { ...a, status: "running" };
    });
  }

  // 3. Parallel phase complete? Start itinerary once all running parallel agents are done
  if (PARALLEL_AGENT_IDS.has(agentId)) {
    // "retained" agents count as resolved (not running) — only wait for truly active ones
    const activePar = updated.filter(
      (a) => PARALLEL_AGENT_IDS.has(a.id) && a.status !== "waiting" && a.status !== "retained"
    );
    const allParallelDone = activePar.length > 0 && activePar.every((a) => a.status === "done");

    if (allParallelDone) {
      return updated.map((a) =>
        a.id === "itinerary" && a.status === "waiting"
          ? { ...a, status: "running" }
          : a
      );
    }
    return updated;
  }

  // 4. Itinerary done → start final
  if (agentId === "itinerary") {
    return updated.map((a) =>
      a.id === "final" && a.status === "waiting"
        ? { ...a, status: "running" }
        : a
    );
  }

  return updated;
}

export function useTravel() {
  const [loading, setLoading]         = useState(false);
  const [result, setResult]           = useState(null);
  const [error, setError]             = useState(null);
  const [threadId, setThreadId]       = useState(null);
  const [agents, setAgents]           = useState(INITIAL_AGENTS);
  // Incremented each time a trip is confirmed saved in the DB (trip_saved SSE event).
  // Used by TripSidebar as a refreshTrigger so it re-fetches only after the DB write commits.
  const [tripSavedCount, setTripSavedCount] = useState(0);

  // Keep a ref to the active EventSource so we can close it on reset/unmount
  const esRef = useRef(null);
  const [saveState, setSaveState] = useState("idle");
  const pending = useRef(null);

  const disconnect = useCallback(() => {
    esRef.current?.close();
    esRef.current = null;
    pending.current = null;
  }, []);
  useEffect(() => disconnect, [disconnect]);

  const confirmSave = useCallback(() => {
    disconnect();
    setSaveState("idle");
    setTripSavedCount(c => c + 1);
  }, [disconnect]);

  const checkSave = useCallback(async () => {
    const turn = pending.current;
    if (!turn) return;
    setSaveState("checking");
    try {
      const options = { timeout: 5000, withCredentials: true };
      const list = await axios.get("/api/trips", options);
      if (pending.current !== turn) return;
      const row = list.data.trips.find(t => t.thread_id === turn.thread_id);
      if (row && turn.save_id) {
        const { data } = await axios.get(`/api/trips/${row.id}`, options);
        if (pending.current !== turn) return;
        if (data.thread_id === turn.thread_id && data.full_result?.save_id === turn.save_id) {
          confirmSave();
          return;
        }
      }
    } catch {
      // Verification can be retried without running the agents again.
    }
    if (pending.current === turn) setSaveState("unconfirmed");
  }, [confirmSave]);

  const restoreTrip = useCallback((trip) => {
    const id = trip?.thread_id;
    const saved = trip?.full_result;
    const unresolved = pending.current;
    if (unresolved && unresolved.thread_id === id &&
        (!unresolved.save_id || unresolved.save_id !== saved?.save_id)) {
      throw new Error("This saved version predates the pending update");
    }
    if (typeof id !== "string" || !id.trim() || id !== id.trim() ||
        typeof saved?.answer !== "string" || !saved.answer.trim() ||
        (saved.thread_id !== undefined && saved.thread_id !== id) ||
        (trip.query != null && typeof trip.query !== "string")) {
      throw new Error("Invalid saved trip");
    }
    disconnect();
    setSaveState("idle");
    setThreadId(id);
    setResult(saved);
    setError(null);
    setAgents(INITIAL_AGENTS);
    setLoading(false);
  }, [disconnect]);

  const plan = useCallback(
    (message) =>
      new Promise((resolve, reject) => {
        // Close any in-flight stream from a previous call
        if (esRef.current) {
          esRef.current.close();
          esRef.current = null;
        }

        setLoading(true);
        setError(null);
        setResult(null);

        // Router agent starts running immediately.
        // Data agents (flight/hotel/weather/visa) wait for the router's decision.
        // itinerary and final start only after the parallel/data phase completes.
        setAgents(
          INITIAL_AGENTS.map((a) => ({
            ...a,
            status: a.id === "router" ? "running" : "waiting",
          }))
        );

        const params = new URLSearchParams({
          message,
          thread_id: threadId || "",
        });

        const es = new EventSource(`/api/travel/stream?${params.toString()}`, {
          withCredentials: true,   // send session cookie so Express reads credentials
        });
        esRef.current = es;

        es.onmessage = (event) => {
          if (esRef.current !== es) return;
          let data;
          try {
            data = JSON.parse(event.data);
          } catch {
            return; // ignore malformed lines
          }

          if (pending.current) {
            if (data.type === "trip_saved") confirmSave();
            else if (data.type === "trip_save_failed") {
              es.close();
              esRef.current = null;
              setThreadId(null);
              setSaveState("failed");
            }
            else if (data.type === "error") es.onerror();
            return;
          }

          // ── Progress event: one agent just finished ──────────────────────
          if (data.type === "progress") {
            const preview = data.data?.preview || null;
            const activeAgents = data.data?.active_agents || null;
            setAgents((prev) =>
              updateAgents(prev, data.agent, "done", preview, null, activeAgents)
            );
          }

          // ── Done: all agents finished, full result available ─────────────
          if (data.type === "done") {
            // ⚠️  Do NOT close the EventSource here — keep it open to wait
            // for the "trip_saved" event (emitted after the DB write commits).
            // The UI shows the result immediately; sidebar refreshes only after
            // the server confirms the trip is in the database.

            // Mark all agents done (in case any were missed).
            // "retained" agents keep their status so the UI shows "Preserved from previous turn".
            setAgents((prev) => prev.map((a) =>
              a.status === "retained" ? a : { ...a, status: "done" }
            ));

            const fullResult = {
              success:         true,
              thread_id:       data.thread_id,
              answer:          data.answer || "",
              flight_results:  data.flight_results || "",
              hotel_results:   data.hotel_results || "",
              weather_results: data.weather_results || "",
              visa_results:    data.visa_results   || "",
              itinerary:       data.itinerary || "",
              llm_calls:       data.llm_calls || 0,
              // Calendar export metadata supplied by run_agent.py
              destination:     data.destination || "",
              start_date:      data.start_date  || "",
            };

            pending.current = data;
            setSaveState("saving");
            setThreadId(data.thread_id || threadId);
            setResult(fullResult);
            setLoading(false);
            resolve(fullResult);
            // EventSource stays open — trip_saved will close it
          }

          // ── Error: Python reported a failure ─────────────────────────────
          if (data.type === "error") {
            if (data.code === "INVALID_THREAD") {
              setThreadId(null);
              setSaveState("invalid");
              setTripSavedCount(c => c + 1);
            }
            es.close();
            esRef.current = null;

            setAgents((prev) =>
              prev.map((a) =>
                a.status === "running" ? { ...a, status: "failed", error: data.error } : a
              )
            );

            const err = new Error(data.error || "Planning failed.");
            err.missing = data.missing || [];
            err.kind    = err.missing.length > 0 ? "setup" : "server";

            setError(err);
            setLoading(false);
            reject(err);
          }
        };

        // ── Network / connection error ─────────────────────────────────────
        es.onerror = () => {
          if (esRef.current !== es) return;
          es.close();
          esRef.current = null;
          if (pending.current) {
            checkSave();
            return;
          }

          setAgents((prev) =>
            prev.map((a) =>
              a.status === "running" ? { ...a, status: "failed", error: "Connection lost" } : a
            )
          );

          const err = new Error("Stream connection lost. Please try again.");
          err.kind = "network";
          setError(err);
          setLoading(false);
          reject(err);
        };
      }),
    [threadId, checkSave, confirmSave]
  );

  const reset = useCallback(() => {
    disconnect();
    setSaveState("idle");
    setThreadId(null);
    setResult(null);
    setError(null);
    setAgents(INITIAL_AGENTS);
    setLoading(false);
  }, [disconnect]);

  return { loading, result, error, threadId, agents, plan, reset, tripSavedCount,
    restoreTrip, saveState, checkSave };
}
