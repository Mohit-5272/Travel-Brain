import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { TripTips } from './TripTips';

describe('TripTips', () => {
  it('renders callout boxes for packing, insurance, and transport tips', () => {
    const data = {
      packing: 'Pack light layers and comfortable walking shoes.',
      insurance: 'Consider comprehensive travel insurance for international trips.',
      transport: 'Book airport transfers in advance for better rates.'
    };

    render(<TripTips data={data} />);

    expect(screen.getByText('Packing Tips')).toBeInTheDocument();
    expect(screen.getByText('Insurance Tips')).toBeInTheDocument();
    expect(screen.getByText('Transport Tips')).toBeInTheDocument();
    
    expect(screen.getByText('Pack light layers and comfortable walking shoes.')).toBeInTheDocument();
    expect(screen.getByText('Consider comprehensive travel insurance for international trips.')).toBeInTheDocument();
    expect(screen.getByText('Book airport transfers in advance for better rates.')).toBeInTheDocument();
  });

  it('renders only provided tip types', () => {
    const data = {
      packing: 'Pack essentials only.',
      insurance: 'Get travel insurance.'
    };

    render(<TripTips data={data} />);

    expect(screen.getByText('Packing Tips')).toBeInTheDocument();
    expect(screen.getByText('Insurance Tips')).toBeInTheDocument();
    expect(screen.queryByText('Transport Tips')).not.toBeInTheDocument();
  });

  it('parses JSON string correctly', () => {
    const jsonString = JSON.stringify({
      packing: 'Pack light.',
      insurance: 'Get insurance.',
      transport: 'Book early.'
    });

    render(<TripTips data={jsonString} />);

    expect(screen.getByText('Packing Tips')).toBeInTheDocument();
    expect(screen.getByText('Insurance Tips')).toBeInTheDocument();
    expect(screen.getByText('Transport Tips')).toBeInTheDocument();
  });

  it('falls back to markdown rendering on invalid JSON', () => {
    const markdownData = '## Trip Tips\n\n- Pack light\n- Get insurance';

    render(<TripTips data={markdownData} />);

    // Should render markdown, not callout boxes
    expect(screen.queryByText('Packing Tips')).not.toBeInTheDocument();
    expect(screen.getByText(/Trip Tips/i)).toBeInTheDocument();
  });

  it('falls back to markdown when data structure is invalid', () => {
    const invalidData = { someOtherField: 'value' };

    render(<TripTips data={invalidData} />);

    // Should fall back to markdown rendering
    expect(screen.queryByText('Packing Tips')).not.toBeInTheDocument();
  });

  it('renders icons in callout boxes', () => {
    const data = {
      packing: 'Pack light.',
      insurance: 'Get insurance.',
      transport: 'Book early.'
    };

    const { container } = render(<TripTips data={data} />);

    const icons = container.querySelectorAll('.callout-icon');
    expect(icons).toHaveLength(3);
    expect(icons[0]).toHaveTextContent('🎒');
    expect(icons[1]).toHaveTextContent('🛡️');
    expect(icons[2]).toHaveTextContent('🚗');
  });

  it('handles empty data gracefully', () => {
    const emptyData = {};

    render(<TripTips data={emptyData} />);

    // Should fall back to markdown rendering
    expect(screen.queryByText('Packing Tips')).not.toBeInTheDocument();
  });

  it('applies correct CSS classes', () => {
    const data = {
      packing: 'Pack light.',
      insurance: 'Get insurance.'
    };

    const { container } = render(<TripTips data={data} />);

    expect(container.querySelector('.trip-tips')).toBeInTheDocument();
    expect(container.querySelectorAll('.callout-box')).toHaveLength(2);
    expect(container.querySelectorAll('.callout-icon')).toHaveLength(2);
    expect(container.querySelectorAll('.callout-content')).toHaveLength(2);
    expect(container.querySelectorAll('.callout-title')).toHaveLength(2);
    expect(container.querySelectorAll('.callout-text')).toHaveLength(2);
  });
});
