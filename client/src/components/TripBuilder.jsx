import { useState } from "react";

import { localDate, tripPrompt } from "../utils/tripPrompt.js";
import passports from "../utils/passports.json";

function aliasKey(value) {
  return value.normalize("NFKD").toLowerCase().replace(/\p{M}|\./gu, "")
    .replace(/[-’',\s]+/g, " ").trim();
}

const countries = Object.values(passports).map(([country]) => country).sort();
const aliases = new Map(Object.entries(passports).flatMap(([code, names]) =>
  [code, ...names].map(name => [aliasKey(name), names[0]])
));

export function TripBuilder({ onApply, onClose }) {
  const [destination, setDestination] = useState("");
  const [origin, setOrigin]           = useState("");
  const [days, setDays]               = useState("7");
  const [flightDate, setFlightDate] = useState("");
  const [adults, setAdults] = useState("2");
  const [details, setDetails] = useState("");
  const [budget, setBudget] = useState("");
  const [nationality, setNationality] = useState("");
  const country = aliases.get(aliasKey(nationality));
  const invalid = Boolean(nationality.trim() && !country);
  const prompt = tripPrompt({ origin, destination, days, adults, flightDate, budget, details, nationality: country });

  function handleApply(event) {
    event.preventDefault();
    if (!invalid) onApply(prompt);
  }

  return (
    <form className="tb2-card" aria-label="Trip Builder" onSubmit={handleApply}>
      {/* ── LEFT — branding ── */}
      <div className="tb2-brand">
        <h2 className="tb2-brand-title">Trip Builder</h2>
        <p className="tb2-brand-sub">Your prompt preview</p>

        <div className="tb2-preview-wrap">
          <p className="tb2-preview-text">{prompt}</p>
          {/* map icon */}
          <svg className="tb2-map-icon" viewBox="0 0 24 24" fill="none"
            stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
            <polygon points="3 6 9 3 15 6 21 3 21 18 15 21 9 18 3 21" />
            <line x1="9" y1="3" x2="9" y2="18" />
            <line x1="15" y1="6" x2="15" y2="21" />
          </svg>
        </div>

        <button type="submit" className="btn btn-accent tb2-cta" disabled={invalid}>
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

        {/* row 2: Departure + Adults */}
        <div className="tb2-row tb2-row--2col">
          <div className="tb2-field">
            <label className="tb2-label" htmlFor="tb2-flight-date">Flight departure date</label>
            <input id="tb2-flight-date" className="tb2-input tb2-plain" type="date"
              min={localDate()} value={flightDate} onChange={e => setFlightDate(e.target.value)} />
          </div>
          <div className="tb2-field">
            <label className="tb2-label" htmlFor="tb2-adults">Adults</label>
            <input id="tb2-adults" className="tb2-input tb2-plain" type="number" required
              min="1" max="9" value={adults} onChange={e => setAdults(e.target.value)} />
          </div>
        </div>

        <div className="tb2-row tb2-row--2col">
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
                max="365" required
                placeholder="7"
                value={days}
                onChange={(e) => setDays(e.target.value)}
              />
              <span className="tb2-input-unit">days</span>
            </div>
          </div>

          <div className="tb2-field">
            <label className="tb2-label" htmlFor="tb2-budget">Total budget (USD)</label>
            <div className="tb2-input-wrap">
              {/* dollar sign prefix */}
              <span className="tb2-dollar-prefix">$</span>
              <input
                id="tb2-budget"
                className="tb2-input tb2-input--dollar"
                type="number"
                min="0.01" step="0.01"
                placeholder="e.g. 2000"
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
              />
            </div>
          </div>
        </div>
        <div className="tb2-field">
          <label className="tb2-label" htmlFor="tb2-nationality">Nationality</label>
          <input id="tb2-nationality" className="tb2-input tb2-plain" list="tb2-countries"
            placeholder="Passport country, e.g. India or Indian" maxLength={100}
            aria-invalid={invalid} aria-describedby="tb2-passport-help"
            value={nationality} onChange={e => setNationality(e.target.value)} />
          <datalist id="tb2-countries">
            {countries.map(name => <option key={name} value={name} />)}
          </datalist>
          <small id="tb2-passport-help">{invalid
            ? "Choose one passport country from the list or leave this field blank."
            : "Needed for visa checks. Check different passports separately."}</small>
        </div>
        <div className="tb2-field">
          <label className="tb2-label" htmlFor="tb2-details">Additional details</label>
          <textarea id="tb2-details" className="tb2-input tb2-plain" rows={3}
            placeholder="Keep the trip relaxed, start after 10 am and leave afternoons free."
            value={details} onChange={e => setDetails(e.target.value)} />
        </div>
      </div>
    </form>
  );
}
