import { describe, it, expect } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { WeatherResults } from './WeatherResults';

describe('WeatherResults', () => {
  const mockWeatherData = {
    days: [
      {
        date: 'Dec 15',
        high_c: 25,
        low_c: 15,
        rain_chance: 20,
        note: 'Partly cloudy'
      },
      {
        date: 'Dec 16',
        high_c: 28,
        low_c: 18,
        rain_chance: 10,
        note: 'Sunny'
      },
      {
        date: 'Dec 17',
        high_c: 22,
        low_c: 14,
        rain_chance: 60,
        note: 'Rainy'
      }
    ]
  };

  describe('JSON Data Parsing', () => {
    it('should render weather data from JSON object', () => {
      render(<WeatherResults data={mockWeatherData} />);
      
      expect(screen.getByText('Weather Forecast')).toBeTruthy();
      expect(screen.getByText('Dec 15')).toBeTruthy();
      expect(screen.getByText('Dec 16')).toBeTruthy();
      expect(screen.getByText('Dec 17')).toBeTruthy();
    });

    it('should render weather data from JSON string', () => {
      const jsonString = JSON.stringify(mockWeatherData);
      render(<WeatherResults data={jsonString} />);
      
      expect(screen.getByText('Weather Forecast')).toBeTruthy();
      expect(screen.getByText('Dec 15')).toBeTruthy();
    });

    it('should fallback to markdown when JSON parsing fails', () => {
      const markdownData = '# Weather\n\nPartly cloudy with highs of 25°C';
      render(<WeatherResults data={markdownData} />);
      
      // Should not show the structured view header
      expect(screen.queryByText('Weather Forecast')).toBeFalsy();
      // Should render markdown content
      expect(screen.getByText('Weather')).toBeTruthy();
    });
  });

  describe('Temperature Unit Toggle', () => {
    it('should display Celsius by default', () => {
      render(<WeatherResults data={mockWeatherData} />);
      
      const toggleButton = screen.getByRole('button', { name: /switch to fahrenheit/i });
      expect(toggleButton.textContent).toBe('°C');
      
      // Check that first day shows Celsius temps
      expect(screen.getByText('25°')).toBeTruthy();
      expect(screen.getByText('15°')).toBeTruthy();
    });

    it('should convert to Fahrenheit when toggle is clicked', () => {
      render(<WeatherResults data={mockWeatherData} />);
      
      const toggleButton = screen.getByRole('button', { name: /switch to fahrenheit/i });
      fireEvent.click(toggleButton);
      
      expect(toggleButton.textContent).toBe('°F');
      
      // 25°C = 77°F, 15°C = 59°F
      expect(screen.getByText('77°')).toBeTruthy();
      expect(screen.getByText('59°')).toBeTruthy();
    });

    it('should toggle back to Celsius when clicked again', () => {
      render(<WeatherResults data={mockWeatherData} />);
      
      const toggleButton = screen.getByRole('button', { name: /switch to fahrenheit/i });
      
      // Toggle to Fahrenheit
      fireEvent.click(toggleButton);
      expect(toggleButton.textContent).toBe('°F');
      
      // Toggle back to Celsius
      fireEvent.click(toggleButton);
      expect(toggleButton.textContent).toBe('°C');
      expect(screen.getByText('25°')).toBeTruthy();
    });
  });

  describe('Temperature Conversion', () => {
    it('should correctly convert Celsius to Fahrenheit', () => {
      render(<WeatherResults data={mockWeatherData} />);
      
      const toggleButton = screen.getByRole('button', { name: /switch to fahrenheit/i });
      fireEvent.click(toggleButton);
      
      // Test conversions: 25°C = 77°F, 28°C = 82°F, 22°C = 72°F
      expect(screen.getByText('77°')).toBeTruthy();
      expect(screen.getByText('82°')).toBeTruthy();
      expect(screen.getByText('72°')).toBeTruthy();
    });

    it('should round Fahrenheit values to nearest integer', () => {
      const dataWithDecimal = {
        days: [
          {
            date: 'Dec 15',
            high_c: 23.5, // Should round to 74°F (23.5 * 9/5 + 32 = 74.3)
            low_c: 10.2,  // Should round to 50°F (10.2 * 9/5 + 32 = 50.36)
            rain_chance: 20,
            note: 'Clear'
          }
        ]
      };
      
      render(<WeatherResults data={dataWithDecimal} />);
      
      const toggleButton = screen.getByRole('button', { name: /switch to fahrenheit/i });
      fireEvent.click(toggleButton);
      
      expect(screen.getByText('74°')).toBeTruthy();
      expect(screen.getByText('50°')).toBeTruthy();
    });
  });

  describe('WeatherTile Display', () => {
    it('should display all weather tile components', () => {
      render(<WeatherResults data={mockWeatherData} />);
      
      const tiles = screen.getAllByText(/^Dec \d+$/);
      expect(tiles).toHaveLength(3);
    });

    it('should display rain chance for each day', () => {
      render(<WeatherResults data={mockWeatherData} />);
      
      expect(screen.getByText('20%')).toBeTruthy();
      expect(screen.getByText('10%')).toBeTruthy();
      expect(screen.getByText('60%')).toBeTruthy();
    });

    it('should display weather notes', () => {
      render(<WeatherResults data={mockWeatherData} />);
      
      expect(screen.getByText('Partly cloudy')).toBeTruthy();
      expect(screen.getByText('Sunny')).toBeTruthy();
      expect(screen.getByText('Rainy')).toBeTruthy();
    });
  });

  describe('Edge Cases', () => {
    it('should handle empty days array', () => {
      const emptyData = { days: [] };
      render(<WeatherResults data={emptyData} />);
      
      expect(screen.getByText('Weather Forecast')).toBeTruthy();
      expect(screen.queryByText(/Dec \d+/)).toBeFalsy();
    });

    it('should handle missing days property', () => {
      const invalidData = {};
      render(<WeatherResults data={invalidData} />);
      
      // Should fallback to markdown rendering
      expect(screen.queryByText('Weather Forecast')).toBeFalsy();
    });

    it('should handle null data', () => {
      render(<WeatherResults data={null} />);
      
      // Should fallback to markdown rendering
      expect(screen.queryByText('Weather Forecast')).toBeFalsy();
    });

    it('should handle data with non-array days', () => {
      const invalidData = { days: 'not an array' };
      render(<WeatherResults data={invalidData} />);
      
      // Should fallback to markdown rendering
      expect(screen.queryByText('Weather Forecast')).toBeFalsy();
    });
  });

  describe('Accessibility', () => {
    it('should have accessible toggle button label', () => {
      render(<WeatherResults data={mockWeatherData} />);
      
      const toggleButton = screen.getByRole('button', { name: /switch to fahrenheit/i });
      expect(toggleButton).toBeTruthy();
    });

    it('should update aria-label when unit changes', () => {
      render(<WeatherResults data={mockWeatherData} />);
      
      const toggleButton = screen.getByRole('button', { name: /switch to fahrenheit/i });
      fireEvent.click(toggleButton);
      
      expect(screen.getByRole('button', { name: /switch to celsius/i })).toBeTruthy();
    });
  });
});
