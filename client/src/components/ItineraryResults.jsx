import { useState, useEffect, useMemo } from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { normalizeMarkdown } from '../utils/markdown.js';

/**
 * @typedef {Object} DiningInfo
 * @property {string} name - Restaurant name
 * @property {string} note - Dining note or description
 */

/**
 * @typedef {Object} ItineraryDay
 * @property {number} day - Day number
 * @property {string} date - Date string
 * @property {string} title - Day title
 * @property {string} morning - Morning activities
 * @property {string} afternoon - Afternoon activities
 * @property {string} evening - Evening activities
 * @property {DiningInfo} dining - Dining information
 * @property {string[]} tips - Array of tips/notes
 */

/**
 * @typedef {Object} ItineraryData
 * @property {ItineraryDay[]} days - Array of itinerary days
 */

/**
 * Fallback markdown renderer
 */
function MarkdownRenderer({ content }) {
  return (
    <div className="md">
      <Markdown remarkPlugins={[remarkGfm]}>
        {content}
      </Markdown>
    </div>
  );
}

/**
 * Day section component for morning/afternoon/evening
 */
function DaySection({ icon, title, content }) {
  return (
    <div className="day-section">
      <h4>
        <span 
          className="section-icon" 
          aria-hidden="true"
        >
          {icon}
        </span>
        {title}
      </h4>
      <p className="readable">{content}</p>
    </div>
  );
}

/**
 * Day detail panel for desktop view
 */
function DayDetailPanel({ day }) {
  const copyItinerary = () => {
    const text = `
Day ${day.day} - ${day.date}
${day.title}

Morning: ${day.morning}
Afternoon: ${day.afternoon}
Evening: ${day.evening}

Dining: ${day.dining.name}
${day.dining.note}

Tips:
${day.tips.map(t => `• ${t}`).join('\n')}
    `.trim();
    
    navigator.clipboard?.writeText(text).catch(() => {});
  };
  
  return (
    <div className="day-detail-panel">
      <div className="day-detail-header">
        <div>
          <h3>{day.title}</h3>
          <p className="day-meta">
            Day {day.day} · {day.date}
          </p>
        </div>
        <button 
          className="btn btn-xs" 
          onClick={copyItinerary}
          title="Copy itinerary to clipboard"
        >
          Copy
        </button>
      </div>
      
      <div className="day-sections">
        <DaySection
          icon="☀️"
          title="Morning"
          content={day.morning}
        />
        <DaySection
          icon="🌤️"
          title="Afternoon"
          content={day.afternoon}
        />
        <DaySection
          icon="🌙"
          title="Evening"
          content={day.evening}
        />
      </div>
      
      <div className="day-dining">
        <h4>
          <span className="dining-icon">🍽️</span>
          Dining
        </h4>
        <div className="dining-content">
          <strong>{day.dining.name}</strong>
          <p>{day.dining.note}</p>
        </div>
      </div>
      
      {day.tips && day.tips.length > 0 && (
        <div className="day-tips">
          {day.tips.map((tip, i) => (
            <span key={i} className="tip-chip">
              {tip}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

/**
 * Accordion item for mobile view
 */
function ItineraryAccordionItem({ day, isOpen, onToggle }) {
  const handleKeyDown = (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      onToggle();
    }
  };

  return (
    <div className="itinerary-accordion-item">
      <button
        className={`accordion-header ${isOpen ? 'open' : ''}`}
        onClick={onToggle}
        onKeyDown={handleKeyDown}
        aria-expanded={isOpen}
        aria-controls={`day-${day.day}-content`}
      >
        <div className="accordion-header-content">
          <span className="day-number">
            Day {day.day}
          </span>
          <span className="day-date">{day.date}</span>
        </div>
        <svg
          className="accordion-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <polyline points="6 9 12 15 18 9" />
        </svg>
      </button>
      
      {isOpen && (
        <div
          id={`day-${day.day}-content`}
          className="accordion-content"
        >
          <DayDetailPanel day={day} />
        </div>
      )}
    </div>
  );
}

/**
 * Main itinerary results component
 * @param {Object} props
 * @param {ItineraryData|string} props.data - JSON or markdown
 */
export function ItineraryResults({ data }) {
  const [selectedDay, setSelectedDay] = useState(0);
  const [isMobile, setIsMobile] = useState(false);
  
  // Parse JSON with fallback to markdown
  const itineraryData = useMemo(() => {
    if (typeof data === 'string') {
      try {
        return JSON.parse(data);
      } catch {
        return null;
      }
    }
    return data;
  }, [data]);
  
  // Detect viewport width (768px breakpoint)
  useEffect(() => {
    const checkMobile = () => {
      setIsMobile(window.innerWidth < 768);
    };
    checkMobile();
    window.addEventListener('resize', checkMobile);
    return () => {
      window.removeEventListener('resize', checkMobile);
    };
  }, []);
  
  // Fallback to markdown if parsing fails
  if (!itineraryData || !itineraryData.days) {
    return (
      <MarkdownRenderer 
        content={normalizeMarkdown(
          typeof data === 'string' ? data : ''
        )} 
      />
    );
  }
  
  // Keyboard navigation for desktop day list
  const handleDayKeyDown = (e, index) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      const nextIndex = Math.min(
        index + 1, 
        itineraryData.days.length - 1
      );
      setSelectedDay(nextIndex);
      e.currentTarget.parentElement
        .children[nextIndex]?.focus();
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      const prevIndex = Math.max(index - 1, 0);
      setSelectedDay(prevIndex);
      e.currentTarget.parentElement
        .children[prevIndex]?.focus();
    }
  };
  
  // Mobile accordion view
  if (isMobile) {
    return (
      <div 
        className="itinerary-accordion"
        role="region"
        aria-label="Itinerary by day"
      >
        {itineraryData.days.map((day, i) => (
          <ItineraryAccordionItem
            key={i}
            day={day}
            isOpen={selectedDay === i}
            onToggle={() => setSelectedDay(i)}
          />
        ))}
      </div>
    );
  }
  
  // Desktop split view
  return (
    <div 
      className="itinerary-results"
      role="region"
      aria-label="Itinerary"
    >
      <div 
        className="day-list"
        role="tablist"
        aria-label="Select day"
      >
        {itineraryData.days.map((day, i) => (
          <button
            key={i}
            role="tab"
            aria-selected={selectedDay === i}
            aria-controls={`day-detail-${i}`}
            className={`day-list-item 
              ${selectedDay === i ? 'active' : ''}`}
            onClick={() => setSelectedDay(i)}
            onKeyDown={(e) => handleDayKeyDown(e, i)}
            tabIndex={selectedDay === i ? 0 : -1}
          >
            <span className="day-number">
              Day {day.day}
            </span>
            <span className="day-date">
              {day.date}
            </span>
          </button>
        ))}
      </div>
      
      <div 
        className="day-detail"
        role="tabpanel"
        id={`day-detail-${selectedDay}`}
        aria-labelledby={`day-tab-${selectedDay}`}
      >
        <DayDetailPanel 
          day={itineraryData.days[selectedDay]} 
        />
      </div>
    </div>
  );
}
