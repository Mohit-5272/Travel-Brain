import { useState } from "react";

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];



export function TripBuilder({ onApply, onClose }) {
  const [destination, setDestination] = useState("");
  const [origin, setOrigin]           = useState("");
  const [days, setDays]               = useState("7");
  const [month, setMonth]             = useState("April");
  const [budget, setBudget]           = useState("");

  function buildSentence() {
    const parts = [];
    parts.push(`Plan a ${days} day trip`);
    if (destination.trim()) parts.push(`to ${destination.trim()}`);
    if (origin.trim())      parts.push(`from ${origin.trim()}`);
    parts.push(`in ${month}`);
    if (budget.trim()) parts.push(`with a budget of $${budget.trim()}`);
    return parts.join(" ");
  }

  function handleApply() {
    onApply(buildSentence());
  }

  /* ── highlight keywords in preview ── */
  function PreviewLine() {
    const sentence = buildSentence();
    /* bold: number of days, month name, budget value */
    const highlights = [days, month, ...(budget.trim() ? [`$${budget.trim()}`] : [])];
    const regex = new RegExp(`(${highlights.map(h => h.replace(/[-]/g, "\\$&")).join("|")})`, "gi");
    const parts  = sentence.split(regex);
    return (
      <span>
        {parts.map((p, i) =>
          highlights.some(h => h.toLowerCase() === p.toLowerCase())
            ? <strong key={i} className="tb2-highlight">{p}</strong>
            : p
        )}
      </span>
    );
  }

  return (
    <div className="tb2-card">
      {/* ── LEFT — branding ── */}
      <div className="tb2-brand">
        <h2 className="tb2-brand-title">Trip Builder</h2>
        <p className="tb2-brand-sub">Build your dream itinerary</p>

        <div className="tb2-preview-wrap">
          <p className="tb2-preview-text"><PreviewLine /></p>
          {/* map icon */}
          <svg className="tb2-map-icon" viewBox="0 0 24 24" fill="none"
            stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
            <polygon points="3 6 9 3 15 6 21 3 21 18 15 21 9 18 3 21" />
            <line x1="9" y1="3" x2="9" y2="18" />
            <line x1="15" y1="6" x2="15" y2="21" />
          </svg>
        </div>

        <button type="button" className="btn btn-accent tb2-cta" onClick={handleApply}>
          Use this prompt
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
            strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" width="14" height="14">
            <path d="M5 12h14M13 6l6 6-6 6" />
          </svg>
        </button>

        {/* sparkle accent */}
        <svg className="tb2-sparkle" viewBox="0 0 24 24" fill="currentColor" width="28" height="28">
          <path d="M12 2l2.09 6.26L20 10l-5.91 1.74L12 18l-2.09-6.26L4 10l5.91-1.74L12 2z" />
        </svg>
      </div>

      {/* ── RIGHT — form ── */}
      <div className="tb2-form">
        {/* close button */}
        <button type="button" className="tb2-close icon-btn" aria-label="Close trip builder" onClick={onClose}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
            strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M18 6 6 18M6 6l12 12" />
          </svg>
        </button>

        {/* row 1: Destination + From */}
        <div className="tb2-row tb2-row--2col">
          <div className="tb2-field">
            <label className="tb2-label" htmlFor="tb2-destination">Destination</label>
            <div className="tb2-input-wrap">
              <svg className="tb2-field-icon" viewBox="0 0 24 24" fill="none"
                stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="10" r="3" />
                <path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7z" />
              </svg>
              <input
                id="tb2-destination"
                className="tb2-input"
                type="text"
                placeholder="Tokyo, Paris, Bali..."
                value={destination}
                onChange={(e) => setDestination(e.target.value)}
              />
            </div>
          </div>

          <div className="tb2-field">
            <label className="tb2-label" htmlFor="tb2-origin">From</label>
            <div className="tb2-input-wrap">
              <svg className="tb2-field-icon" viewBox="0 0 24 24" fill="none"
                stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="10" r="3" />
                <path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7z" />
              </svg>
              <input
                id="tb2-origin"
                className="tb2-input"
                type="text"
                placeholder="Dhaka, New York..."
                value={origin}
                onChange={(e) => setOrigin(e.target.value)}
              />
            </div>
          </div>
        </div>

        {/* row 2: Duration + Month + Budget */}
        <div className="tb2-row tb2-row--3col">
          <div className="tb2-field">
            <label className="tb2-label" htmlFor="tb2-days">Duration</label>
            <div className="tb2-input-wrap">
              {/* calendar icon */}
              <svg className="tb2-field-icon" viewBox="0 0 24 24" fill="none"
                stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
                <line x1="16" y1="2" x2="16" y2="6" />
                <line x1="8" y1="2" x2="8" y2="6" />
                <line x1="3" y1="10" x2="21" y2="10" />
              </svg>
              <input
                id="tb2-days"
                className="tb2-input tb2-input--suffix"
                type="number"
                min="1"
                max="365"
                placeholder="7"
                value={days}
                onChange={(e) => setDays(e.target.value)}
              />
              <span className="tb2-input-unit">days</span>
            </div>
          </div>

          <div className="tb2-field">
            <label className="tb2-label" htmlFor="tb2-month">Month</label>
            <div className="tb2-select-wrap">
              <svg className="tb2-field-icon" viewBox="0 0 24 24" fill="none"
                stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
                <line x1="16" y1="2" x2="16" y2="6" />
                <line x1="8" y1="2" x2="8" y2="6" />
                <line x1="3" y1="10" x2="21" y2="10" />
                <line x1="3" y1="16" x2="21" y2="16" />
                <line x1="9" y1="10" x2="9" y2="22" />
                <line x1="15" y1="10" x2="15" y2="22" />
              </svg>
              <select id="tb2-month" className="tb2-select" value={month}
                onChange={(e) => setMonth(e.target.value)}>
                {MONTHS.map((m) => (
                  <option key={m} value={m}>{m}</option>
                ))}
              </select>
            </div>
          </div>

          <div className="tb2-field">
            <label className="tb2-label" htmlFor="tb2-budget">Budget (USD)</label>
            <div className="tb2-input-wrap">
              {/* dollar sign prefix */}
              <span className="tb2-dollar-prefix">$</span>
              <input
                id="tb2-budget"
                className="tb2-input tb2-input--dollar"
                type="number"
                min="0"
                placeholder="e.g. 2000"
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
              />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
