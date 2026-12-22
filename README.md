<h1 align="center">TravelBrain AI</h1>

<p align="center">
  <img src="https://img.shields.io/badge/status-active-success.svg" alt="Status">
  <img src="https://img.shields.io/badge/python-3.11+-blue.svg" alt="Python">
  <img src="https://img.shields.io/badge/node-22.12+-green.svg" alt="Node.js">
  <img src="https://img.shields.io/badge/react-19-61dafb.svg" alt="React 19">
  <img src="https://img.shields.io/badge/langgraph-multi--agent-orange.svg" alt="LangGraph">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0-blue.svg" alt="License"></a>
</p>

---

<p align="center">
  A multi-agent AI travel planner built with LangGraph and React 19.<br>
  Describe your trip in plain English and get comprehensive plans with flights, hotels, weather, visa requirements, and day-by-day itineraries — planned by seven agents with four parallel research tasks, with full multi-turn conversational follow-ups.
</p>

<p align="center">
  <a href="https://travelbrain-blue.vercel.app/"><strong>Try the live demo</strong></a>
</p>

[![TravelBrain home screen in dark mode with saved trips, four sample routes and the trip prompt box](docs/screenshots/home.png)](docs/screenshots/home.png)

## 📝 Table of Contents

- [About](#about)
- [Screenshots](#screenshots)
- [Architecture](#architecture)
  - [Production architecture](#production-architecture)
  - [MCP servers and clients](#mcp-servers-and-clients)
- [Features](#features)
- [Getting Started](#getting_started)
  - [Optional LangSmith tracing](#optional-langsmith-tracing)
- [Deployment](#deployment)
- [Usage](#usage)
- [Development](#development)
- [Troubleshooting](#troubleshooting)
- [Contributing](#contributing)
- [Acknowledgements](#acknowledgement)

## 🧐 About <a name = "about"></a>

TravelBrain AI is a multi-agent travel planning system that transforms the tedious process of trip research into a single conversational experience. Instead of juggling multiple browser tabs for flights, hotels, weather, visa rules, and itinerary planning, you describe your trip naturally and **7 specialized AI agents** collaborate to deliver a complete plan.

The system features a **Router Agent** that intelligently dispatches work to the right agents, **4 data agents that run in parallel** (true concurrent fan-out), and **full multi-turn follow-up support** so you can refine any part of your plan without starting over.

| # | Agent | Runs | Responsibility |
|---|-------|------|----------------|
| 0 | 🧭 **Router Agent** | Always first | Classifies intent with Groq, falls back to local rules, and extracts trip details for the shared state |
| 1 | 🛫 **Flight Agent** | Parallel | One-way Google Flights schedules and group fares via SerpApi MCP |
| 2 | 🏨 **Hotel Agent** | Parallel | Google Hotels via SerpApi MCP for dated stays, with Tavily fallback |
| 3 | 🌤️ **Weather Agent** | Parallel | Current conditions and forecast intervals from OpenWeather via the local FastMCP server |
| 4 | 🛂 **Visa Agent** | Parallel | Searches Google via SerpApi for the traveler's passport country and destination, then summarizes the source snippets |
| 5 | 🗺️ **Itinerary Agent** | After research | Generates days with up to five async workers or edits one existing day |
| 6 | 📋 **Final Agent** | Last | Requests one trip summary, calculates the budget in Python and assembles the plan |

**Key capabilities:**

- **Follow-ups** keep the question next to its answer. A weather check displays the forecast. A hotel update shows the hotels and revised budget. Select **View full trip plan** to see the complete snapshot.
- **Selective editing** preserves unrelated itinerary days. A failed or out-of-range day edit leaves the prior itinerary intact.
- **Private history** keeps the five most recently saved trips per browser session. Selecting a trip restores its saved result and conversation thread.
- **Calendar export** uses the complete itinerary even when the current reply displays a single day.
- **Streaming progress** marks skipped steps as Retained. Redis caching is disabled by default.

## Screenshots

Follow a five-day trip from Bengaluru to Bangkok, from the initial request to a quieter third day. These screenshots use sample trips, progress events and hotel rates. Select any image to view it at full size.

| Build the trip | Track the agents |
| :---: | :---: |
| [![Trip Builder with a departure date, two adults, a $1,800 group budget and a request for free evenings](docs/screenshots/trip-builder.png)](docs/screenshots/trip-builder.png) | [![Seven-agent progress panel showing completed flight research and ongoing hotel, weather and visa searches](docs/screenshots/agent-progress.png)](docs/screenshots/agent-progress.png) |

| Compare cheaper hotels | Edit a single day |
| :---: | :---: |
| [![Two Bangkok hotel options with nightly prices, ratings and an estimated four-night cost](docs/screenshots/hotel-options.png)](docs/screenshots/hotel-options.png) | [![Updated day three with a late breakfast, a river crossing and a free evening](docs/screenshots/day-edit.png)](docs/screenshots/day-edit.png) |

## 🏗️ Architecture <a name = "architecture"></a>

### Production architecture

```mermaid
flowchart TD
    Browser["Browser"] <-->|"React app, API requests and SSE"| Vercel["Vercel · React and Vite"]
    Vercel <-->|"/api/* and /health"| Express
    subgraph Render["Render · Docker web service"]
        Express["Express"] <--> Python["Python · LangGraph agents"]
        Python <--> MCP["LangChain MCP adapters"]
    end
    Express <-->|"Sessions and saved trips"| Neon["Neon · PostgreSQL"]
    Python <-->|"Conversation checkpoints"| Neon
    Python <--> Groq["Groq"]
    MCP <--> Tools["Local and remote MCP servers"]
```

Vercel serves the frontend and forwards API requests to Render. The browser receives live agent progress through the same Vercel domain using Server-Sent Events (SSE).

### Trip lifecycle

```text
React → Express session and ownership check → Python → LangGraph router
                                                       ├─ Selected research in parallel
                                                       ├─ Optional day edit or rebuild
                                                       └─ One final summary and budget
React ← Save acknowledgement ← PostgreSQL snapshot ← Completed checkpoint
```

The browser first requests `GET /api/trips` to establish its session. Express creates a thread for a new trip. A follow-up requires a matching owner, database configuration and saved checkpoint. Busy, unavailable and stale threads cannot overwrite the saved plan.

Both `POST /api/travel` and `GET /api/travel/stream` accept `message` and an optional `thread_id`. The streaming route sends `progress` and `done` before confirming persistence with `trip_saved` or `trip_save_failed`. The JSON route returns `saved`. When acknowledgement is lost, **Check again** verifies the exact saved turn without submitting another plan.

The itinerary step runs only for new plans, rebuilds and edits. For example, “Find cheaper hotels” runs the router, hotel search and final summary. A successful Google Hotels lookup supplies structured prices directly. The Tavily fallback adds a model call to extract hotel details.

### MCP servers and clients

TravelBrain uses **LangChain MCP Adapters** for all Model Context Protocol (MCP) client calls. The shared `MultiServerMCPClient` discovers tools on the requested server only. A Weather lookup can run even if another provider is unavailable.

| Server | Transport | How TravelBrain uses it |
| --- | --- | --- |
| Weather | Local stdio | The app starts its **standalone FastMCP v2** server with the project Python interpreter. It calls `get_current_weather` and `get_forecast` concurrently with the same `city`. |
| AviationStack | Local stdio | Optional airport and airline tools run in a separate `uvx` environment with `mcp<2`. One-way fare searches use SerpApi. |
| SerpApi | Streamable HTTP | Google Flights, Google Hotels and Google Search for visa information share the `search` tool. |
| Tavily | Streamable HTTP | The hotel agent calls `tavily_search` when a structured hotel search is unavailable or incomplete. |

Each uncached SerpApi lookup opens a session, discovers the tool and invokes `search` once with the original `params` and `mode="complete"`. A unique tool-call ID preserves structured results. The response handler checks error status first and supports structured data, JSON and plain text. Flight searches have a 75-second timeout. Hotel and visa searches have a 45-second timeout.

The app starts local MCP servers as needed. You do not need to open extra ports. The MCP Python SDK remains a transitive dependency of FastMCP and the adapters.

## ✨ Features <a name = "features"></a>

### User-Facing Features

- 💬 **Natural language planning** — no forms, just conversation
- 🔄 **Multi-turn follow-ups** — refine flights, hotels, weather, visa, or specific days; previous agent outputs are preserved with a **✓ Retained** badge
- 🛂 **Visa & entry requirements** — passport-specific research with a clarification prompt when the passport country or destination is missing
- 🗂️ **Saved trips sidebar** — up to 5 past trips stored and instantly restorable; follow-up queries update the same card (no duplicates)
- 📅 **iCal export** — download your itinerary as a `.ics` file for Apple Calendar, Google Calendar, or Outlook
- 🌍 **Animated world map background** — with SVG flight path animation
- 🎨 **Dark / light mode** — toggle between themes
- 📤 **Export options** — copy to clipboard, download as Markdown, print, or export to calendar
- 🛠️ **Trip builder UI** — optional form-based input for structured planning
- 📊 **Real-time progress** — 7-agent status panel updated live while planning
- 🌐 **Responsive design** — works on desktop and mobile

### Technical Features

- ⚡ **Graph-level parallelism** — flight, hotel, weather, visa agents run simultaneously in LangGraph threads
- ⚡ **Async concurrency** — `asyncio.gather()` fetches current weather and forecast together. Up to five async workers generate itinerary days.
- 🧭 **Router Agent** — asks the primary Groq model to classify every request using trip context and up to four prior user messages. Invalid replies, API errors and timeouts fall back to local rules. A request for flights alone can run without an existing itinerary.
- 🗃️ **Entity persistence** — `destination`, `origin`, `duration_days`, `travelers`, `trip_start_date` persisted in PostgreSQL checkpoint and carried forward automatically to every follow-up turn
- ✂️ **Surgical day editing** — `_splice_day_into_itinerary()` regex-replaces only the targeted `## Day N` section in existing markdown; all other days untouched
- 📡 **SSE streaming** — real-time agent progress delivered via Server-Sent Events; `{ type: "progress" }` per node; `active_agents` list drives retained-vs-running UI logic
- 💾 **Persistent state** — LangGraph checkpointer saves full `TravelState` to PostgreSQL per `thread_id`
- **Session persistence** uses PostgreSQL for encrypted session data, owner-scoped trip snapshots and LangGraph checkpoints.
- 🐳 **Docker deployment** — multi-stage build with non-root user
- 🏥 **Health checks** — `/health` endpoint for container orchestration
- 🔄 **Graceful fallbacks** — Missing flight quotes leave the budget incomplete. Searches work without Redis.
- 🔄 **Groq rate limits** — itinerary workers share a limiter that reads retry and quota headers. Long waits can pause generation and produce a warning.
- 🧪 **Test coverage** — Python unit and integration tests, Node API tests, and Vitest with React Testing Library

## 🏁 Getting Started <a name = "getting_started"></a>

### Prerequisites

- **Python 3.11+**
- **Node.js 22.12+** and **npm** for the Vite client
- **[uv](https://docs.astral.sh/uv/)** — Python package manager
- **PostgreSQL** — local or cloud ([Neon](https://neon.tech/), [Render](https://render.com/), [Supabase](https://supabase.com/))
- **Provider credentials** for the features you use
  - [Groq](https://console.groq.com/) — routing, summaries, visa synthesis and default itinerary generation
  - [SerpApi](https://serpapi.com/) — Google Flights, Google Hotels and visa research
  - [OpenWeather](https://openweathermap.org/api) — current conditions and forecasts
  - [Tavily](https://tavily.com/) — optional hotel search fallback

### Local Installation

**1. Clone the repository**

```bash
git clone https://github.com/Mohit-5272/Travel-Brain.git
cd Travel-Brain
```

**2. Install Python dependencies**

```bash
uv sync --locked
```

This creates `.venv` and installs the versions in `uv.lock`, including FastMCP 2.x and LangChain MCP Adapters.

**3. Install Node.js dependencies**

```bash
npm ci --include=dev
npm ci --prefix server --include=dev
npm ci --prefix client --include=dev
```

**4. Configure environment variables**

For a new installation, copy the template in the repository root. Skip this step if you already have a root `.env`.

```bash
cp .env.example .env
```

In PowerShell, use `Copy-Item .env.example .env`. Keep all provider keys in the root `.env` and out of the frontend. Replace the placeholders below and leave unused optional keys blank.

```dotenv
# ---- LLM ----
GROQ_API_KEY=gsk_xxxxxxxxxxxxx
GROQ_MODEL=openai/gpt-oss-20b
GROQ_ITINERARY_API_KEY=
GROQ_ITINERARY_MODEL=
GEMINI_ITINERARY_API_KEY=

# ---- MCP servers ----
SERPAPI_API_KEY=xxxxxxxxxxxxx
OPENWEATHER_API_KEY=xxxxxxxxxxxxx
TAVILY_API_KEY=
AVIATIONSTACK_API_KEY=

# ---- LangGraph checkpointer + trips DB ----
DATABASE_URL=postgresql://user:password@host:5432/dbname

# No Redis service is required
CACHE_ENABLED=false

# ---- Server ----
HOST=127.0.0.1
PORT=5000
SESSION_SECRET=replace_with_a_unique_random_secret
```

**Environment variable reference:**

| Variable | Required | Purpose | Default |
|---|:---:|---|---|
| `GROQ_API_KEY` | Yes, unless supplied in the session | Routing, summary, visa synthesis, hotel fallback and default itinerary generation | — |
| `DATABASE_URL` | Yes | PostgreSQL for sessions, saved trips and checkpoints | — |
| `SESSION_SECRET` | Required in production | Stable random secret shared by API instances | Random per development process |
| `COOKIE_SECURE` | For HTTPS | Require secure session cookies | Enabled in production |
| `TRUST_PROXY_HOPS` | For trusted proxies | Count of trusted proxy hops | Disabled |
| `SERPAPI_API_KEY` | For flights, structured hotels and visas | One key for Google Flights, Google Hotels and Google Search via SerpApi MCP | — |
| `TAVILY_API_KEY` | For hotel fallback | Web search when Google Hotels cannot provide usable results | — |
| `OPENWEATHER_API_KEY` | For weather | Current conditions and forecasts via the local Weather server | — |
| `AVIATIONSTACK_API_KEY` | Optional | AviationStack tools in the separate `uvx` environment | — |
| `GROQ_MODEL` | ❌ | LLM model identifier | `openai/gpt-oss-20b` |
| `GROQ_ITINERARY_API_KEY` | Optional | Separate Groq key for itinerary generation and edits. A session Groq key takes precedence. | `GROQ_API_KEY` |
| `GROQ_ITINERARY_MODEL` | Optional | Model for itinerary generation and edits | `GROQ_MODEL` |
| `GEMINI_ITINERARY_API_KEY` | Optional | When set, selects Gemini for itineraries and edits, overriding Groq for this agent only | Unset |
| `GEMINI_ITINERARY_MODEL` | Optional | Model used when the Gemini itinerary key is set | `gemini-3.8-flash` |
| `REDIS_URL` | ❌ | Cache server connection string | Disabled when unset |
| `CACHE_ENABLED` | ❌ | Opt in to Redis caching with a configured `REDIS_URL` | `false` |
| `CACHE_RECONNECT_SECONDS` | ❌ | Seconds before retrying failed Redis | `60` |
| `HOST` | ❌ | Server bind address | `127.0.0.1` |
| `NODE_PORT` or `PORT` | Optional | Express port. `NODE_PORT` takes precedence. | `5000` |
| `APP_PORT` | ❌ | Host-side port for Docker Compose | `5000` fallback, `8000` in the example |
| `LANGCHAIN_TRACING_V2` | ❌ | LangSmith tracing (optional) | — |
| `LANGCHAIN_API_KEY` | ❌ | LangSmith API key (optional) | — |

Leave `GEMINI_ITINERARY_API_KEY` blank to use Groq for the itinerary. Restart the server after editing the root `.env`.

Each itinerary day has a **60-second timeout per attempt**, including SDK retries and rate-limit waits. When quota permits, a full rebuild retries failed days in a final pass. The UI reports progress per agent. The server logs show each day's attempt and elapsed time.

**5. Set up PostgreSQL**

Point `DATABASE_URL` at a PostgreSQL database. For a local instance without TLS use `?sslmode=disable`. On a fresh database the application role needs permission to create tables.

**Existing installations** must follow the [database rollout guide](server/db/README.md) before starting against a legacy table. Pause writes and make a backup first. The migration archives old records that have no verified owner. They are never assigned to the first visitor. A migrated installation can start normally.

**6. Start local development**

```bash
npm run dev
```

Open **http://localhost:5173**. The root command starts Vite and Express together. Vite proxies `/api` and `/health` to Express on port 5000. Press Ctrl+C to stop both. Docker is optional for this workflow.

**7. Optional local production build**

Stop the development servers first to free port 5000. From the repository root, run the following commands.

```bash
npm --prefix client run build
npm --prefix server start
```

Open **http://127.0.0.1:5000**. Express serves the built frontend from `client/dist` and launches Python through `uv run python run_agent.py` for planning requests.

### Docker Installation

Compose starts only **app**. Provision PostgreSQL separately. Set `DATABASE_URL` to a host reachable from the container. With Docker Desktop, use `host.docker.internal` for a database on your computer. Inside the container, `localhost` refers to the container itself.

Set a unique `SESSION_SECRET` in the root `.env`. Follow the [database rollout guide](server/db/README.md) first for a legacy installation. Run these commands from the repository root.

```sh
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker compose logs -f app
```

The example `APP_PORT=8000` publishes http://localhost:8000. When `APP_PORT` is unset, the host port defaults to 5000. Inside Compose, Express always listens on 5000. Stop the stack with `docker compose down`.

### Optional LangSmith tracing

To inspect a local itinerary run, set these variables in the root `.env`. Use the API endpoint for your LangSmith region. The example uses the US endpoint.

```dotenv
LANGCHAIN_TRACING_V2=true
LANGCHAIN_API_KEY=replace_with_your_langsmith_key
LANGCHAIN_PROJECT=TravelBrain-Development
LANGCHAIN_ENDPOINT=https://api.smith.langchain.com
```

Restart `npm run dev`, generate a trip on localhost and open **TravelBrain-Development** in [LangSmith](https://smith.langchain.com/). Expand `itinerary_agent` to inspect model calls, latency and token usage when the provider reports it.

Local tracing sends prompts and responses to LangSmith Cloud. Use synthetic trip details and set `LANGCHAIN_TRACING_V2=false` when finished. Local tracing requires no changes on Render or Vercel. For production tracing, configure the variables on Render only and use a separate project name.

## 🚀 Deployment <a name = "deployment"></a>

### Vercel frontend and Render backend

1. **Render** — Deploy `main` as a Docker web service using the repository root and `./Dockerfile`. Leave `NODE_PORT` unset so Express uses Render's `PORT`. Set **Health Check Path** to `/` for a lightweight check. The separate Dockerfile health check still uses `/health`, which runs Python credential and cache checks and can take longer to respond. Supply the server configuration below and the provider keys from the [installation section](#getting_started) through Render's environment settings.
2. **HTTPS sessions** — Set `COOKIE_SECURE=true`. When TLS terminates at a trusted proxy, set `TRUST_PROXY_HOPS` to the verified proxy depth and restrict direct access to the backend. Check that the browser receives and sends the same `travelbrain_session` cookie on successive requests.
3. **Vercel** — Import `main`, set **Root Directory** to `./` and choose **Other** as the **Application Preset**. Select Node.js 22 and leave build overrides disabled. The root [vercel.json](vercel.json) builds the client and forwards both routes below to [the Render backend](https://travelbrain-api-okf2.onrender.com). If you deploy your own backend, change both destinations to your service URL before deploying the frontend.
4. **Verify before cutover** — Open `/health` through the frontend and check `ready` and `missing` in the JSON. Verify a streamed plan ends with `trip_saved`. Reload, reopen it, then check that another browser profile has separate history. See the [verification and rollback guide](server/db/README.md).

| Vercel setting | Value |
| --- | --- |
| Install command | `npm ci --prefix client --include=dev` |
| Build command | `npm --prefix client run build` |
| Output directory | `client/dist` |
| API rewrite | `/api/:path*` |
| Health rewrite | `/health` |

Keep API keys, database URLs and session secrets on the backend. The client calls relative URLs. No frontend API key or base URL variable is needed.

```dotenv
NODE_ENV=production
HOST=0.0.0.0
SESSION_SECRET=replace_with_a_unique_random_secret
COOKIE_SECURE=true
DATABASE_URL=postgresql://user:password@host:5432/database
CACHE_ENABLED=false
LANGCHAIN_TRACING_V2=false
```

### Docker Compose (self-hosted)

Use the same Compose commands as above. Set `COOKIE_SECURE=true` behind HTTPS. The example below belongs inside a TLS-enabled Nginx server block on the Docker host. Match the upstream port to `APP_PORT`. Forward the scheme and disable buffering for live progress. Keep query strings out of access logs because the streaming endpoint accepts the question in its URL.

```nginx
location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_buffering off;
    proxy_read_timeout 660s;
    access_log off;
}
```

### Cache configuration

Keep `CACHE_ENABLED=false` and leave `REDIS_URL` unset locally and on Render. No Redis or Render Key Value service is required. The health response should show `cache.enabled` and `cache.connected` as false. PostgreSQL stores sessions, trip history and checkpoints. Repeated research may make additional provider calls.

### PostgreSQL Setup

**Option 1: Neon (serverless, recommended)**

1. Create a database at [Neon](https://neon.tech/)
2. Copy the connection string and set as `DATABASE_URL`

**Option 2: Render PostgreSQL**

1. Create a **PostgreSQL** service on Render (free tier available)
2. Copy the **External Database URL** and set as `DATABASE_URL`

**Option 3: Supabase**

1. Create a project at [Supabase](https://supabase.com/)
2. Navigate to Project Settings → Database → Connection pooling
3. Copy the connection string and set as `DATABASE_URL`

Both the LangGraph checkpointer tables and the `trips` table are created automatically on first run.

## 🎈 Usage <a name="usage"></a>

### Planning Your First Trip

1. **Start a new trip**

   Enter a request like this in the chat, using a future departure date.

   ```
   Plan a 5-day trip from Bengaluru to Bangkok for 2 adults.
   Find one-way flights departing on 2027-03-15.
   Keep the total trip budget under $1,800 for the group.
   Suggest hotels and a day-by-day itinerary. Nationality: "Indian".
   Additional details: Include street food and temples. Leave each evening free.
   ```

   Or click a suggestion card on the home screen.

2. **Watch the 7 agents work**

   You'll see real-time progress as each agent runs:
   - 🧭 Router Agent: Extracting entities and selecting route
   - 🛫 Flight Agent: Checking one-way schedules and fares
   - 🏨 Hotel Agent: Searching accommodations
   - 🌤️ Weather Agent: Fetching forecasts
   - 🛂 Visa Agent: Checking entry requirements
   - 🗺️ Itinerary Agent: Planning daily activities
   - 📋 Final Agent: Assembling the complete plan

3. **Review your plan**

   The full result card includes a trip summary, budget, flights, hotels, current weather and available forecasts, visa information and a daily itinerary.

4. **Export or continue**

   Use the toolbar icons to:
   - 📋 Copy to clipboard
   - ⬇️ Download as Markdown
   - 📅 Export itinerary to calendar (.ics)
   - 🖨️ Print
   - Ask follow-up questions in the same thread

### Multi-Turn Follow-ups

| Request | Research | Days shown or changed |
| --- | --- | --- |
| Find cheaper hotels | Hotels | None. The reply includes the updated budget. |
| What is the weather in Paris? | Weather | None. The forecast appears under the question. |
| Change day 3 | None | Only day 3 |
| Change day 10 of a five-day trip | None | No changes. The app displays an out-of-range warning. |
| Find cheaper hotels and update day 2 | Hotels | Only day 2 |
| Rebuild the itinerary | Reuse prior research | All days |
| Switch to Tokyo or change the trip length | All four providers | All days |
| Summarize this trip | None | No changes |

The router runs first and the final agent assembles the plan once. **Retained** identifies skipped steps. Every successful follow-up updates the same history card.

### Flight, hotel and visa searches

- **Flights** — Include departure and arrival cities or IATA codes, a future departure date in `YYYY-MM-DD` format and the number of adults (1–9). The default cabin is economy. Tokyo expands to `HND,NRT` in a single search. Use a specific airport code to narrow the search. The app shows up to three one-way options with group prices in USD and local airport times. Ask “Refresh flights” or “Use flight option 2”. The app does not book flights or track live delays.
- **Hotels** — Include a start date, duration, adult count and any children's ages. A four-day trip means three nights. Google Hotels supplies structured rates. If the search is incomplete or unavailable, the agent tries Tavily once. Treat web rates as estimates. Ask “Use hotel option 2” or “Find cheaper hotels”.
- **Visas** — Provide the passport country and destination. For example, `Nationality: "India"` and `Nationality: "Indian"` both identify an Indian passport. The agent asks for missing details and never infers nationality from the departure city. It summarizes up to five Google results with source URLs. Confirm entry rules with the relevant embassy before traveling.

### Trip budgets and fares

Try `Plan a 5-day trip to Japan from Delhi for 2 people with a budget of $2,000`. The builder uses USD. The cap covers everyone unless you specify `per person`. Follow up with `Find cheaper hotels`, `Change my budget to $2,500` or `Remove the budget`. A nightly hotel limit or a flight limit stays separate from the trip cap.

The planner searches for one-way flights only. SerpApi supplies structured Google Flights quotes. To supply a known price, say `My one-way flight costs $800 total` or `My one-way flight costs $400 per person`. Missing fares leave the full cost unconfirmed. Refresh flights on older trips to replace estimates with structured options.

The estimate includes one nightly hotel rate, daily allowances of $50 for activities, $40 for meals and $20 for transport per traveler, and a 15% buffer. Missing hotel prices use a labeled $100 nightly estimate. The flight allowance reserves room for that buffer. An over-budget itinerary shows the shortfall without discounting prices.

USD, INR and JPY are supported for fares and limits. For conversion, provide a rate in the trip chat using the format `1 USD = 150 JPY` or set `TRAVEL_FX_RATES` in the server environment. Use current local currency units per USD and an ISO date. The example rate is illustrative. Future dates and rates older than seven days are rejected. No automatic exchange-rate feed is configured.

### Saved Trips Sidebar

A browser session keeps its five most recently saved trips. Tabs sharing the cookie share history. Another browser profile starts with separate history. Select a card to reopen its latest question and snapshot after a reload. **New trip** clears the active conversation and keeps saved cards.

The session expires after 12 hours of inactivity. Clearing the cookie or losing the session ends access to its history. Deleting or pruning a card prevents further API access to its thread. LangGraph checkpoint data remains under a separate retention policy.

### Calendar Export

After generating an itinerary with a start date:

1. Click the **📅 calendar icon** in the result card toolbar
2. A `.ics` file is downloaded with Morning / Afternoon / Evening events for each day
3. Import into Apple Calendar, Google Calendar, Outlook, or any standards-compliant calendar app

### Using the Trip Builder

If you prefer structured input:

1. Click the **sliders icon** next to the chat input
2. Fill in your departure city, destination, flight departure date, duration, adult count and total group budget in USD. Enter the passport country or nationality in **Nationality** for visa research.
3. Add preferences such as “Start after 10 am, keep afternoons free and suggest vegetarian restaurants” in **Additional details**.
4. Choose **Use this prompt** to copy the preview into the chat box. Review or edit it before sending. The router, itinerary planner and summary model receive your request, including those preferences.

The four example cards send their prompts immediately. Each includes a future departure date, a route, traveler count, nationality, group budget and preferences. Bali flights use Denpasar (DPS), and the Europe rail example searches for the outbound flight to Amsterdam only.

## 🛠️ Development <a name = "development"></a>

### Project Structure

```
.
├── client/                  # React 19 frontend (Vite)
│   ├── src/
│   │   ├── components/      # AgentPanel, TripSidebar, ResultCard, FlightResults, ...
│   │   ├── hooks/           # useTravel (SSE + agent state machine), useTheme
│   │   ├── api/             # Axios client
│   │   └── utils/           # calendar.js (iCal export), markdown parser, helpers
│   ├── dist/                # Build output (gitignored)
│   └── package.json
├── server/                  # Express.js v5 backend
│   ├── routes/              # travel.js, trips.js, health.js
│   ├── middleware/          # CORS, sessions
│   ├── db/                  # Session-owned trip storage, migration and rollout guide
│   ├── services/            # pythonRunner.js (child process bridge)
│   └── index.js             # Entry point
├── src/                     # Python LangGraph backend
│   ├── agents/              # router_agent, flight_agent, hotel_agent,
│   │                        # weather_agent, visa_agent, itinerary_agent, final_agent
│   ├── graph/               # state.py (TravelState + entity fields), graph.py, runner.py
│   ├── mcp_servers/
│   │   ├── config.py        # Server registry, shared client and tool discovery
│   │   ├── client.py        # Session-bound adapter calls
│   │   ├── response.py      # Structured results, text and tool errors
│   │   ├── serpapi.py       # Shared search invocation and response decoding
│   │   ├── flights.py       # Flight search and provider error handling
│   │   ├── remote.py        # Google Hotels, visa research and Tavily fallback
│   │   ├── local.py         # Weather and AviationStack tools
│   │   ├── weather_server.py # FastMCP v2 server for OpenWeather
│   │   └── diagnostics.py   # Per-server connectivity checks
│   ├── clients/             # LLM clients, Groq rate limits, checkpointer and cache
│   ├── config/              # settings.py, session.py (ContextVar credentials)
│   └── utils/               # Airport lookup, fare and hotel validation, passports and budgets
├── tests/                   # Python agent, MCP and checkpoint tests
├── .env.example             # Environment template
├── docker-compose.yml       # Docker orchestration
├── Dockerfile               # Multi-stage Python + Node build
├── package.json             # Combined client and server development command
├── pyproject.toml           # Direct Python dependencies
├── uv.lock                  # Resolved Python dependencies
├── vercel.json              # Vercel deployment config
├── run_agent.py             # stdin/stdout agent bridge (spawned by Node)
└── check_config.py          # Key/DB validation helper (spawned by Node)
```

### Running in Development Mode

Complete the [local installation](#local-installation) once. On subsequent runs, start both services from the repository root.

```bash
npm run dev
```

This starts Express with nodemon and Vite with hot reload. Press Ctrl+C to stop both. To run one service separately, use `npm run dev --prefix server` or `npm run dev --prefix client`.

Open `http://localhost:5173`. API requests and SSE streams are automatically proxied to Express on port **5000** via `vite.config.js`. SSE proxy buffering is disabled so streaming events arrive in real time.

### Testing

Run these checks from the repository root after installing dependencies. Disable tracing for tests. For the database suites, set `PHASE2_TEST_URL` to a disposable PostgreSQL instance on `localhost` or `127.0.0.1` with database and schema creation privileges. Those tests skip when the variable is absent.

```sh
npm --prefix client test
npm --prefix client run build
node --test server/test/trips.test.js server/test/travel.test.js
uv lock --check
uv pip check
uv run --locked python -m unittest discover -s tests -v
```

The HTTP scenario uses synthetic Paris and Tokyo trips, real Python workers and PostgreSQL, and deterministic provider responses. It checks session separation, checkpoint restoration, one saved update, unchanged itinerary days and a weather follow-up. See [the verification and rollback steps](server/db/README.md).

### Verify MCP and Docker

Run the focused adapter tests and list the local Weather tools without making a weather API request.

```sh
uv run --locked python -m unittest discover -s tests -p "test_mcp*.py" -v
uv run --locked python -c "import asyncio; from src.mcp_servers import load_tools; print(sorted(asyncio.run(load_tools('weather'))))"
```

To repeat discovery in the runtime image, build from a clean source tree with local secrets excluded. The discovery container runs without network access and exits after printing the tool names.

```sh
docker build -t travel-brain:mcp-check .
docker run --rm --network none travel-brain:mcp-check uv run python -c "import asyncio; from src.mcp_servers import load_tools; print(sorted(asyncio.run(load_tools('weather'))))"
```

Both checks should list `get_current_weather` and `get_forecast`. To check the full application, start the [Compose service](#docker-installation) with PostgreSQL configured and open `/health` on its published port. Check `status`, `ready` and `missing` separately. A running server can still lack credentials, and this endpoint does not test individual MCP providers.

**Migration verification** — All 95 Python tests passed with a disposable PostgreSQL database. The Docker image started with `node server/index.js` and Python 3.11.2. It discovered both Weather tools and 13 AviationStack tools over stdio. A local test server verified Streamable HTTP without a live SerpApi search.

### Adding a New Agent

Register the agent in `src/graph/graph.py` and its result in `src/graph/state.py`. Extend the routing rules, progress event mapping and React agent list. Check both skipped and active cases. Parallel research must converge on the requested itinerary action or the final summary exactly once.

### Shared Graph State

`TravelState` stores trip entities, research results, itinerary Markdown, the final answer and per-turn routing decisions. `research_agents` specifies parallel work. `itinerary_mode` is `preserve`, `edit` or `rebuild`. `target_day` identifies a single edit. The response includes a `turn` object so the UI can choose the relevant sections.

## 🤔 Troubleshooting <a name = "troubleshooting"></a>

<details>
<summary><b>Port already in use</b></summary>

If port 5000 is busy, use `netstat -ano | findstr :5000` on Windows or `lsof -i :5000` on macOS or Linux to identify the listener. Stop the appropriate development server or change `NODE_PORT` and the Vite proxy target together.
</details>

<details>
<summary><b>Planning fails immediately</b></summary>

Check the server logs (terminal where you ran `npm start`). Common issues:

**Missing API key:**
```
Error: GROQ_API_KEY is missing
```
→ Add all required keys to `.env`

**Database connection failed:**
```
Error: DATABASE_URL is missing
```
→ Ensure PostgreSQL is running and `DATABASE_URL` is correct

**Python dependencies missing:**
```
ModuleNotFoundError: No module named 'langchain'
```
→ Run `uv sync --locked` from the project root
</details>

<details>
<summary><b>Multi-turn follow-ups not working</b></summary>

After a reload, select the saved card to restore the thread. Check that the same browser profile still has its session cookie and the API uses a stable `SESSION_SECRET`. A database override change, expired session, missing checkpoint or deleted card can prevent access. If the server rejects the saved thread, start a new trip.

**Retained agents not showing:** Ensure the `useTravel` hook is receiving the `active_agents` array from the router's SSE `progress` event. Check the browser console for SSE parse errors.
</details>

<details>
<summary><b>Model does not exist error</b></summary>

```
Error: The model 'openai/gpt-oss-20b' does not exist
```

AI providers retire models periodically. Check available models:

```bash
curl -H "Authorization: Bearer $GROQ_API_KEY" https://api.groq.com/openai/v1/models
```

Then update `.env`:

```dotenv
GROQ_MODEL=<new-model-id>
```
</details>

<details>
<summary><b>Visa results empty</b></summary>

1. Specify a destination and one passport country. Try `Visa requirements for Japan. Nationality: "Indian".`
2. Check `SERPAPI_API_KEY` and the available search quota. The visa agent uses Google Search through SerpApi and requires snippets with source URLs.
3. Check the Groq key if the search succeeds but the summary fails. When automatic research fails, the app directs you to official sources.
</details>

<details>
<summary><b>Flight/hotel data missing</b></summary>

For missing flights, check `SERPAPI_API_KEY`, available searches, airport codes, departure date and adult count. The server's `[flight]` logs distinguish invalid input, provider errors and rejected fares.

For hotels, check the stay dates and guest count. If Google Hotels cannot return usable rates, verify that `TAVILY_API_KEY` is set for the fallback.
</details>

<details>
<summary><b>Plans take too long</b></summary>

Response time depends on provider latency, caching and the number of days generated. Research-only follow-ups skip day generation.

**If consistently > 2 minutes:**

1. Check provider quotas and retry delays.
2. **Check Groq status** — Groq is typically fast; check https://status.groq.com
3. **Reduce trip length** — 10+ day itineraries generate more parallel LLM calls
</details>

<details>
<summary><b>Trips sidebar not saving</b></summary>

Check the API startup log, database permissions and session cookie. A legacy database requires the [owned history migration](server/db/README.md). A `done` event means planning finished. Check for `trip_saved` before expecting a sidebar refresh. A sixth new trip prunes only the oldest saved record in the current session.
</details>

<details>
<summary><b>iCal export produces empty file</b></summary>

The calendar export requires:
- An itinerary with `## Day N` headings
- Time-block keywords: `Morning`, `Afternoon`, or `Evening` in the itinerary text
- A `trip_start_date` in the SSE `done` payload (set by router_agent from the user's query)

If the start date is missing, the export falls back to today's date.
</details>

<details>
<summary><b>Docker build fails</b></summary>

Inspect disk use with `docker system df`. Keep database volumes and backups intact. Verify the Python lockfile with `uv lock --check`. For an interpreter error, confirm both the Python builder and runtime inherit `python-base` and use `/usr/bin/python3.11`. After building, [verify MCP and Docker](#verify-mcp-and-docker) to check the runtime environment.
</details>

<details>
<summary><b>Vercel deployment 404s</b></summary>

For a missing homepage, check the repository root setting and confirm `client/dist/index.html` exists after the build. For missing API responses, compare the `/health` and `/api/:path*` rewrites with the deployed API hostname. If the page loads but sessions do not persist, check the secure cookie and proxy configuration.
</details>

<details>
<summary><b>PostgreSQL SSL errors</b></summary>

```
Error: SSL SYSCALL error: EOF detected
```

Managed PostgreSQL providers require SSL. The app defaults to `sslmode=require`.

For **local PostgreSQL without SSL**:

```dotenv
DATABASE_URL=postgresql://travelbrain:password@localhost:5432/travelbrain?sslmode=disable
```
</details>

## 🤝 Contributing <a name = "contributing"></a>

Contributions are welcome! This is an actively developed project.

### Development Setup

1. **Fork and clone**

```bash
git clone https://github.com/your-username/Travel-Brain.git
cd Travel-Brain
```

2. **Install dependencies**

```bash
uv sync --locked
npm ci --include=dev
npm ci --prefix server --include=dev
npm ci --prefix client --include=dev
```

3. **Create a feature branch**

```bash
git checkout -b feature/your-feature-name
```

### Contribution Guidelines

**Code standards:**

- **Python**: PEP 8, type hints where applicable
- **JavaScript**: ES6+, functional React components with hooks
- **Commits**: Conventional commits (`feat:`, `fix:`, `docs:`, etc.)

**Before submitting:**

```bash
# Frontend tests
npm --prefix client test

# Build check
npm --prefix client run build

# Python tests with simulated providers
uv run --locked python -m unittest discover -s tests -v

# No secrets in commits
git diff --cached | grep -i "api_key\|password\|secret"
```

### Areas for Contribution

**Infrastructure:**
- [ ] Define an operational retention policy for expired sessions and orphaned checkpoints
- [ ] Add per-day labels to itinerary traces in LangSmith

**Testing:**
- [ ] Expand coverage of ambiguous travel requests
- [ ] Expand the optional Playwright tests to mobile layouts
- [ ] Load testing the SSE streaming endpoint

**Enhancements:**
- [ ] Multi-city / multi-leg trip support
- [ ] Budget tracking and alerts
- [ ] Collaborative trip planning
- [ ] Mobile app (React Native)
- [ ] Streaming token-level LLM output (within each agent)
- [ ] Deployment guides for AWS / GCP / Fly.io

## 🎉 Acknowledgements <a name = "acknowledgement"></a>

**AI & LLM:**
- [Groq](https://groq.com/) — blazing-fast LLM inference
- [LangChain](https://python.langchain.com/) — LLM application framework
- [LangGraph](https://github.com/langchain-ai/langgraph) — multi-agent orchestration

**Data Providers:**
- [SerpApi](https://serpapi.com/) — Google Flights, Google Hotels and visa research
- [Tavily](https://tavily.com/) — hotel search fallback
- [OpenWeather](https://openweathermap.org/) — weather forecasts
- [AviationStack](https://aviationstack.com/) — optional aviation data tools

**Infrastructure:**
- [Model Context Protocol](https://modelcontextprotocol.io/) — standardized LLM-tool integration
- [FastMCP v2](https://gofastmcp.com/v2/servers/server) — local Weather server
- [LangChain MCP Adapters](https://github.com/langchain-ai/langchain-mcp-adapters) — tool discovery, sessions and invocation
- [PostgreSQL](https://www.postgresql.org/) — reliable persistence (checkpoints + trips)
- [Docker](https://www.docker.com/) — containerization

**Frontend:**
- [React 19](https://react.dev/) — UI library
- [Vite](https://vite.dev/) — build tool
- [Vanilla CSS](https://developer.mozilla.org/en-US/docs/Web/CSS) — custom design system with glassmorphism, aurora blobs, dark/light mode
- [React Markdown](https://github.com/remarkjs/react-markdown) — markdown rendering

**Hosting & Deployment:**
- [Vercel](https://vercel.com/) — frontend hosting
- [Render](https://render.com/) — backend hosting
- [Neon](https://neon.tech/) — serverless PostgreSQL

---

<div align="center">

**TravelBrain AI** — Making travel planning conversational

Licensed under [GNU General Public License v3.0](LICENSE)

[Report Bug](https://github.com/Mohit-5272/Travel-Brain/issues) · [Request Feature](https://github.com/Mohit-5272/Travel-Brain/issues)

</div>
