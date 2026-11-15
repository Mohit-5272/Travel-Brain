/**
 * calendar.js — iCal / Google Calendar export utility for TravelBrain AI
 *
 * generateICS(itineraryText, startDateStr, destination)
 *   Parses the itinerary markdown produced by itinerary_agent and returns
 *   a complete RFC 5545 .ics string with one VEVENT per time-block per day.
 *
 * downloadICS(icsString, filename)
 *   Creates a Blob URL and triggers a browser download of the .ics file.
 */

/**
 * Parses the itinerary markdown and returns a full RFC 5545 .ics string.
 *
 * @param {string} itineraryText  - Raw markdown itinerary from itinerary_agent
 * @param {string} startDateStr   - ISO date string "YYYY-MM-DD" for Day 1
 * @param {string} destination    - Destination city name (used in LOCATION & SUMMARY)
 * @returns {string}              - Complete .ics file contents
 */
export function generateICS(itineraryText, startDateStr, destination) {
  const lines = itineraryText.split("\n");
  const events = [];

  // Track which day we're currently parsing
  let currentDay = 0;

  // Three named time-blocks that the itinerary_agent always generates
  const TIME_BLOCKS = {
    morning:   { start: "090000", end: "120000" },
    afternoon: { start: "130000", end: "170000" },
    evening:   { start: "190000", end: "220000" },
  };

  // Parse the user-supplied (or today's) start date
  const baseDate = new Date(startDateStr + "T00:00:00");

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];

    // ── Detect "## Day N" headings ────────────────────────────────────────
    const dayMatch = line.match(/^##\s+Day\s+(\d+)/i);
    if (dayMatch) {
      currentDay = parseInt(dayMatch[1], 10);
      continue;
    }

    if (currentDay === 0) continue;

    // ── Detect Morning / Afternoon / Evening section headings ─────────────
    const lineLower = line.toLowerCase();
    for (const [blockName, times] of Object.entries(TIME_BLOCKS)) {
      if (lineLower.includes(blockName)) {
        // Calculate the calendar date for this day (Day 1 = baseDate)
        const eventDate = new Date(baseDate);
        eventDate.setDate(baseDate.getDate() + (currentDay - 1));

        // Format as YYYYMMDD (local — no UTC shift)
        const y = eventDate.getFullYear();
        const m = String(eventDate.getMonth() + 1).padStart(2, "0");
        const d = String(eventDate.getDate()).padStart(2, "0");
        const dateStr = `${y}${m}${d}`;

        // Collect the next non-empty, non-heading lines as the event description
        const descLines = lines
          .slice(i + 1)
          .filter((l) => l.trim() && !l.startsWith("#"))
          .slice(0, 3)
          .map((l) => l.replace(/[,;\\]/g, " ").trim())
          .join(" | ");

        const blockLabel =
          blockName.charAt(0).toUpperCase() + blockName.slice(1);

        events.push({
          uid: `travelbrain-day${currentDay}-${blockName}-${dateStr}@travelbrain.ai`,
          summary: `Day ${currentDay} ${blockLabel} — ${destination}`,
          description: descLines,
          location: destination,
          dtstart: `${dateStr}T${times.start}`,
          dtend: `${dateStr}T${times.end}`,
        });
        break; // only match the first time-block keyword per line
      }
    }
  }

  // ── Build the .ics content ────────────────────────────────────────────────
  // DTSTAMP uses UTC: strip non-digits from ISO string, keep 15 chars + "Z"
  const now =
    new Date().toISOString().replace(/[-:.]/g, "").slice(0, 15) + "Z";

  const eventBlocks = events
    .map(
      (e) =>
        `BEGIN:VEVENT\r\nUID:${e.uid}\r\nDTSTAMP:${now}\r\nDTSTART:${e.dtstart}\r\nDTEND:${e.dtend}\r\nSUMMARY:${e.summary}\r\nDESCRIPTION:${e.description}\r\nLOCATION:${e.location}\r\nEND:VEVENT`
    )
    .join("\r\n");

  return [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//TravelBrain AI//EN",
    "CALSCALE:GREGORIAN",
    "METHOD:PUBLISH",
    `X-WR-CALNAME:TravelBrain \u2014 ${destination}`,
    eventBlocks,
    "END:VCALENDAR",
  ].join("\r\n");
}

/**
 * Triggers a browser download of the given .ics content as a file.
 *
 * @param {string} icsString  - Output of generateICS()
 * @param {string} filename   - e.g. "travelbrain-tokyo.ics"
 */
export function downloadICS(icsString, filename = "travelbrain-trip.ics") {
  const blob = new Blob([icsString], { type: "text/calendar;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/**
 * Extracts a destination city name from the final answer markdown text.
 * Falls back to "Your Trip" if nothing is found.
 *
 * @param {string} answerText  - The `answer` field from the done SSE payload
 * @returns {string}
 */
export function extractDestinationFromAnswer(answerText = "") {
  // Matches "Your N-Day Trip to <Destination>"
  const m = answerText.match(/\d+-Day\s+Trip(?:\s+to\s+([A-Z][^\n#*]+?))?[\n\r#*]/);
  if (m && m[1]) return m[1].trim();

  // Fallback: grab first capitalised proper-noun sequence
  const words = answerText.match(/[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*/);
  return words ? words[0] : "Your Trip";
}

