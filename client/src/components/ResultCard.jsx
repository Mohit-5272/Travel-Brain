import { useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from 'remark-gfm';
import rehypeRaw from 'rehype-raw';
import { FlightResults } from './FlightResults';
import { ItineraryResults } from './ItineraryResults';
import { TripSummary } from './TripSummary';
import { TripTips } from './TripTips';
import { generateICS, downloadICS, extractDestinationFromAnswer } from '../utils/calendar.js';
import { HotelResults } from './HotelResults.jsx';
import { VisaResults } from './VisaResults.jsx';

function toText(value) {
  if (value === null || value === undefined) return "";
  
  if (typeof value === "string") {
    try {
      const parsed = JSON.parse(value);
      return toText(parsed);
    } catch {
      return value.trim();
    }
  }
  
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  
  if (Array.isArray(value)) {
    if (value.length === 0) return "";
    
    return value.map(item => {
      if (typeof item === 'object' && item !== null) {
        if (item.name && (item.why || item.summary)) {
          let text = `### ${item.name}\n\n${item.why || item.summary}`;
          if (item.price_per_night_usd) text += `\n\n**Price**: $${item.price_per_night_usd}/night`;
          if (item.url) text += `\n\n[View details →](${item.url})`;
          return text;
        }
      }
      return toText(item);
    }).filter(Boolean).join("\n\n---\n\n");
  }
  
  if (typeof value === "object") {
    if (value.current || Array.isArray(value.daily)) {
      let md = '';
      
      if (value.current && value.current.city) {
        const c = value.current;
        md += `### Current Weather in ${c.city}\n\n`;
        md += `- **Temperature**: ${c.temperature_c}°C`;
        if (c.feels_like_c) md += ` (feels like ${c.feels_like_c}°C)`;
        md += '\n';
        if (c.condition) md += `- **Condition**: ${c.condition}\n`;
        if (c.humidity) md += `- **Humidity**: ${c.humidity}%\n`;
        if (c.wind_speed) md += `- **Wind Speed**: ${c.wind_speed} m/s\n`;
      }
      
      if (value.daily && Array.isArray(value.daily) && value.daily.length > 0) {
        md += `\n### Forecast\n\n`;
        md += '| Date | High | Low | Conditions |\n';
        md += '|------|------|-----|------------|\n';
        value.daily.forEach(d => {
          md += `| ${d.date} | ${d.high_c}°C | ${d.low_c}°C | ${d.note} |\n`;
        });
      }
      
      return md || "Weather information is currently unavailable.";
    }
    
    const keys = Object.keys(value);
    if (keys.length > 0 && keys.length < 20) {
      const formatted = keys.map(key => {
        const val = value[key];
        if (typeof val !== 'object') return `**${key}**: ${val}`;
        return null;
      }).filter(Boolean).join('  \n');
      if (formatted) return formatted;
    }
    
    try {
      return "```json\n" + JSON.stringify(value, null, 2) + "\n```";
    } catch {}
  }
  
  return String(value);
}

function tryParseJSON(value) {
  if (!value || typeof value !== 'string') return typeof value === 'object' ? value : null;
  try { return JSON.parse(value); } catch { return null; }
}

function EmptyBlock({ text }) {
  return (
    <div className="md-empty">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z" />
      </svg>
      <span>{text || "No data returned for this section."}</span>
    </div>
  );
}

function MdBlock({ source, emptyText }) {
  const text = toText(source).trim();
  if (!text) return <EmptyBlock text={emptyText} />;
  return <div className="md"><Markdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeRaw]}>{text}</Markdown></div>;
}

function plainTextOf(result) {
  return ["# " + (result.__query || "Trip plan"), "", toText(result.answer)].join("\n");
}

function copyPlan(result) {
  navigator.clipboard?.writeText(plainTextOf(result)).catch(() => {});
}

