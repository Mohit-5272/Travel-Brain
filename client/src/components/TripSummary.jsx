import { useMemo } from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { normalizeMarkdown } from '../utils/markdown.js';

/**
 * @typedef {Object} TripSummaryData
 * @property {string} departure - Departure city/location
 * @property {string} arrival - Arrival city/location
 * @property {string} return - Return date or location
 * @property {string} focus - Trip focus or theme
 * @property {number|string} budget - Total budget amount
 * @property {string} [key_note] - Important note or highlight about the trip
 */

/**
 * TripSummary component - displays structured trip summary data or falls back to markdown
 * @param {Object} props
 * @param {TripSummaryData | string} props.data - Trip summary data as JSON or markdown string
 * @returns {JSX.Element}
 */
export function TripSummary({ data }) {
  // Try parsing JSON, fallback to markdown if parsing fails
  const summaryData = useMemo(() => {
    if (typeof data === 'string') {
      try {
        return JSON.parse(data);
      } catch {
        return null;
      }
    }
    return data;
  }, [data]);

  // Fallback to markdown renderer if parsing fails
  if (!summaryData || typeof summaryData !== 'object') {
    return (
      <div className="md">
        <Markdown remarkPlugins={[remarkGfm]}>
          {normalizeMarkdown(typeof data === 'string' ? data : '')}
        </Markdown>
      </div>
    );
  }

  return (
    <div className="trip-summary">
      <h3>Trip Summary</h3>
      
      <div className="summary-grid">
        {summaryData.departure && (
          <div className="summary-item">
            <small>Departure</small>
            <span>{summaryData.departure}</span>
          </div>
        )}
        
        {summaryData.arrival && (
          <div className="summary-item">
            <small>Arrival</small>
            <span>{summaryData.arrival}</span>
          </div>
        )}
        
        {summaryData.return && (
          <div className="summary-item">
            <small>Return</small>
            <span>{summaryData.return}</span>
          </div>
        )}
        
        {summaryData.focus && (
          <div className="summary-item">
            <small>Focus</small>
            <span>{summaryData.focus}</span>
          </div>
        )}
        
        {summaryData.budget !== undefined && summaryData.budget !== null && (
          <div className="summary-item">
            <small>Total Budget</small>
            <span className="budget-value">{summaryData.budget}</span>
          </div>
        )}
      </div>
      
      {summaryData.key_note && (
        <div className="callout">
          <svg 
            className="callout-icon" 
            viewBox="0 0 24 24" 
            fill="none" 
            stroke="currentColor" 
            strokeWidth="2" 
            strokeLinecap="round" 
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <circle cx="12" cy="12" r="10" />
            <path d="M12 16v-4M12 8h.01" />
          </svg>
          <div className="callout-content">
            {summaryData.key_note}
          </div>
        </div>
      )}
    </div>
  );
}
