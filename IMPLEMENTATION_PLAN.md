# Travel Brain implementation roadmap

**Branch** `budget-restructuring` · **Status** Phases 1, 2 and 3 implemented locally.

Phase 2 now prioritizes flight accuracy. The Flight Agent retrieves dated flight options and fares from Google Flights via SerpApi MCP. Local airport data resolves cities and IATA codes. Google Hotels handles dated stays. Tavily remains the hotel fallback and visa search provider.

| Phase | Goal | Completion signal |
| --- | --- | --- |
| 1. Dedicated Groq key | Isolate itinerary usage | Five async workers use the selected credentials with agent-level progress |
| 2. Google Flights via SerpApi | Retrieve route-specific schedules and fares | Flight cards and budgets agree with validated provider results |
| 3. Google Hotels | Use structured rates for budgeting | Valid hotel results require zero extraction LLM calls |

## Architecture

### Current flow

```mermaid
flowchart LR
    I[Itinerary agent] --> D[Itinerary Groq client]
    F[Flight agent] --> GF[SerpApi Google Flights]
    GF --> Q[Validate routes, dates and fares] --> B
    Q --> C[Flight cards]
    V[Visa agent] --> W[Tavily MCP]
    V --> G[Primary Groq client]
    H[Hotel agent] --> S[Google Hotels via SerpApi MCP]
    S --> R[Validate nightly USD rates]
    H -. Fallback .-> W
    W --> E[Hotel snippet extraction] --> G
    E --> R
    R --> B[Trip budget]
```

## Configuration and local setup

Add the following placeholders to the root `.env.example` as each phase lands. Keep real credentials in the root `.env`. Preserve existing database, session, flight and weather settings. Keep Tavily configured for hotels and visas. Keep the SerpApi key on the server.

```dotenv
# Phase 1
GROQ_API_KEY=
GROQ_MODEL=openai/gpt-oss-20b
GROQ_ITINERARY_API_KEY=
GROQ_ITINERARY_MODEL=openai/gpt-oss-20b

# Phase 2
SERPAPI_API_KEY=
```

From the repository root, install dependencies on a fresh checkout and start development services.

```powershell
uv sync --locked
npm ci --include=dev
npm ci --prefix server --include=dev
npm ci --prefix client --include=dev
npm run dev
```

