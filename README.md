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

## 📝 Table of Contents

- [About](#about)
- [Architecture](#architecture)
- [Features](#features)
- [Getting Started](#getting_started)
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
| 0 | 🧭 **Router Agent** | Always (first) | Extracts entities (destination, origin, duration, travelers, start date), detects destination switches, selects the optimal route, persists all extracted data into shared state |
| 1 | 🛫 **Flight Agent** | Parallel | Google Flights schedules and fares via SerpApi MCP |
| 2 | 🏨 **Hotel Agent** | Parallel | Google Hotels via SerpApi MCP for dated stays, with Tavily fallback |
| 3 | Weather Agent | Parallel | Current conditions and available forecast intervals from OpenWeather |
| 4 | 🛂 **Visa Agent** | Parallel | Visa requirements, entry rules, and travel advisories via Tavily MCP |
| 5 | 🗺️ **Itinerary Agent** | Sequential (fan-in) | Day-by-day activity planning via `ThreadPoolExecutor`; supports surgical single-day editing |
| 6 | 📋 **Final Agent** | Sequential | 1 LLM call for trip summary; pure-Python budget estimation; full plan assembly |

**Key capabilities:**

- **Follow-ups** keep the question next to its answer. A weather check displays the forecast. A hotel update shows the hotels and revised budget. Select **View full trip plan** to see the complete snapshot.
- **Selective editing** preserves unrelated itinerary days. A failed or out-of-range day edit leaves the prior itinerary intact.
- **Private history** keeps the five most recently saved trips per browser session. Selecting a trip restores its saved result and conversation thread.
- **Calendar export** uses the complete itinerary even when the current reply displays a single day.
- **Streaming progress** marks skipped steps as Retained. Redis caching is disabled by default.

## 🏗️ Architecture <a name = "architecture"></a>

```text
React → Express session and ownership check → Python → LangGraph router
                                                       ├─ Selected research in parallel
                                                       ├─ Optional day edit or rebuild
                                                       └─ One final summary and budget
React ← Save acknowledgement ← PostgreSQL snapshot ← Completed checkpoint
```

The browser first requests `GET /api/trips` to establish its session. Express creates a thread for a new trip. A follow-up requires a matching owner, database configuration and saved checkpoint. Busy, unavailable and stale threads cannot overwrite the saved plan.

Both `POST /api/travel` and `GET /api/travel/stream` accept `message` and an optional `thread_id`. The streaming route sends `progress` and `done` before confirming persistence with `trip_saved` or `trip_save_failed`. The JSON route returns `saved`. When acknowledgement is lost, **Check again** verifies the exact saved turn without submitting another plan.

The itinerary step runs only for new plans, rebuilds and edits. For a hotel-only request the typical model work is hotel extraction and a final summary. Ambiguous routing, retries and provider failures affect the count. No day generation is needed for a research-only request.

## ✨ Features <a name = "features"></a>

### User-Facing Features

- 💬 **Natural language planning** — no forms, just conversation
- 🔄 **Multi-turn follow-ups** — refine flights, hotels, weather, visa, or specific days; previous agent outputs are preserved with a **✓ Retained** badge
- 🛂 **Visa & entry requirements** — automatic search for visa type, required documents, processing time, and travel advisories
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
- ⚡ **Async concurrency within agents** — `asyncio.gather()` fetches airports+airlines or weather+forecast concurrently
- ⚡ **Itinerary parallelism** — days generated concurrently with `ThreadPoolExecutor(max_workers=5)`
- 🧭 **Router Agent** — asks the primary Groq model to classify every request using trip context and up to four prior user messages. Invalid replies, API errors and timeouts fall back to local rules. A request for flights alone can run without an existing itinerary.
- 🗃️ **Entity persistence** — `destination`, `origin`, `duration_days`, `travelers`, `trip_start_date` persisted in PostgreSQL checkpoint and carried forward automatically to every follow-up turn
- ✂️ **Surgical day editing** — `_splice_day_into_itinerary()` regex-replaces only the targeted `## Day N` section in existing markdown; all other days untouched
- 📡 **SSE streaming** — real-time agent progress delivered via Server-Sent Events; `{ type: "progress" }` per node; `active_agents` list drives retained-vs-running UI logic
- 💾 **Persistent state** — LangGraph checkpointer saves full `TravelState` to PostgreSQL per `thread_id`
- **Session persistence** uses PostgreSQL for encrypted session data, owner-scoped trip snapshots and LangGraph checkpoints.
- 🐳 **Docker deployment** — multi-stage build with non-root user
- 🏥 **Health checks** — `/health` endpoint for container orchestration
- 🔄 **Graceful fallbacks** — Missing flight quotes leave the budget incomplete. Searches work without Redis.
- 🔄 **Rate-limit auto-retry** — `RateLimitedChatGroq` parses Groq's `"try again in Xs"` and sleeps exactly that long (up to 5 retries)
- 🧪 **Test coverage** — Vitest + React Testing Library for frontend components

## 🏁 Getting Started <a name = "getting_started"></a>

### Prerequisites

- **Python 3.11+**
- **Node.js 22.12+** and **npm** for the Vite client
- **[uv](https://docs.astral.sh/uv/)** — Python package manager
- **PostgreSQL** — local or cloud ([Neon](https://neon.tech/), [Render](https://render.com/), [Supabase](https://supabase.com/))
- **API keys** (all have free tiers):
  - [Groq](https://console.groq.com/) — LLM inference
  - [Tavily](https://tavily.com/) — fallback hotel search + visa search
  - [SerpApi](https://serpapi.com/google-flights-api) — Google Flights
  - [OpenWeather](https://openweathermap.org/api) — weather forecasts

### Local Installation

**1. Clone the repository**

```bash
git clone https://github.com/Mohit-5272/Travel-Brain.git
cd Travel-Brain
```

**2. Install Python dependencies**

```bash
uv sync
```

This creates a virtual environment at `.venv` and installs all packages from `pyproject.toml`.

**3. Install Node.js dependencies**

```bash
npm ci --prefix server
npm ci --prefix client --include=dev
```

**4. Configure environment variables**

Copy `.env.example` to `.env` and fill in your keys:

```bash
cp .env.example .env
```

Edit `.env`:

```dotenv
# ---- LLM ----
GROQ_API_KEY=gsk_xxxxxxxxxxxxx
GROQ_MODEL=openai/gpt-oss-20b

# ---- MCP servers ----
TAVILY_API_KEY=tvly-xxxxxxxxxxxxx
SERPAPI_API_KEY=xxxxxxxxxxxxx
OPENWEATHER_API_KEY=xxxxxxxxxxxxx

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
| `GROQ_API_KEY` | ✅ | AI model (Groq inference) | — |
| `DATABASE_URL` | Yes | PostgreSQL for sessions, saved trips and checkpoints | — |
| `SESSION_SECRET` | Required in production | Stable random secret shared by API instances | Random per development process |
| `COOKIE_SECURE` | For HTTPS | Require secure session cookies | Enabled in production |
| `TRUST_PROXY_HOPS` | For trusted proxies | Count of trusted proxy hops | Disabled |
| `TAVILY_API_KEY` | ✅ | Hotel fallback and visa search via Tavily MCP | — |
| `SERPAPI_API_KEY` | Required for structured flight and hotel quotes | Google Flights and Google Hotels via MCP | — |
| `OPENWEATHER_API_KEY` | ✅ | Weather forecasts | — |
| `GROQ_MODEL` | ❌ | LLM model identifier | `openai/gpt-oss-20b` |
| `GROQ_ITINERARY_API_KEY` | Optional | Separate server key for daily itineraries and edits. A session key takes precedence for all agents. | `GROQ_API_KEY` |
| `GROQ_ITINERARY_MODEL` | Optional | Model for itinerary generation and edits | `GROQ_MODEL` |
| `REDIS_URL` | ❌ | Cache server connection string | Disabled when unset |
| `CACHE_ENABLED` | ❌ | Opt in to Redis caching with a configured `REDIS_URL` | `false` |
| `CACHE_RECONNECT_SECONDS` | ❌ | Seconds before retrying failed Redis | `60` |
| `HOST` | ❌ | Server bind address | `127.0.0.1` |
| `NODE_PORT` or `PORT` | Optional | Express port. `NODE_PORT` takes precedence. | `5000` |
| `APP_PORT` | ❌ | Host-side port for Docker Compose | `5000` fallback, `8000` in the example |
| `LANGCHAIN_TRACING_V2` | ❌ | LangSmith tracing (optional) | — |
| `LANGCHAIN_API_KEY` | ❌ | LangSmith API key (optional) | — |

The itinerary stage uses up to five async workers with SDK retries, rate-limit retries and a final pass over failed days. Progress is reported per agent. There is no separate itinerary deadline. A dedicated key in the same Groq organization shares its rate limits. Restart the server after editing the root `.env`.

For flight quotes, include a departure city or IATA code, a destination, exact ISO dates and the number of adults. For example, try "Plan a 5-day trip from Delhi to Mumbai for 2 adults on 2027-02-15" with a future departure date. Flight searches are outbound only, even for trips with a return date. The flight budget excludes the journey home. The default cabin is economy. Ambiguous places require airport codes. The current search supports 1 to 9 adults.

Each flight search makes one SerpApi request for up to three one-way options. Prices are USD snapshots for the entire group. Times are local to each airport. Ask "Refresh flights" for a fresh search or "Use flight option 2" to change the selected fare. The app does not book flights or track live delays.

A dated hotel search uses the same SerpApi key. A four-day trip means three nights. Include an adult count and, for children, their ages (for example, ?2 adults and 2 children aged 6 and 9?). Complete requests use Google Hotels without a Groq extraction call. Incomplete or unavailable searches fall back to Tavily once. Web rates are estimates. Ask ?Use hotel option 2? to select a listed rate or ?Find cheaper hotels? to search by lowest price.

**5. Setup PostgreSQL database**

Point `DATABASE_URL` at a PostgreSQL database. For a local instance without TLS use `?sslmode=disable`. On a fresh database the application role needs permission to create tables.

**Existing installations** must follow the [database rollout guide](server/db/README.md) before starting against a legacy table. Pause writes and make a backup first. The migration archives old records that have no verified owner. They are never assigned to the first visitor. A migrated installation can start normally.

**6. Build the frontend**

```bash
cd client
npm run build
cd ..
```

This creates an optimized production build in `client/dist`.

**7. Start the server**

```bash
cd server
npm start
```

The Express server will:
- Serve the React build from `client/dist`
- Listen on `http://127.0.0.1:5000`
- Spawn Python agents via `uv run python run_agent.py` for each request
- Verify the owned trips and session schema before accepting requests

**8. Access the application**

Open **http://127.0.0.1:5000** in your browser.

> **Development mode**: open **http://localhost:5173** instead (Vite dev server with HMR). API calls and SSE streams are proxied from Vite to Express on port 5000 automatically.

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

## 🚀 Deployment <a name = "deployment"></a>

### Vercel frontend and Render backend

1. **Render** — Build the root `Dockerfile` as a web service. Leave `NODE_PORT` unset so the application and container health check use the platform's `PORT`. Use `/health` as the probe. Supply the server configuration below and the provider keys from the [installation section](#getting_started) through the hosting environment.
2. **HTTPS sessions** — Set `COOKIE_SECURE=true`. When TLS terminates at a trusted proxy, set `TRUST_PROXY_HOPS` to the verified proxy depth and restrict direct access to the backend. Check that the browser receives and sends the same `travelbrain_session` cookie on successive requests.
3. **Vercel** — Use the repository root as the project root. Select Node.js 22 and let [vercel.json](vercel.json) control installation, building and output. Check that **both** rewrites point to the intended backend. The checked-in origin is `https://travelbrain-api.onrender.com`. Change both destinations together if your service uses another hostname.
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

   Type your request in the chat input:

   ```
   Plan a 7-day trip to Tokyo from New York in March for 2 people, mid-range budget
   ```

   Or click a suggestion card on the home screen.

2. **Watch the 7 agents work**

   You'll see real-time progress as each agent runs:
   - 🧭 Router Agent: Extracting entities and selecting route
   - 🛫 Flight Agent: Finding airports and airlines
   - 🏨 Hotel Agent: Searching accommodations
   - 🌤️ Weather Agent: Fetching forecasts
   - 🛂 Visa Agent: Checking entry requirements
   - 🗺️ Itinerary Agent: Planning daily activities
   - 📋 Final Agent: Assembling the complete plan

3. **Review your plan**

The full result card contains these sections
   - **Plan**: Executive summary with budget breakdown
   - **Flights**: Airports, airlines, estimated costs
   - **Hotels**: Accommodation recommendations with links
- **Weather** with current conditions and available forecast data
   - **Visa**: Entry requirements, visa type, advisories
   - **Itinerary**: Day-by-day activity schedule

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
| Find cheaper hotels and update day 2 | Hotels | Only day 2 |
| Rebuild the itinerary | Reuse prior research | All days |
| Switch to Tokyo or change the trip length | All four providers | All days |
| Summarize this trip | None | No changes |

The router runs first and the final agent assembles the plan once. **Retained** identifies skipped steps. Every successful follow-up updates the same history card.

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
2. Fill in your departure city, destination, flight departure date, duration, adult count and total group budget in USD.
3. Add preferences such as “Start after 10 am, keep afternoons free and suggest vegetarian restaurants” in **Additional details**.
4. Choose **Use this prompt** to copy the preview into the chat box. Review or edit it before sending. The router, itinerary planner and summary model receive your request, including those preferences.

The four example cards send their prompts immediately. Each uses a future departure date, a specific route and a group budget. Bali flights use Denpasar (DPS), and the Europe rail example searches for the outbound flight to Amsterdam only.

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
│   ├── mcp_servers/         # config.py, local.py, remote.py, weather_server.py
│   ├── clients/             # llm.py (RateLimitedChatGroq), checkpointer.py, cache.py
│   ├── config/              # settings.py, session.py (ContextVar credentials)
│   └── utils/               # async_utils.py
├── .env.example             # Environment template
├── docker-compose.yml       # Docker orchestration
├── Dockerfile               # Multi-stage Python + Node build
├── pyproject.toml           # Python dependencies (uv)
├── vercel.json              # Vercel deployment config
├── run_agent.py             # stdin/stdout agent bridge (spawned by Node)
└── check_config.py          # Key/DB validation helper (spawned by Node)
```

### Running in Development Mode

After installing the Python, server and client dependencies, run these commands from the repository root.

```bash
npm ci --include=dev
npm run dev
```

On subsequent runs, use just `npm run dev`. This starts Express with nodemon and Vite with hot reload. Press Ctrl+C to stop both. To run one service separately, use `npm run dev --prefix server` or `npm run dev --prefix client`.

Open `http://localhost:5173`. API requests and SSE streams are automatically proxied to Express on port **5000** via `vite.config.js`. SSE proxy buffering is disabled so streaming events arrive in real time.

### Testing

Run from the repository root after installing both npm projects and running `uv sync`. Set `PHASE2_TEST_URL` to an isolated loopback PostgreSQL instance with database and schema creation privileges. Disable tracing. Database suites skip when this variable is absent.

```sh
npm --prefix client test
npm --prefix client run build
node --test server/test/trips.test.js server/test/travel.test.js
uv run python -m unittest discover -s tests -v
```

The HTTP scenario uses synthetic Paris and Tokyo trips, real Python workers and PostgreSQL, and deterministic provider responses. It checks session separation, checkpoint restoration, one saved update, unchanged itinerary days and a weather follow-up. See [the verification and rollback steps](server/db/README.md).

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
→ Run `uv sync` from the project root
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

The visa agent uses Tavily search. If results are empty:

1. Check `TAVILY_API_KEY` is set correctly
2. Verify Tavily free-tier quota hasn't been exhausted (1000 searches/month)

If origin/destination aren't extracted, the visa query defaults to generic terms. Mention both cities explicitly: *"Plan a trip from London to Japan"*.
</details>

<details>
<summary><b>Flight/hotel data missing</b></summary>

For missing flights, check `SERPAPI_API_KEY`, available searches, departure and arrival airport codes, dates and passenger count.

**Tavily free tier**: 1000 searches/month.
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

Inspect disk use with `docker system df`. Keep database volumes and backups intact. For an interpreter error, confirm both the Python builder and runtime inherit `python-base` and use `/usr/bin/python3.11`. Verify the lockfile with `npm ci --prefix client --include=dev` before rebuilding.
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
uv sync
npm ci --prefix server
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

# Manual Python test
uv run python -m src.graph.runner

# No secrets in commits
git diff --cached | grep -i "api_key\|password\|secret"
```

### Areas for Contribution

**Infrastructure:**
- [ ] Define an operational retention policy for expired sessions and orphaned checkpoints
- [ ] LangSmith / Langfuse tracing integration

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
- [Tavily](https://tavily.com/) — AI-optimized search API (hotels + visa)
- [SerpApi](https://serpapi.com/google-flights-api) — Google Flights
- [OpenWeather](https://openweathermap.org/) — weather forecasts

**Infrastructure:**
- [Model Context Protocol](https://modelcontextprotocol.io/) — standardized LLM-tool integration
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
