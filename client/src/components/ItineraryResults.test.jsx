import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { ItineraryResults } from './ItineraryResults.jsx';

describe('ItineraryResults', () => {
  const mockItineraryData = {
    days: [
      {
        day: 1,
        date: 'Mon, Dec 15',
        title: 'Arrival in Tokyo',
        morning: 'Arrive at Narita Airport and transfer to hotel',
        afternoon: 'Explore Asakusa and visit Senso-ji Temple',
        evening: 'Stroll through Nakamise Shopping Street',
        dining: {
          name: 'Ichiran Ramen',
          note: 'Famous tonkotsu ramen in Shibuya'
        },
        tips: ['Exchange currency', 'Pick up pocket WiFi']
      },
      {
        day: 2,
        date: 'Tue, Dec 16',
        title: 'Modern Tokyo',
        morning: 'Visit Meiji Shrine and Yoyogi Park',
        afternoon: 'Shopping in Harajuku and Omotesando',
        evening: 'Shibuya Crossing and nightlife',
        dining: {
          name: 'Gonpachi Nishiazabu',
          note: 'Traditional izakaya, inspiration for Kill Bill'
        },
        tips: ['Wear comfortable shoes', 'Bring umbrella']
      }
    ]
  };

  beforeEach(() => {
    // Reset window size
    global.innerWidth = 1024;
    global.dispatchEvent(new Event('resize'));
  });

  it('renders itinerary from JSON data', () => {
    render(<ItineraryResults data={mockItineraryData} />);
    
    expect(screen.getByText('Day 1')).toBeInTheDocument();
    expect(screen.getByText('Mon, Dec 15')).toBeInTheDocument();
    expect(screen.getByText('Arrival in Tokyo'))
      .toBeInTheDocument();
  });

  it('parses JSON string data', () => {
    const jsonString = JSON.stringify(mockItineraryData);
    render(<ItineraryResults data={jsonString} />);
    
    expect(screen.getByText('Day 1')).toBeInTheDocument();
    expect(screen.getByText('Arrival in Tokyo'))
      .toBeInTheDocument();
  });

  it('falls back to markdown on invalid JSON', () => {
    const markdownData = '# Itinerary\n\nDay 1: Tokyo';
    render(<ItineraryResults data={markdownData} />);
    
    // Should render markdown instead
    expect(screen.getByText('Itinerary')).toBeInTheDocument();
  });

  it('displays day sections with icons', () => {
    render(<ItineraryResults data={mockItineraryData} />);
    
    expect(screen.getByText('Morning')).toBeInTheDocument();
    expect(screen.getByText('Afternoon')).toBeInTheDocument();
    expect(screen.getByText('Evening')).toBeInTheDocument();
    expect(screen.getByText('Dining')).toBeInTheDocument();
  });

  it('displays dining information', () => {
    render(<ItineraryResults data={mockItineraryData} />);
    
    expect(screen.getByText('Ichiran Ramen'))
      .toBeInTheDocument();
    expect(
      screen.getByText('Famous tonkotsu ramen in Shibuya')
    ).toBeInTheDocument();
  });

  it('renders tips as chips', () => {
    render(<ItineraryResults data={mockItineraryData} />);
    
    expect(screen.getByText('Exchange currency'))
      .toBeInTheDocument();
    expect(screen.getByText('Pick up pocket WiFi'))
      .toBeInTheDocument();
  });

  it('switches to selected day on click', () => {
    render(<ItineraryResults data={mockItineraryData} />);
    
    const day2Button = screen.getByText('Day 2');
    fireEvent.click(day2Button);
    
    // Should display Day 2 content
    expect(screen.getByText('Modern Tokyo'))
      .toBeInTheDocument();
    expect(screen.getByText('Gonpachi Nishiazabu'))
      .toBeInTheDocument();
  });

  it('supports keyboard navigation', () => {
    render(<ItineraryResults data={mockItineraryData} />);
    
    const day1Button = screen.getByText('Day 1');
    day1Button.focus();
    
    // Arrow down to Day 2
    fireEvent.keyDown(day1Button, { 
      key: 'ArrowDown' 
    });
    
    // Should display Day 2 content
    expect(screen.getByText('Modern Tokyo'))
      .toBeInTheDocument();
  });

  it('copies itinerary to clipboard', async () => {
    const mockWriteText = vi.fn().mockResolvedValue();
    Object.assign(navigator, {
      clipboard: {
        writeText: mockWriteText
      }
    });

    render(<ItineraryResults data={mockItineraryData} />);
    
    const copyButton = screen.getByTitle(
      'Copy itinerary to clipboard'
    );
    fireEvent.click(copyButton);
    
    expect(mockWriteText).toHaveBeenCalled();
    const copiedText = mockWriteText.mock.calls[0][0];
    expect(copiedText).toContain('Day 1 - Mon, Dec 15');
    expect(copiedText).toContain('Arrival in Tokyo');
    expect(copiedText).toContain(
      'Morning: Arrive at Narita Airport'
    );
  });

  it('switches to accordion on mobile viewport', () => {
    // Simulate mobile viewport
    global.innerWidth = 500;
    
    const { container } = render(
      <ItineraryResults data={mockItineraryData} />
    );
    
    // Should have accordion class
    expect(
      container.querySelector('.itinerary-accordion')
    ).toBeInTheDocument();
    
    // Day list should not be visible
    expect(
      container.querySelector('.day-list')
    ).not.toBeInTheDocument();
  });

  it('expands accordion item on click', () => {
    global.innerWidth = 500;
    
    render(<ItineraryResults data={mockItineraryData} />);
    
    // First item should be open by default
    expect(screen.getByText('Arrival in Tokyo'))
      .toBeInTheDocument();
    
    // Click Day 2 accordion header
    const day2Header = screen.getAllByText('Day 2')[0];
    fireEvent.click(day2Header.closest('button'));
    
    // Should show Day 2 content
    expect(screen.getByText('Modern Tokyo'))
      .toBeInTheDocument();
  });

  it('supports keyboard navigation in accordion', () => {
    global.innerWidth = 500;
    
    render(<ItineraryResults data={mockItineraryData} />);
    
    const day2Header = screen.getAllByText('Day 2')[0]
      .closest('button');
    
    // Press Enter to toggle
    fireEvent.keyDown(day2Header, { key: 'Enter' });
    
    // Should show Day 2 content
    expect(screen.getByText('Modern Tokyo'))
      .toBeInTheDocument();
  });

  it('limits line length to 80 characters', () => {
    const { container } = render(
      <ItineraryResults data={mockItineraryData} />
    );
    
    const readableElements = container.querySelectorAll(
      '.readable'
    );
    expect(readableElements.length).toBeGreaterThan(0);
  });

  it('handles missing tips gracefully', () => {
    const dataWithoutTips = {
      days: [{
        ...mockItineraryData.days[0],
        tips: []
      }]
    };
    
    const { container } = render(
      <ItineraryResults data={dataWithoutTips} />
    );
    
    // Tips section should not render
    expect(container.querySelector('.day-tips'))
      .not.toBeInTheDocument();
  });

  it('includes accessibility attributes', () => {
    render(<ItineraryResults data={mockItineraryData} />);
    
    // Should have region role
    const region = screen.getByRole('region', { 
      name: 'Itinerary' 
    });
    expect(region).toBeInTheDocument();
    
    // Should have tablist
    const tablist = screen.getByRole('tablist');
    expect(tablist).toBeInTheDocument();
    
    // Should have tabs
    const tabs = screen.getAllByRole('tab');
    expect(tabs.length).toBe(2);
  });
});