Open [the Vite client](http://localhost:5173). Restart the services after changing environment variables. Never include credentials in frontend variables, logs, screenshots or test fixtures.

## Phase 1 - Dedicated Groq key and model

**Implemented locally.** Set the optional itinerary key and model in the root `.env` and restart the server. Leave either field blank to inherit the corresponding primary setting. A Groq key supplied in the session takes priority over both server keys.

- [x] Resolve one itinerary client per request and use it for full plans and single-day edits.
- [x] Generate up to five days concurrently with async workers.
- [x] Keep three SDK retries, up to five wrapper retries on rate limits and one sequential retry pass for failed days on full plans.
- [x] Keep the existing server request limits without a dedicated itinerary deadline.
- [x] Report progress at agent level only.
- [x] Preserve successful days in order, use the original planning placeholder for missing days and preserve the previous itinerary on failed edits.
- [ ] Verify the dedicated key with a live trip and an isolated test database.

[Groq rate limits](https://console.groq.com/docs/rate-limits) apply at the organization level. Concurrent requests and layered retries can still cause long waits. Clear the dedicated settings to return to the primary credentials and model.

## Phase 2 - Accurate flight details with SerpApi Google Flights

**Implemented locally.** Use the [Google Flights API](https://serpapi.com/google-flights-api) for scheduled flight details and fare snapshots. A search result does not guarantee availability, the final booking price or live departure status.

All flight searches are outbound only and default to economy. Supply an exact departure date and 1 to 9 adults. Each search makes one Google Flights lookup. Trip length still controls the itinerary and hotel budget.

### Search and data flow

- [x] Load `SERPAPI_API_KEY` from the root environment. Discover tools on the [hosted SerpApi MCP server](https://serpapi.com/mcp) and verify support for `google_flights`, structured segments and one-way searches. The discovered search tool supports all required fields. Never expose credentials, raw request URLs or provider tokens in logs or browser responses.
- [x] In `src/agents/flight_agent.py`, resolve the requested airports or cities, departure date, traveler counts and cabin. Ask for missing or ambiguous details before quoting. Distinguish trip defaults from confirmed inputs. Use the local airportsdata directory for airport reference data.
- [x] Send `departure_id`, `arrival_id`, `outbound_date`, one-way type `2`, passenger and cabin parameters, and USD currency. Read both `best_flights` and `other_flights`, remove duplicate itineraries and retain up to three outbound options.
- [x] Omit return dates and departure tokens. Never look up a reverse leg or double an outbound price.
- [x] Validate the route and local departure date of each direction, including overnight connections. Keep flight numbers, operating carriers, airport codes, local departure and arrival dates and times, segment durations, stops and layovers when supplied. Render those fields directly from provider data.

### Pricing and display

- [x] Extend `src/utils/flight_prices.py` to preserve validated segments within each directional leg and pass `source="provider"` only for verified options. Maintain compatibility with older saved trips and user-entered fares.
- [x] Confirm currency, passenger count, per-person or party basis, cabin and trip coverage before including a fare in the budget. Leave uncertain amounts unpriced. Preserve the selected option across follow-ups only while search inputs still match.
- [x] Update the flight cards and summary to show the same options, price basis, source and retrieval time. Label results as snapshots. Exclude quotes older than an hour from recalculated budgets and bypass the provider cache on explicit refresh. Groq may summarize verified facts but must never supply missing flight numbers, schedules or prices.
- [x] Handle missing keys, quota errors, timeouts, unavailable routes and incomplete return results with a clear message. Keep other agents running and exclude unverified fares from the provider budget.

### Acceptance tests

- [x] Cover direct, connecting and overnight one-way fixtures. Verify multiple options use exactly one lookup and reject round-trip results.
- [x] Verify a USD 600 one-way party quote for two travelers contributes USD 600 once. A USD 300 per-person one-way quote for the same pair also contributes USD 600.
- [x] Test wrong airports, stale dates, missing prices, changed cabin or party size, empty results and provider errors. Confirm the visa and fallback hotel searches still use Tavily.
- [x] Compare one live route against the provider response for the same inputs and retrieval time. Check displayed segments, timestamps, totals, selected fare and in-memory checkpoint restoration.
- [ ] Run the database-backed restoration suite against a disposable local PostgreSQL instance.

**Rollback.** Restore the prior flight adapter and clearly labeled estimate behavior. Retain existing itinerary, hotel and visa configuration.

## Phase 3 — Structured Google Hotels search

**Implemented locally.** Use [Google Hotels results](https://serpapi.com/google-hotels-api) when valid stay dates and occupancy are available. Keep Tavily web search available for incomplete queries.

| Location | Change |
| --- | --- |
| `src/mcp_servers/remote.py` | Add structured hotel search and cache by destination, dates, occupancy and currency |
| `src/agents/hotel_agent.py` | Map properties into existing hotel records and bypass LLM extraction on successful structured results |
| `src/utils/hotel_rates.py`, `src/utils/trip_budget.py` | Validate nightly prices and preserve selection, caps and estimated-cost behavior |

### Implementation checklist

- [x] Confirm the MCP server exposes the Google Hotels engine and required parameters. If unavailable, retain Tavily search and report the missing capability.
- [x] Request destination, check-in, check-out, adults, available child occupancy details and USD. Validate that checkout follows check-in. Avoid inventing dates or guest counts.
- [x] Map property name, location, rating, available amenities and source link. Preserve stable identifiers for follow-up selections. Keep missing values unknown.
- [x] Accept only positive, finite nightly amounts in confirmed USD. Never substitute a total-stay price, package price or per-person amount for a nightly rate. Preserve the current labeled estimate when no usable rate exists.
- [x] Fall back to Tavily web search once for incomplete search inputs or unavailable structured results. Avoid repeating calls after authentication or quota failures.

When the full-stay USD quote matches the stay and differs only by rounding, the budget uses that total. For example, the Bali test returned $146 per night and $437 for three nights. A missing nightly rate still leaves the property unpriced for budgeting.

### Pricing fixture

For a confirmed USD response, the following example represents three nights.

```json
{
  "name": "Example Hotel",
  "rate_per_night": {"extracted_lowest": 85},
  "total_rate": {"extracted_lowest": 255}
}
```

The normalized nightly price is **$85**. The budget computes **$255** for three nights. Removing the nightly field must leave the quoted nightly price unknown.

**Acceptance tests**

- [x] Verify zero hotel extraction LLM calls for valid structured results.
- [x] Test missing rates, total-only quotes, foreign currencies, invalid dates and changes to guest counts.
- [x] Verify selected hotels, cheaper alternatives, nightly caps and older saved trips still work.
- [x] Confirm budget estimates remain visibly distinct from provider quotes.

**Rollback.** Revert the structured search path and continue using the Tavily web search interface.

## Release checklist

Keep each phase in a separate commit. Before and after each phase, replay the same short trip, week-long trip and single-day edit with fixed fixtures. Record itinerary elapsed time, retries, completed days, Groq tokens, search calls and hotel extraction calls. Measure live-provider runs separately because availability and quotas vary.

```powershell
# Run isolated tests with fake credentials and provider mocks
uv run python -m unittest discover -s tests -v
node --test server/test/trips.test.js server/test/travel.test.js
Push-Location client
npm exec -- vitest run
Pop-Location
npm run build --prefix client
```

- [ ] Set `PHASE2_TEST_URL` to an isolated loopback PostgreSQL test instance for database-backed suites. Disable tracing and record skipped tests.
- [ ] Verify the health endpoint, streamed progress, saved-trip reload and budget display in the browser.
- [ ] Compare results with the baseline and record regressions before starting the next phase.
- [ ] Confirm that no secrets or unrelated files are included in each commit.
