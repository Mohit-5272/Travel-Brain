// Calendar dates must stay in the user's local day, including around DST changes.
export function localDate(date = new Date()) {
  const pad = n => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function tripPrompt({ origin, destination, days, adults, flightDate, budget, details, nationality = "" }) {
  const from = origin.trim();
  const to = destination.trim();
  const route = (from ? ` from ${from}` : "") + (to ? ` to ${to}` : "");
  const party = adults ? ` for ${adults} ${Number(adults) === 1 ? "adult" : "adults"}` : "";
  const parts = [`Plan a ${days ? days + "-day " : ""}trip${route}${party}.`];
  if (flightDate) parts.push(`Find one-way flights departing on ${flightDate}.`);
  if (budget) parts.push(`Keep the total trip budget under $${budget} for the group.`);
  parts.push("Suggest hotels and a day-by-day itinerary.");
  if (nationality.trim()) parts.push(`Nationality: "${nationality.trim()}".`);
  if (details.trim()) parts.push(`Additional details: ${details.trim()}`);
  return parts.join(" ");
}

const examples = [
  {
    emoji: "🇯🇵", title: "7 days in Japan",
    nationality: "Bangladeshi",
    origin: "Dhaka", destination: "Tokyo", days: 7, adults: 2, budget: 3800, ahead: 75,
    details: "Make this our first visit to Japan. Stay near a train station in Ueno or Asakusa. Pair a quiet temple visit with a street food walk, include a day trip to Kamakura and leave our arrival evening free. Suggest a rainy-day alternative and explain which train tickets to buy.",
  },
  {
    emoji: "🗼", title: "Paris under $2000",
    nationality: "Indian",
    origin: "Delhi", destination: "Paris", days: 5, adults: 1, budget: 2000, ahead: 90,
    details: "I am travelling solo. Look for a private room near the Métro and affordable cafés. Include the Louvre, a Seine walk and a morning in Montmartre. Group nearby sights together, flag advance reservations and leave one afternoon open for exploring.",
  },
  {
    emoji: "🏝️", title: "Bali long weekend",
    nationality: "Singaporean",
    origin: "Singapore", destination: "Bali", days: 4, adults: 2, budget: 1800, ahead: 35,
    details: "Fly into Denpasar (DPS), Indonesia. Keep the trip relaxed with a single hotel near Sanur Beach. Start after 10 am, plan at most one main activity per day and leave time for swimming. Include a sunset dinner, vegetarian restaurants and airport transfers. Avoid long drives.",
  },
  {
    emoji: "🚆", title: "Europe by rail",
    nationality: "British",
    origin: "London", destination: "Amsterdam", days: 10, adults: 2, budget: 4200, ahead: 60,
    details: "Fly only to Amsterdam. Spend three nights there, then take daytime trains to Berlin for three nights and Prague for three nights. Finish in Prague. Suggest budget stays near stations, give train travel times and set aside transfer days. Include one local market and a free walking route in each city.",
  },
];

export function tripExamples(today = new Date()) {
  return examples.map(example => {
    const date = new Date(today);
    date.setDate(date.getDate() + example.ahead);
    if (example.destination === "Bali") date.setDate(date.getDate() + (5 - date.getDay() + 7) % 7);
    const flightDate = localDate(date);
    const label = date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
    return {
      ...example, flightDate, label,
      prompt: tripPrompt({ ...example, flightDate }),
    };
  });
}
