import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { ResultCard } from './ResultCard';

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
