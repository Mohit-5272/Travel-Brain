import { useMemo } from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { normalizeMarkdown } from '../utils/markdown.js';

/**
 * @typedef {Object} FlightLeg
 * @property {string} from - Departure city/airport
 * @property {string} to - Arrival city/airport
 * @property {string} date - Flight date
 * @property {string} airline - Airline name
 * @property {string} duration - Flight duration
 * @property {string} [layover] - Optional layover information
 * @property {number} price_per_person - Price per person for this leg
 */

/**
 * @typedef {Object} FlightData
 * @property {FlightLeg[]} legs - Array of flight legs
 * @property {number} total_price - Total price for all legs
 * @property {string} [currency] - Currency code (e.g., "USD")
 */

/**
 * FlightResults component - displays structured flight data or falls back to markdown
 * @param {Object} props
 * @param {FlightData | string} props.data - Flight data as JSON or markdown string
 * @returns {JSX.Element}
 */
export function FlightResults({ data }) {
  // Try parsing JSON, fallback to markdown if parsing fails
  const flightData = useMemo(() => {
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
  if (!flightData || !flightData.legs || !Array.isArray(flightData.legs)) {
    return (
      <div className="md">
        <Markdown remarkPlugins={[remarkGfm]}>
          {normalizeMarkdown(typeof data === 'string' ? data : '')}
        </Markdown>
      </div>
    );
  }

  return (
    <div className="flight-results">
      <h3>{flightData.source ? "Selected flight" : "Flight Options"}</h3>
      {flightData.provider && <>
        <p>Option {flightData.id} · {flightData.cabin} · {flightData.provider}</p>
        <p>Fare snapshot · {flightData.retrieved_at} · Airport times are local.
          {" "}Ask “Refresh flights” to check current fares before booking.</p>
      </>}
      {flightData.guidance && <Markdown remarkPlugins={[remarkGfm]}>{flightData.guidance}</Markdown>}
      {flightData.source && <p>
        {flightData.source === "estimate" ? "Model estimate · No live quote" :
          flightData.source === "user" ? "Your fare" : "Provider quote"}
        {" · "}{flightData.coverage === "return" ? "Round trip" : "One way"}
        {" · "}{flightData.travelers} travelers
      </p>}
      <div className="flight-legs">
        {flightData.legs.map((leg, i) => (
          <FlightCard key={i} leg={leg} />
        ))}
      </div>
      <div className="flight-total">
        <strong>Total:</strong>
        <span className="price">
          {!flightData.source && (flightData.currency || '$')}{flightData.total_price}
        </span>
      </div>
      {flightData.options?.length > 0 && <details>
        <summary>Compare original fares</summary>
        {flightData.options.map(fare => <div key={fare.id}><p>
          Option {fare.id}{fare.id === flightData.id && " (selected)"} · {fare.cabin} · {fare.currency} {fare.amount}
          {fare.high !== fare.amount && " to " + fare.high}
          {fare.basis === "party" ? " for the group" : " per person"}
          {" · "}{fare.coverage === "return" ? "Round trip" : "One way"}
        </p>
          {fare.provider && fare.id !== flightData.id && <>
            <small>Retrieved {fare.retrieved_at}</small>
            {fare.legs.map((leg, i) => <FlightCard key={i} leg={leg} />)}
          </>}
        </div>)}
        <p>To change the selection, ask “Use flight option 2” with the option number you prefer.</p>
      </details>}
    </div>
  );
}

/**
 * FlightCard sub-component - displays individual flight leg
 * @param {Object} props
 * @param {FlightLeg} props.leg - Flight leg data
 * @returns {JSX.Element}
 */
function FlightCard({ leg }) {
  return (
    <div className="flight-card">
      <div className="flight-route">
        <span className="city">{leg.from}</span>
        <svg className="arrow" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M5 12h14M12 5l7 7-7 7" />
        </svg>
        <span className="city">{leg.to}</span>
      </div>

      <div className="flight-details">
        <div className="detail">
          <small>Date</small>
          <span>{leg.date || "Unspecified"}</span>
        </div>
        <div className="detail">
          <small>Airline</small>
          <span>{leg.airline || "Unspecified"}</span>
        </div>
        <div className="detail">
          <small>Duration</small>
          <span>{leg.duration || "Unspecified"}</span>
        </div>
        {leg.layover && (
          <div className="detail">
            <small>Layover</small>
            <span>{leg.layover}</span>
          </div>
        )}
      </div>

      {leg.segments?.length > 0 && <div className="flight-segments">
        <strong>{leg.segments.length === 1 ? "Nonstop" : `${leg.segments.length - 1} stop(s)`}</strong>
        {leg.segments.map((segment, i) => <p key={i}>
          {segment.airline} {segment.number}
          {segment.operator && ` · Operated by ${segment.operator}`}
          {segment.minutes && ` · ${segment.minutes} min`}
          <br />
          {segment.from} {segment.departure} → {segment.to} {segment.arrival}
        </p>)}
      </div>}
      {leg.price_per_person != null && <div className="flight-price">
        ${leg.price_per_person} <small>per person</small>
      </div>}
    </div>
  );
}
