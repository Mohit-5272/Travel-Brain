/**
 * HotelResults.jsx
 *
 * Renders hotel data returned by hotel_agent.py as a grid of clean cards.
 * Accepts:
 *   - data {Array}  — already-parsed JSON array of hotel objects from hotel_agent
 *
 * Each hotel object shape (from JsonOutputParser schema):
 *   {
 *     name:               string
 *     city:               string
 *     price_per_night_usd: number | null
 *     rating:             number | null
 *     summary:            string
 *     url:                string
 *   }
 *
 * Fallback: if data is not a valid array, renders nothing (ResultCard already
 * handles the MdBlock fallback via ResultSection).
 */

import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** Render N filled + empty stars for a 0-5 rating */
function StarRating({ rating }) {
  if (!rating) return null;
  const filled = Math.round(Math.max(0, Math.min(5, rating)));
  const empty  = 5 - filled;
  return (
    <span className="hotel-stars" aria-label={`${rating} out of 5 stars`}>
      {"★".repeat(filled)}
      <span className="hotel-stars-empty">{"★".repeat(empty)}</span>
    </span>
  );
}

/** Single hotel card */
function HotelCard({ hotel, number }) {
  const {
    name,
    city,
    price_per_night_usd,
    rating,
    summary,
    url,
  } = hotel;

  return (
    <div className="hotel-card">
      <small className="hotel-card-city">
        Option {number} · {hotel.provider === "Google Hotels"
          ? "Google Hotels · " + hotel.check_in + " to " + hotel.check_out
          : "Estimated rates"}
      </small>
      {/* Header row: name + price badge */}
      <div className="hotel-card-head">
        <div className="hotel-card-name-wrap">
          <h3 className="hotel-card-name">{name}</h3>
          {city && <span className="hotel-card-city">{city}</span>}
        </div>
        {price_per_night_usd != null && (
          <div className="hotel-card-price">
            <span className="hotel-price-amount">
              ${price_per_night_usd.toLocaleString("en-US", { maximumFractionDigits: 2 })}
            </span>
            <span className="hotel-price-label">/ night</span>
          </div>
        )}
      </div>

      {/* Star rating */}
      {rating != null && (
        <div className="hotel-card-rating">
          <StarRating rating={rating} />
          <span className="hotel-rating-num">{rating.toFixed(1)}</span>
        </div>
      )}

      {/* Summary */}
      {summary && (
        <p className="hotel-card-summary">{summary}</p>
      )}

      {/* Footer: booking link */}
      {url && (
        <div className="hotel-card-footer">
          <a
            href={url}
            target="_blank"
            rel="noopener noreferrer"
            className="hotel-card-link btn btn-soft btn-sm"
          >
            View hotel
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              width="13"
              height="13"
            >
              <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
              <polyline points="15 3 21 3 21 9" />
              <line x1="10" y1="14" x2="21" y2="3" />
            </svg>
          </a>
        </div>
      )}
    </div>
  );
}

/**
 * HotelResults — the top-level component used by ResultCard.
 *
 * @param {{ data: Array }} props
 */
export function HotelResults({ data }) {
  // Ensure we have a valid array of hotel objects
  const hotels = Array.isArray(data)
    ? data.filter((h) => h && typeof h === "object" && h.name)
    : [];

  if (hotels.length === 0) {
    return (
      <div className="md-empty">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
             strokeLinecap="round" strokeLinejoin="round">
          <path d="M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z" />
        </svg>
        <span>No hotel options found for this destination.</span>
      </div>
    );
  }

  return (
    <div className="hotel-results">
      {hotels.map((hotel, i) => (
        <HotelCard key={hotel.property_id || i} hotel={hotel} number={i + 1} />
      ))}
    </div>
  );
}

