import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import axios from "axios";
import App from "./App";

vi.mock("axios", () => ({ default: { get: vi.fn(), delete: vi.fn() } }));
vi.mock("./components/WorldMapBackground.jsx", () => ({ default: () => null }));
vi.mock("./components/FlightPathAnimation.jsx", () => ({ default: () => null }));
vi.mock("./components/ResultCard.jsx", () => ({
  ResultCard: ({ result }) => <p>{result.answer}</p>,
  ErrorCard: ({ message }) => <p>{message}</p>,
}));
vi.mock("./components/ChatInput.jsx", () => ({
  ChatInput: ({ disabled, onSend }) =>
    <button disabled={disabled} onClick={() => onSend("cheaper hotels")}>Send</button>,
}));

const trips = ["Paris", "Tokyo"].map(city => ({
  id: city, destination: city, thread_id: city + "-thread", query: "Visit " + city,
  full_result: { thread_id: city + "-thread", answer: city + " plan" },
}));
let streams;
class Stream {
  constructor(url) {
    this.thread = new URL(url, location.href).searchParams.get("thread_id");
    streams.push(this);
  }
  close = vi.fn();
  emit(data) { this.onmessage({ data: JSON.stringify(data) }); }
}

beforeEach(() => {
  streams = [];
  vi.stubGlobal("EventSource", Stream);
  vi.stubGlobal("requestAnimationFrame", () => 0);
  vi.stubGlobal("cancelAnimationFrame", vi.fn());
  axios.get.mockImplementation(async url => ({
    data: url === "/api/trips" ? { trips } : trips.find(t => url.endsWith(t.id)),
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.resetAllMocks();
});

const click = text => fireEvent.click(screen.getByText(text));
async function open(city) {
  click(city);
  await screen.findByText(city + " plan");
}

it("sends the selected Paris thread after Tokyo and after reload", async () => {
  const view = render(<App />);
  await screen.findByText("Tokyo");
  await open("Tokyo");
  await open("Paris");
  expect(axios.get).toHaveBeenCalledTimes(3);
  expect(streams).toHaveLength(0);
  click("Send");
  expect(streams[0].thread).toBe("Paris-thread");
  await act(async () => {
    streams[0].emit({ type: "done", thread_id: "Paris-thread", answer: "Paris hotels" });
    streams[0].emit({ type: "trip_saved" });
  });
  expect(screen.getByText("Paris hotels")).toBeInTheDocument();
  view.unmount();
  render(<App />);
  await screen.findByText("Paris");
  await open("Paris");
  click("Send");
  expect(streams[1].thread).toBe("Paris-thread");
});

function delayDetail() {
  let resolve;
  axios.get.mockImplementationOnce(() => new Promise(done => { resolve = done; }));
  return trip => act(async () => resolve({ data: trip }));
}

it("ignores a slow first click and blocks sending during selection", async () => {
  render(<App />);
  await screen.findByText("Paris");
  const finishParis = delayDetail();
  click("Paris");
  expect(screen.getByText("Send")).toBeDisabled();
  await open("Tokyo");
  await finishParis(trips[0]);
  expect(screen.queryByText("Paris plan")).toBeNull();
  click("Send");
  expect(streams[0].thread).toBe("Tokyo-thread");
  click("Paris");
  expect(axios.get).toHaveBeenCalledTimes(3);
  expect(screen.getAllByLabelText("Delete trip")[0]).toBeDisabled();
});

it.each([null, {}, { answer: "Wrong", thread_id: "other" }])(
  "keeps Tokyo when the Paris result is invalid (%j)", async full_result => {
    render(<App />);
    await screen.findByText("Tokyo");
    await open("Tokyo");
    axios.get.mockResolvedValueOnce({ data: { ...trips[0], full_result } });
    click("Paris");
    await screen.findByText(/Select it again/);
    expect(screen.getByText("Tokyo plan")).toBeInTheDocument();
    click("Send");
    expect(streams[0].thread).toBe("Tokyo-thread");
  }
);

it("cancels pending selection on New trip and ignores old stream callbacks", async () => {
  render(<App />);
  await screen.findByText("Tokyo");
  await open("Tokyo");
  const finishParis = delayDetail();
  click("Paris");
  click("New trip");
  await finishParis(trips[0]);
  click("Send");
  expect(streams[0].thread).toBe("");
  await act(async () => streams[0].emit({ type: "done", answer: "First", thread_id: "one" }));
  expect(screen.getByText("First")).toBeInTheDocument();
  expect(screen.getByText("Send")).toBeDisabled();
  click("New trip");
  click("Send");
  act(() => {
    streams[0].emit({ type: "trip_saved" });
    streams[0].onerror();
  });
  expect(streams[1].close).not.toHaveBeenCalled();
  expect(screen.getByText("Send")).toBeDisabled();
  expect(streams[1].thread).toBe("");
});

it("clears the conversation only when its own trip is deleted", async () => {
  render(<App />);
  await screen.findByText("Tokyo");
  await open("Tokyo");
  axios.delete.mockResolvedValue({});
  await act(async () => fireEvent.click(screen.getAllByLabelText("Delete trip")[0]));
  expect(screen.getByText("Tokyo plan")).toBeInTheDocument();
  await act(async () => fireEvent.click(screen.getByLabelText("Delete trip")));
  expect(screen.queryByText("Tokyo plan")).toBeNull();
  click("Send");
  expect(streams[0].thread).toBe("");
});

it("checks the exact save after disconnect without repeating the plan", async () => {
  render(<App />);
  await screen.findByText("Paris");
  await open("Paris");
  click("Send");
  const done = { type: "done", answer: "New hotels", thread_id: "Paris-thread", save_id: "v2" };
  await act(async () => {
    streams[0].emit(done);
    streams[0].onerror();
  });
  expect(screen.getByText("New hotels")).toBeInTheDocument();
  expect(screen.getByText("Send")).toBeDisabled();
  await act(async () => click("Paris"));
  expect(screen.getByText("New hotels")).toBeInTheDocument();
  expect(screen.getByText("Send")).toBeDisabled();
  axios.get.mockResolvedValueOnce({ data: { trips } })
    .mockResolvedValueOnce({ data: { ...trips[0], full_result: done } });
  await act(async () => click("Check again"));
  expect(streams).toHaveLength(1);
  expect(screen.getByText("Send")).toBeEnabled();
  click("Send");
  expect(streams[1].thread).toBe("Paris-thread");
});

it("replaces a live Tokyo thread and keeps Paris after a failed fetch", async () => {
  render(<App />);
  await screen.findByText("Tokyo");
  click("Send");
  await act(async () => {
    streams[0].emit({ type: "done", ...trips[1].full_result });
    streams[0].emit({ type: "trip_saved" });
  });
  await open("Paris");
  axios.get.mockRejectedValueOnce(new Error("offline"));
  click("Tokyo");
  await screen.findByText(/Select it again/);
  expect(screen.getByText("Paris plan")).toBeInTheDocument();
  click("Send");
  expect(streams[1].thread).toBe("Paris-thread");
});

it("keeps an unsaved result visible and blocks repeat submission", async () => {
  render(<App />);
  await screen.findByText("Paris");
  click("Send");
  await act(async () => {
    streams[0].emit({ type: "done", answer: "Unsaved plan", thread_id: "new", save_id: "turn" });
    streams[0].emit({ type: "trip_save_failed" });
    streams[0].onerror();
  });
  expect(screen.getByText("Unsaved plan")).toBeInTheDocument();
  expect(screen.getByText(/was not saved/)).toBeInTheDocument();
  expect(screen.getByText("Send")).toBeDisabled();
  expect(streams).toHaveLength(1);
});

it("clears an expired conversation and requires a fresh start", async () => {
  render(<App />);
  await screen.findByText("Paris");
  await open("Paris");
  click("Send");
  await act(async () => streams[0].emit({
    type: "error", code: "INVALID_THREAD", error: "Trip unavailable",
  }));
  expect(screen.getByText("Send")).toBeDisabled();
  click("New trip");
  click("Send");
  expect(streams[1].thread).toBe("");
});

it.each([
  [["hotel", "final"], "Hotel Agent", "Retained"],
  [["final"], "Summary Agent", "Retained"],
  [["itinerary", "final"], "Itinerary Agent", "Running"],
])("uses the router's active agents %j", async (active_agents, running, itinerary) => {
  render(<App />);
  await screen.findByText("Paris");
  await open("Paris");
  click("Send");
  const progress = agent => act(() => streams[0].emit({
    type: "progress", agent, data: { active_agents },
  }));
  const row = name => screen.getByText(name).closest(".agent-row");
  progress("router");
  expect(row(running)).toHaveClass("agent-row-running");
  expect(row("Itinerary Agent")).toHaveClass("agent-row-" + itinerary.toLowerCase());
  if (active_agents.length > 1) progress(active_agents[0]);
  expect(row("Summary Agent")).toHaveClass("agent-row-running");
});
