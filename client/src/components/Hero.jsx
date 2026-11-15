const SUGGESTIONS = [
  {
    emoji: "🇯🇵",
    title: "7 days in Japan",
    sub: "From Dhaka · food & temples",
    prompt: "Plan a 7 day Japan trip from Dhaka in April with a mid-range budget, focused on food and temples.",
  },
  {
    emoji: "🗼",
    title: "Paris under $2000",
    sub: "5 days · July · from Delhi",
    prompt: "I want a 5 day Paris trip in July from Delhi. Find flights, hotels near the centre and an itinerary under $2000.",
  },
  {
    emoji: "🏝️",
    title: "Bali long weekend",
    sub: "4 days · 2 travellers",
    prompt: "Plan a 4 day beach getaway to Bali from Singapore next month for two people, relaxed pace.",
  },
  {
    emoji: "🚆",
    title: "Europe by rail",
    sub: "10 days · backpacker",
    prompt: "Plan a 10 day Europe rail trip from London covering Amsterdam, Berlin and Prague on a backpacker budget.",
  },
];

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
        {SUGGESTIONS.map((s) => (
          <button
            key={s.title}
            className="suggestion"
            type="button"
            onClick={() => onSend(s.prompt)}
          >
            <span className="suggestion-emoji">{s.emoji}</span>
            <span className="suggestion-body">
              <strong>{s.title}</strong>
              <small>{s.sub}</small>
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}
