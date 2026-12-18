import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { ChatInput } from "./ChatInput.jsx";
import { Hero } from "./Hero.jsx";
import { localDate, tripExamples } from "../utils/tripPrompt.js";

const change = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

describe("Trip Builder", () => {
  it("previews the outbound date, group size, budget and preferences before sending", () => {
    const onSend = vi.fn();
    render(<ChatInput onSend={onSend} />);
    fireEvent.click(screen.getByLabelText("Open trip builder"));
    change("Destination", "Bali");
    change("From", "Singapore");
    change("Nationality", "  iNdIaN  ");
    change("Duration", "4");
    change("Adults", "3");
    change("Total budget (USD)", "2400");
    change("Flight departure date", "2099-01-02");
    change("Additional details", "Keep it relaxed. Start after 10 am.");
    const preview = screen.getByText(/Plan a 4-day trip/).textContent;
    expect(preview).toContain("from Singapore to Bali for 3 adults");
    expect(preview).toContain('Nationality: "India". Additional details:');
    expect(preview).toContain("one-way flights departing on 2099-01-02");
    expect(preview).toContain("$2400 for the group");
    expect(preview).toContain("Keep it relaxed. Start after 10 am.");
    fireEvent.click(screen.getByText("Use this prompt"));
    expect(onSend).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Describe your trip")).toHaveValue(preview);
    fireEvent.click(screen.getByLabelText("Plan trip"));
    expect(onSend).toHaveBeenCalledWith(preview);
  });

  it("rejects unknown or multiple passports and allows correction or omission", () => {
    render(<ChatInput onSend={vi.fn()} />);
    fireEvent.click(screen.getByLabelText("Open trip builder"));
    const submit = screen.getByText("Use this prompt");
    for (const value of ["Korea", "Indian & British", "Atlantis"]) {
      change("Nationality", value);
      expect(submit).toBeDisabled();
    }
    change("Nationality", "U.S.A.");
    expect(screen.getByText(/Plan a 7-day trip/)).toHaveTextContent('Nationality: "United States"');
    change("Nationality", "  ");
    expect(submit).toBeEnabled();
    expect(screen.getByText(/Plan a 7-day trip/)).not.toHaveTextContent("Nationality");
  });

  it("blocks past dates and unsupported party sizes without requiring optional preferences", () => {
    render(<ChatInput onSend={vi.fn()} />);
    fireEvent.click(screen.getByLabelText("Open trip builder"));
    const form = screen.getByRole("form", { name: "Trip Builder" });
    change("Flight departure date", "2000-01-01");
    expect(form).toBeInvalid();
    change("Flight departure date", localDate());
    change("Adults", "10");
    expect(form).toBeInvalid();
    change("Adults", "1");
    expect(form).toBeValid();
    expect(screen.getByText(/Plan a 7-day trip/)).toHaveTextContent("for 1 adult.");
  });
});

describe("Starter trips", () => {
  it("sends a complete dated request for each card", () => {
    const send = vi.fn();
    render(<Hero onSend={send} />);
    const cards = screen.getAllByRole("button");
    expect(cards).toHaveLength(4);
    cards.forEach(card => fireEvent.click(card));
    for (const [prompt] of send.mock.calls) {
      expect(prompt).toMatch(/from .+ to .+ for [12] adults?\./);
      expect(prompt).toMatch(/one-way flights departing on \d{4}-\d{2}-\d{2}/);
      expect(prompt).toContain("total trip budget");
      expect(prompt).toMatch(/Nationality: "(Bangladeshi|Indian|Singaporean|British)"\./);
      expect(prompt.split("Additional details: ")[1].length).toBeGreaterThan(100);
    }
  });

  it("keeps departure dates ahead of the local calendar across year boundaries", () => {
    const today = new Date(2030, 11, 31, 23, 45);
    for (const example of tripExamples(today)) {
      expect(example.flightDate.startsWith("2031-")).toBe(true);
      if (example.destination === "Bali") {
        expect(new Date(example.flightDate + "T12:00:00").getDay()).toBe(5);
      }
    }
  });
});
