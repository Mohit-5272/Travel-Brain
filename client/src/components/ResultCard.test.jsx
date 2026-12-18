import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { ResultCard } from './ResultCard';

describe('Weather in the trip result', () => {
  it('renders saved weather JSON with current conditions and a forecast table', () => {
    const weather = {
      current: { city: 'Paris', temperature_c: 18, condition: 'Clear' },
      daily: [{ date: '2030-06-01', high_c: 22, low_c: 11, note: 'Sunny' }],
    };
    render(<ResultCard result={{ weather_results: JSON.stringify(weather) }} />);
    expect(screen.getByRole('heading', { name: 'Current Weather in Paris' })).toBeTruthy();
    expect(screen.getByRole('cell', { name: 'Sunny' })).toBeTruthy();
  });

  it('renders forecast markdown on a full trip', () => {
    render(<ResultCard result={{ weather_results: '**Tokyo** — light rain' }} />);
    expect(screen.getByRole('heading', { name: /Weather Forecast/ })).toBeTruthy();
    expect(screen.getByText('Tokyo').tagName).toBe('STRONG');
  });

  it('shows the fallback for a weather follow-up without a forecast', () => {
    const turn = { route: 'weather', research: ['weather'], itinerary: 'preserve' };
    render(<ResultCard result={{ turn, weather_results: '' }} />);
    expect(screen.getByText('Weather information is currently unavailable.')).toBeTruthy();
  });
});

describe('ResultCard - Table Rendering', () => {
  it('should render markdown tables with remark-gfm plugin', () => {
    const mockResult = {
      answer: `
# Flight Options

Here are the available flights:

| Flight | Price | Duration |
|--------|-------|----------|
| AA123  | $500  | 3h 45m   |
| BA456  | $600  | 4h 10m   |
| UA789  | $550  | 3h 55m   |

Choose the option that works best for your schedule.
      `
    };

    const { container } = render(<ResultCard result={mockResult} query="Find flights to Paris" />);

    // Check that the table element is rendered
    const table = container.querySelector('table');
    expect(table).toBeTruthy();

    // Check that table headers are rendered
    const headers = container.querySelectorAll('th');
    expect(headers).toHaveLength(3);
    expect(headers[0].textContent).toBe('Flight');
    expect(headers[1].textContent).toBe('Price');
    expect(headers[2].textContent).toBe('Duration');

    // Check that table rows are rendered
    const rows = container.querySelectorAll('tbody tr');
    expect(rows).toHaveLength(3);

    // Check first row content
    const firstRowCells = rows[0].querySelectorAll('td');
    expect(firstRowCells[0].textContent).toBe('AA123');
    expect(firstRowCells[1].textContent).toBe('$500');
    expect(firstRowCells[2].textContent).toBe('3h 45m');
  });

  it('should render tables with collapsed rows (edge case)', () => {
    const mockResult = {
      answer: `
| Destination | Rating |
|-------------|--------|
| Paris       | 5/5    |
| London      | 4/5    |
      `
    };

    const { container } = render(<ResultCard result={mockResult} query="Test query" />);

    const table = container.querySelector('table');
    expect(table).toBeTruthy();

    const rows = container.querySelectorAll('tbody tr');
    expect(rows).toHaveLength(2);
  });

  it('should handle tables with various content types', () => {
    const mockResult = {
      answer: `
| City   | Temperature | Weather   | Notes           |
|--------|-------------|-----------|-----------------|
| Paris  | 22°C        | Sunny     | Pack sunscreen  |
| London | 18°C        | Cloudy    | Bring umbrella  |
| Rome   | 25°C        | Clear     | Stay hydrated   |
      `
    };

    const { container } = render(<ResultCard result={mockResult} query="Weather forecast" />);

    const table = container.querySelector('table');
    expect(table).toBeTruthy();

    // Verify all columns are present
    const headers = container.querySelectorAll('th');
    expect(headers).toHaveLength(4);

    // Verify rows
    const rows = container.querySelectorAll('tbody tr');
    expect(rows).toHaveLength(3);
  });

  it('should render text content outside of tables normally', () => {
    const mockResult = {
      answer: `
# Travel Summary

The following table shows your options:

| Option | Cost |
|--------|------|
| A      | $100 |
| B      | $200 |

Please select one of the above options.
      `
    };

    const { container } = render(<ResultCard result={mockResult} query="Test" />);

    // Check that both table and regular text are rendered
    const table = container.querySelector('table');
    expect(table).toBeTruthy();

    const heading = screen.getByText('Travel Summary');
    expect(heading).toBeTruthy();

    const paragraph = screen.getByText(/Please select one of the above options/);
    expect(paragraph).toBeTruthy();
  });
});

vi.mock("../utils/calendar.js", async importOriginal => ({
  ...(await importOriginal()), downloadICS: vi.fn(),
}));
import { downloadICS } from "../utils/calendar.js";

it("renders the itinerary once and exports the same day to the calendar", () => {
  const itinerary = "## Day 3\n\n### Morning\n\nCafé by the river\n\n---\n\n";
  const result = { answer: "# Plan\n\n" + itinerary, itinerary, destination: "Paris", start_date: "2027-05-10" };
  render(<ResultCard result={result} query="Cheaper hotels" />);
  expect(screen.getAllByText("Café by the river")).toHaveLength(1);
  fireEvent.click(screen.getByTitle("Export to Calendar (.ics)"));
  const [calendar] = downloadICS.mock.calls[0];
  expect(calendar).toContain("DTSTART:20270512T090000");
  expect(calendar).toContain("LOCATION:Paris");
  expect(calendar).toContain("DESCRIPTION:Café by the river");
});

it("shows only the edited day and still exports the whole trip", () => {
  const itinerary = "## Day 1\n\n### Morning\n\nGardens\n\n---\n\n## Day 2\n\n### Morning\n\nLouvre\n\n---\n\n";
  const result = { answer: "# Paris\n\n" + itinerary, itinerary, destination: "Paris", start_date: "2027-05-10",
    turn: { route: "itinerary", research: [], itinerary: "edit", day: 2 } };
  render(<ResultCard result={result} query="Change day 2" />);
  expect(screen.queryByText("Gardens")).toBeNull();
  expect(screen.getByText("Louvre")).toBeInTheDocument();
  fireEvent.click(screen.getByTitle("Export to Calendar (.ics)"));
  const [calendar] = downloadICS.mock.calls.at(-1);
  expect(calendar).toContain("Gardens");
  expect(calendar).toContain("Louvre");
});

it("keeps a hotel reply focused on hotels and the updated budget", () => {
  const result = { answer: "# Paris\n\n## Estimated Budget\n\n$400\n\n---\n\n## Final Tips\n\nBring water",
    itinerary: "## Day 1\n\nGardens", hotel_results: JSON.stringify([{ name: "Hotel Seine" }]),
    turn: { route: "hotel", research: ["hotel"], itinerary: "preserve" } };
  render(<ResultCard result={result} query="Cheaper hotels" />);
  expect(screen.getByText("Hotel Seine")).toBeInTheDocument();
  expect(screen.getByText("$400")).toBeInTheDocument();
  expect(screen.queryByText("Gardens")).toBeNull();
  expect(screen.queryByText("Bring water")).toBeNull();
});
