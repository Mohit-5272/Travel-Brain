import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { AgentPanel } from './AgentPanel';

describe('AgentPanel', () => {
  it('renders all agents with their names and tasks', () => {
    const agents = [
      { id: 'flight', name: 'Flight Agent', task: 'Searching for flights', status: 'searching' },
      { id: 'hotel', name: 'Hotel Agent', task: 'Finding accommodations', status: 'idle' },
      { id: 'weather', name: 'Weather Agent', task: 'Checking forecast', status: 'done' },
      { id: 'itinerary', name: 'Itinerary Agent', task: 'Creating schedule', status: 'failed' }
    ];
    const onRetry = vi.fn();

    const { container } = render(<AgentPanel agents={agents} onRetry={onRetry} />);

    expect(screen.getByText('Flight Agent')).toBeTruthy();
    expect(screen.getByText('Hotel Agent')).toBeTruthy();
    expect(screen.getByText('Weather Agent')).toBeTruthy();
    expect(screen.getByText('Itinerary Agent')).toBeTruthy();
    expect(container.querySelector('.agent-panel')).toBeTruthy();
  });

  it('displays correct status badges', () => {
    const agents = [
      { id: 'flight', name: 'Flight Agent', task: 'Looking for flights', status: 'searching' },
      { id: 'hotel', name: 'Hotel Agent', task: 'Finding hotels', status: 'done' }
    ];

    const { container } = render(<AgentPanel agents={agents} onRetry={vi.fn()} />);

    const badges = container.querySelectorAll('.status-badge');
    expect(badges.length).toBe(2);
    expect(badges[0].getAttribute('data-state')).toBe('searching');
    expect(badges[1].getAttribute('data-state')).toBe('done');
  });

  it('shows retry button only for failed agents', () => {
    const agents = [
      { id: 'flight', name: 'Flight Agent', task: 'Task', status: 'done' },
      { id: 'hotel', name: 'Hotel Agent', task: 'Task', status: 'failed' }
    ];

    render(<AgentPanel agents={agents} onRetry={vi.fn()} />);

    const retryButtons = screen.getAllByText('Retry');
    expect(retryButtons).toHaveLength(1);
  });
});
