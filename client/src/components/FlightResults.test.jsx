import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { FlightResults } from './FlightResults';

describe('FlightResults', () => {
  it('renders a dated provider snapshot with local segments and party total', () => {
    const fare = { id: '1', source: 'provider', provider: 'Google Flights via SerpApi',
      retrieved_at: '2026-12-18T07:09:29+00:00', travelers: 2, cabin: 'economy',
      coverage: 'one_way', basis: 'party', currency: 'USD', amount: '264', high: '264',
      legs: [{ from: 'Delhi', to: 'Mumbai', segments: [{ number: '6E 353', airline: 'IndiGo',
        from: 'DEL', to: 'BOM', departure: '2027-02-15 03:30', arrival: '2027-02-15 05:55' }] }] };
    render(<FlightResults data={{ ...fare, options: [fare], total_price: '$264.00' }} />);
    expect(screen.getByText(/Google Flights via SerpApi/)).toBeInTheDocument();
    expect(screen.getByText(/IndiGo 6E 353/)).toHaveTextContent('BOM 2027-02-15 05:55');
    expect(screen.getByText(/Fare snapshot/)).toHaveTextContent(fare.retrieved_at);
    expect(screen.getByText('$264.00')).toBeInTheDocument();
  });
  it('shows the selected Japan estimate once for the whole group', () => {
    const fare = { id: '1', source: 'estimate', travelers: 2, coverage: 'return',
      basis: 'per_person', currency: 'USD', amount: '400', high: '400',
      legs: [{ from: 'Delhi', to: 'Japan' }, { from: 'Japan', to: 'Delhi' }] };
    render(<FlightResults data={{ ...fare, options: [fare], total_price: '$800.00' }} />);
    expect(screen.getByText('$800.00')).toBeInTheDocument();
    expect(screen.getByText(/No live quote/)).toBeInTheDocument();
    expect(screen.getByText(/USD 400 per person/)).toBeInTheDocument();
  });
  const validFlightData = {
    legs: [
      {
        from: 'New York (JFK)',
        to: 'London (LHR)',
        date: '2024-06-15',
        airline: 'British Airways',
        duration: '7h 30m',
        layover: '2h in Dublin',
        price_per_person: 650
      },
      {
        from: 'London (LHR)',
        to: 'New York (JFK)',
        date: '2024-06-25',
        airline: 'American Airlines',
        duration: '8h 15m',
        price_per_person: 700
      }
    ],
    total_price: 1350,
    currency: '$'
  };

  it('should render structured flight data when valid JSON is provided', () => {
    const { container } = render(<FlightResults data={validFlightData} />);

    // Check that heading is rendered
    expect(screen.getByText('Flight Options')).toBeTruthy();

    // Check that flight legs are rendered (multiple occurrences expected)
    expect(screen.getAllByText('New York (JFK)').length).toBeGreaterThan(0);
    expect(screen.getAllByText('London (LHR)').length).toBeGreaterThan(0);

    // Check that airlines are displayed
    expect(screen.getByText('British Airways')).toBeTruthy();
    expect(screen.getByText('American Airlines')).toBeTruthy();

    // Check that durations are displayed
    expect(screen.getByText('7h 30m')).toBeTruthy();
    expect(screen.getByText('8h 15m')).toBeTruthy();

    // Check that layover is displayed
    expect(screen.getByText('2h in Dublin')).toBeTruthy();

    // Check that total price is displayed
    expect(screen.getByText('Total:')).toBeTruthy();
    expect(screen.getByText('$1350')).toBeTruthy();

    // Check that flight cards exist
    const flightCards = container.querySelectorAll('.flight-card');
    expect(flightCards).toHaveLength(2);
  });

  it('should parse JSON string and render correctly', () => {
    const jsonString = JSON.stringify(validFlightData);
    const { container } = render(<FlightResults data={jsonString} />);

    expect(screen.getByText('Flight Options')).toBeTruthy();
    expect(screen.getByText('British Airways')).toBeTruthy();

    const flightCards = container.querySelectorAll('.flight-card');
    expect(flightCards).toHaveLength(2);
  });

  it('should fallback to markdown renderer when JSON parsing fails', () => {
    const markdownData = `
# Flight Options

Here are your flights:

| From | To | Date | Airline | Price |
|------|----|----- |---------|-------|
| JFK  | LHR | 2024-06-15 | BA | $650 |
| LHR  | JFK | 2024-06-25 | AA | $700 |
    `;

    const { container } = render(<FlightResults data={markdownData} />);

    // Should render markdown container
    const mdContainer = container.querySelector('.md');
    expect(mdContainer).toBeTruthy();

    // Should NOT render flight-results structure
    const flightResults = container.querySelector('.flight-results');
    expect(flightResults).toBeFalsy();

    // Markdown should contain the table text content
    expect(container.textContent).toContain('Flight Options');
    expect(container.textContent).toContain('JFK');
  });

  it('should fallback to markdown when data is invalid JSON object', () => {
    const invalidData = { invalid: 'structure' };

    const { container } = render(<FlightResults data={invalidData} />);

    // Should render markdown fallback (empty in this case)
    const mdContainer = container.querySelector('.md');
    expect(mdContainer).toBeTruthy();
  });

  it('should render flight card without layover when not provided', () => {
    const dataWithoutLayover = {
      legs: [
        {
          from: 'New York (JFK)',
          to: 'Los Angeles (LAX)',
          date: '2024-07-10',
          airline: 'Delta',
          duration: '6h 15m',
          price_per_person: 350
        }
      ],
      total_price: 350,
      currency: '$'
    };

    const { container } = render(<FlightResults data={dataWithoutLayover} />);

    expect(screen.getByText('New York (JFK)')).toBeTruthy();
    expect(screen.getByText('Delta')).toBeTruthy();

    // Check that Layover label doesn't exist for this card
    const details = container.querySelectorAll('.detail small');
    const layoverLabels = Array.from(details).filter(el => el.textContent === 'Layover');
    expect(layoverLabels).toHaveLength(0);
  });

  it('should display currency symbol from data', () => {
    const euroData = {
      ...validFlightData,
      currency: '€'
    };

    render(<FlightResults data={euroData} />);

    expect(screen.getByText('€1350')).toBeTruthy();
  });

  it('should render arrow icon in flight route', () => {
    const { container } = render(<FlightResults data={validFlightData} />);

    const arrows = container.querySelectorAll('.flight-route .arrow');
    expect(arrows).toHaveLength(2); // One for each leg
  });

  it('should render all flight details in grid layout', () => {
    const { container } = render(<FlightResults data={validFlightData} />);

    const detailsContainers = container.querySelectorAll('.flight-details');
    expect(detailsContainers).toHaveLength(2); // One for each leg

    // Check that first leg has all details
    const firstLegDetails = detailsContainers[0].querySelectorAll('.detail');
    expect(firstLegDetails.length).toBeGreaterThanOrEqual(3); // At least date, airline, duration
  });

  it('should render price per person for each leg', () => {
    const { container } = render(<FlightResults data={validFlightData} />);

    const prices = container.querySelectorAll('.flight-price');
    expect(prices).toHaveLength(2);

    expect(prices[0].textContent).toContain('650');
    expect(prices[0].textContent).toContain('per person');
    expect(prices[1].textContent).toContain('700');
    expect(prices[1].textContent).toContain('per person');
  });
});
