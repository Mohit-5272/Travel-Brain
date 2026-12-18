import { tripExamples } from "../utils/tripPrompt.js";

export function Hero({ onSend }) {
  return (
    <section className="hero">
      <h2>
        Tell us the trip.<br />
        We&rsquo;ll handle the logistics.
      </h2>
      <p className="hero-sub">
        Flights, hotels, weather and a realistic day-by-day itinerary — researched
        by specialised agents and assembled into one plan.
      </p>

      <div className="suggestions">
        {tripExamples().map((s) => (
          <button
            key={s.title}
            className="suggestion"
            type="button"
            onClick={() => onSend(s.prompt)}
          >
            <span className="suggestion-emoji">{s.emoji}</span>
            <span className="suggestion-body">
              <strong>{s.title}</strong>
              <small>{s.origin} → {s.destination}</small>
              <small>{s.label} · {s.adults} {s.adults === 1 ? "adult" : "adults"}</small>
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}