function downloadPlan(result) {
  const blob = new Blob([plainTextOf(result)], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "travelbrain-plan.md";
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function ResultSection({ title, jsonData, markdownData, Component, emptyText }) {
  const parsedData = tryParseJSON(jsonData);
  if (parsedData) {
    return <section className="result-section"><h2>{title}</h2><Component data={parsedData} /></section>;
  }
  const text = toText(markdownData).trim();
  if (!text) return <EmptyBlock text={emptyText} />;
  return <section className="result-section"><h2>{title}</h2><MdBlock source={markdownData} emptyText={emptyText} /></section>;
}

// Keep one complete snapshot for export and restoration. Show only the
// requested sections in chat unless the reader opens the entire snapshot.
function planOverview(result) {
  let text = toText(result.answer);
  if (result.itinerary) text = text.replace(result.itinerary.trim(), "");
  if (result.flight_results) text = text.replace("## Flights\n\n" + result.flight_results.trim(), "");
  return text.trim();
}

function daySection(markdown, day) {
  const sections = markdown.split(/(?=^## Day \d+\b)/m);
  return sections.find(section => section.startsWith("## Day " + day + "\n"));
}

export function ResultCard({ result, query }) {
  const [expanded, setExpanded] = useState(false);
  const turn = result.turn;
  const followUp = Boolean(turn?.route && turn.route !== "new_plan");
  const full = !followUp || expanded;
  const show = name => full || turn.research.includes(name);
  const overview = full || turn.route === "summary" ? planOverview(result) : "";
  const schedule = full || turn.itinerary === "rebuild" ? result.itinerary
    : turn.itinerary === "edit" && !result.itinerary_warning
      ? daySection(result.itinerary || "", turn.day) : "";
  const budget = !full && (show("hotel") || show("flight"))
    ? result.budget_markdown || planOverview(result).match(/## Estimated Budget[\s\S]*?(?=\n---|$)/)?.[0] : "";

  const data = { ...result, __query: query };
  const hasSummaryJSON = tryParseJSON(result.summary_json);
  const hasTipsJSON = tryParseJSON(result.tips_json);

  // ── Calendar export ────────────────────────────────────────────────────────
  function handleCalendarExport() {
    const itineraryText = result.itinerary || "";
    if (!itineraryText.trim()) {
      alert("No itinerary available to export. Generate a plan first.");
      return;
    }
    // Use result.start_date if the backend sends it; otherwise fall back to today
    const startDate =
      result.start_date || new Date().toISOString().slice(0, 10);
    // Try to extract destination from the answer text; fall back to query words
    const destination =
      result.destination ||
      extractDestinationFromAnswer(result.answer || "") ||
      (query ? query.replace(/plan.*?to\s+/i, "").split(/\s+from\s+/i)[0].trim() : "Your Trip");

    const ics = generateICS(itineraryText, startDate, destination);
    downloadICS(ics, `travelbrain-${destination.replace(/\s+/g, "-").toLowerCase()}.ics`);
  }

  return (
    <article className="card">
      <div className="card-head">
        <div className="card-avatar">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
            <path d="M17.8 19.2 16 11l3.5-3.5a2.1 2.1 0 0 0-3-3L13 8 4.8 6.2a.8.8 0 0 0-.8 1.3L8 11l-2 2-2.2-.5a.6.6 0 0 0-.6 1L5 16l2.5 1.8a.6.6 0 0 0 1-.6L8 15l2-2 3.5 4a .8.8 0 0 0 1.3-.8Z" />
          </svg>
        </div>
        <div className="card-title">
          <strong>TravelBrain AI</strong>
          <small>{full ? "Trip plan" : "Follow-up"}{result.destination && " · " + result.destination}</small>
        </div>
        <div className="card-tools">
          <button className="icon-btn sm" type="button" title="Copy plan" onClick={() => copyPlan(data)}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M8 4h10a2 2 0 0 1 2 2v10M16 8H6a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V10a2 2 0 0 0-2-2Z" />
            </svg>
          </button>
          <button className="icon-btn sm" type="button" title="Download as Markdown" onClick={() => downloadPlan(data)}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 3v12m0 0 4-4m-4 4-4-4M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2" />
            </svg>
          </button>
          <button className="icon-btn sm" type="button" title="Print" onClick={() => window.print()}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M6 9V3h12v6M6 18H4a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2h-2M6 14h12v7H6z" />
            </svg>
          </button>
          {/* Calendar export — only shown when itinerary data exists */}
          {result.itinerary && (
            <button
              className="icon-btn sm"
              type="button"
              title="Export to Calendar (.ics)"
              onClick={handleCalendarExport}
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
                <line x1="16" y1="2" x2="16" y2="6" />
                <line x1="8"  y1="2" x2="8"  y2="6" />
                <line x1="3"  y1="10" x2="21" y2="10" />
              </svg>
            </button>
          )}
        </div>
      </div>
      <div className="card-body">
        {overview && <MdBlock source={overview} />}
        {full && hasSummaryJSON && <section className="result-section"><h2>Trip Summary</h2><TripSummary data={hasSummaryJSON} /></section>}
        {!full && result.itinerary_warning && <p className="turn-warning" role="status">{result.itinerary_warning}</p>}
        {show("weather") && (result.weather_results || !full) && (
          <section className="result-section"><h2>☁️ Weather Forecast</h2>
            <MdBlock source={result.weather_results} emptyText="Weather information is currently unavailable." />
          </section>
        )}
        {show("flight") && (result.flight_results || result.flight_results_json || !full) && <ResultSection title="✈️ Flights" jsonData={result.flight_results_json} markdownData={result.flight_results} Component={FlightResults} emptyText="No flight data available." />}
        {show("hotel") && (result.hotel_results || !full) && <ResultSection title="🏨 Hotels" jsonData={result.hotel_results} markdownData={result.hotel_results} Component={HotelResults} emptyText="No hotel data available." />}
        {show("visa") && (result.visa_results || !full) && <section className="result-section"><h2>🛂 Visa & Entry Requirements</h2><VisaResults data={result.visa_results} /></section>}
        {(schedule || (full && result.itinerary_json)) && <ResultSection title={full || turn.itinerary === "rebuild" ? "📅 Your Itinerary" : "📅 Updated day"} jsonData={full ? result.itinerary_json : null} markdownData={schedule} Component={ItineraryResults} emptyText="No itinerary data available." />}
        {budget && <MdBlock source={budget} />}
        {full && hasTipsJSON && <section className="result-section"><h2>💡 Travel Tips</h2><TripTips data={result.tips_json} /></section>}
        {followUp && (
          <button type="button" className="btn btn-soft btn-sm turn-toggle" aria-expanded={expanded}
                  onClick={() => setExpanded(value => !value)}>
            {expanded ? "Show only this update" : "View full trip plan"}
          </button>
        )}
      </div>
    </article>
  );
}

export function ErrorCard({ message, kind, onOpenSettings }) {
  const copy = {
    server: { title: "The planner could not finish", detail: "The request reached the server but the agent run failed. Check the server console for the full traceback." },
    network: { title: "Could not reach the server", detail: "The request never completed. Check that the server is still running." },
    render: { title: "The plan came back, but could not be displayed", detail: "The agents returned data in an unexpected shape. This is a frontend issue, not an agent failure." },
    setup: { title: "Missing credentials", detail: "Configure the required API keys in the server's .env file." }
  }[kind || "server"];

  return (
    <article className="card error-card">
      <div className="error-body">
        <svg className="error-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
          <path d="M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z" />
        </svg>
        <div>
          <strong>{copy.title}</strong>
          <p>{copy.detail}</p>
          <code>{message}</code>
          {kind === "setup" && onOpenSettings && (
            <button className="btn btn-soft btn-sm" type="button" onClick={onOpenSettings} style={{ marginTop: 8 }}>
              Open settings
            </button>
          )}
        </div>
      </div>
    </article>
  );
}
