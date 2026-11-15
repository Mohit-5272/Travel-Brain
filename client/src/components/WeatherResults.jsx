import { useState, useMemo } from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

/**
 * Normalizes markdown content by fixing common table formatting issues
 * @param {string} markdown - Raw markdown content
 * @returns {string} - Normalized markdown
 */
function normalizeMarkdown(markdown) {
  if (typeof markdown !== 'string') return '';
  
  // Fix collapsed table rows (restore newlines)
  let normalized = markdown.replace(/\|\s*\|/g, '|\n|');
  
  // Ensure table header separator is on its own line
  normalized = normalized.replace(/\|([^\n]+)\|\s*\|[-:\s|]+\|/g, '|$1|\n|---|---|');
  
  // Remove extra whitespace
  normalized = normalized.replace(/\n{3,}/g, '\n\n');
  
  return normalized.trim();
}

/**
 * Converts Celsius to Fahrenheit
 * @param {number} celsius - Temperature in Celsius
 * @returns {number} - Temperature in Fahrenheit (rounded)
 */
function celsiusToFahrenheit(celsius) {
  return Math.round(celsius * 9 / 5 + 32);
}

/**
 * WeatherTile sub-component for displaying a single day's weather
 */
function WeatherTile({ day, unit, convert }) {
  return (
    <div className="weather-tile">
      <div className="weather-date">{day.date}</div>
      <div className="weather-temps">
        <span className="temp-high">{convert(day.high_c)}°</span>
        <span className="temp-sep">/</span>
        <span className="temp-low">{convert(day.low_c)}°</span>
      </div>
      <div className="weather-rain">
        <svg viewBox="0 0 24 24" className="rain-icon" fill="currentColor">
          <path d="M12 2.69l5.66 5.66a8 8 0 1 1-11.31 0z" />
        </svg>
        {day.rain_chance}%
      </div>
      <div className="weather-note">{day.note}</div>
    </div>
  );
}

/**
 * WeatherResults component
 * 
 * Displays weather forecast data either as structured JSON data with day tiles
 * or falls back to markdown rendering if JSON parsing fails.
 * 
 * @param {Object} props
 * @param {WeatherData|string} props.data - Weather data as JSON object or markdown string
 * 
 * @typedef {Object} WeatherData
 * @property {WeatherDay[]} days - Array of daily weather forecasts
 * 
 * @typedef {Object} WeatherDay
 * @property {string} date - Date string (e.g., "Dec 15")
 * @property {number} high_c - High temperature in Celsius
 * @property {number} low_c - Low temperature in Celsius
 * @property {number} rain_chance - Chance of rain as percentage (0-100)
 * @property {string} note - Short weather note/description
 */
export function WeatherResults({ data }) {
  const [unit, setUnit] = useState('C'); // 'C' or 'F'
  
  // Parse JSON data or return null for fallback
  const weatherData = useMemo(() => {
    if (typeof data === 'string') {
      try {
        return JSON.parse(data);
      } catch {
        return null;
      }
    }
    return data;
  }, [data]);
  
  // Fallback to markdown rendering if JSON parsing fails
  if (!weatherData || !weatherData.days || !Array.isArray(weatherData.days)) {
    return (
      <div className="md">
        <Markdown remarkPlugins={[remarkGfm]}>
          {normalizeMarkdown(typeof data === 'string' ? data : JSON.stringify(data))}
        </Markdown>
      </div>
    );
  }
  
  // Temperature conversion function
  const convert = (temp) => {
    return unit === 'F' ? celsiusToFahrenheit(temp) : temp;
  };
  
  // Toggle button handler
  const toggleUnit = () => {
    setUnit(currentUnit => currentUnit === 'C' ? 'F' : 'C');
  };
  
  return (
    <div className="weather-results">
      <div className="weather-header">
        <h3>Weather Forecast</h3>
        <button
          className="btn btn-xs btn-soft"
          type="button"
          onClick={toggleUnit}
          aria-label={`Switch to ${unit === 'C' ? 'Fahrenheit' : 'Celsius'}`}
        >
          °{unit}
        </button>
      </div>
      
      <div className="weather-strip">
        {weatherData.days.map((day, i) => (
          <WeatherTile
            key={i}
            day={day}
            unit={unit}
            convert={convert}
          />
        ))}
      </div>
    </div>
  );
}
