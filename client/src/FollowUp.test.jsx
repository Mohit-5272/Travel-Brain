import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import App from "./App";

vi.mock("axios", () => ({ default: { get: async () => ({ data: { trips: [] } }) } }));
vi.mock("./components/WorldMapBackground.jsx", () => ({ default: () => null }));
vi.mock("./components/FlightPathAnimation.jsx", () => ({ default: () => null }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("keeps the weather question visible above a separate answer without repeating the plan", async () => {
  let stream;
  vi.stubGlobal("EventSource", class {
    constructor() { stream = this; }
    close() {}
  });
  const scroll = vi.fn();
  const original = Element.prototype.scrollIntoView;
  Element.prototype.scrollIntoView = scroll;
  vi.stubGlobal("requestAnimationFrame", fn => { fn(); return 1; });
  vi.stubGlobal("cancelAnimationFrame", vi.fn());

  const itinerary = "## Day 1\n\nExplore the Seine\n\n---\n\n";
  async function ask(message, turn, weather_results) {
    const input = screen.getByLabelText("Describe your trip");
    fireEvent.change(input, { target: { value: message } });
    fireEvent.submit(input.closest("form"));
    await act(async () => {
      stream.onmessage({ data: JSON.stringify({
        type: "done", thread_id: "paris", destination: "Paris", turn, weather_results,
        answer: "# Trip plan\n\n" + itinerary, itinerary,
      }) });
      stream.onmessage({ data: JSON.stringify({ type: "trip_saved" }) });
    });
  }
  try {
    render(<App />);
    await screen.findByText("No saved trips yet.");
    await ask("Plan Paris", { route: "new_plan" });
    const question = "What is the weather in Paris?";
    await ask(question, { route: "weather", research: ["weather"], itinerary: "preserve" },
      JSON.stringify({ current: { city: "Paris", temperature_c: 18, condition: "Clear" }, daily: [] }));
    const bubble = screen.getByText(question).closest(".msg-user");
    expect(scroll.mock.contexts.at(-1)).toBe(bubble);
    const reply = within(bubble.nextElementSibling);
    expect(reply.getByText("Current Weather in Paris")).toBeInTheDocument();
    expect(reply.getByText(/18°C/)).toBeInTheDocument();
    expect(screen.getAllByText("Explore the Seine")).toHaveLength(1);
    expect(reply.queryByText("Explore the Seine")).toBeNull();
    fireEvent.click(reply.getByText("View full trip plan"));
    expect(reply.getByText("Explore the Seine")).toBeInTheDocument();
    fireEvent.click(reply.getByText("Show only this update"));
    expect(reply.queryByText("Explore the Seine")).toBeNull();
  } finally {
    if (original) Element.prototype.scrollIntoView = original;
    else delete Element.prototype.scrollIntoView;
  }
});
