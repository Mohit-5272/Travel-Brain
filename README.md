<h1 align="center">TravelBrain AI</h1>

<p align="center">
  <img src="https://img.shields.io/badge/status-active-success.svg" alt="Status">
  <img src="https://img.shields.io/badge/python-3.11+-blue.svg" alt="Python">
  <img src="https://img.shields.io/badge/node-18+-green.svg" alt="Node.js">
  <img src="https://img.shields.io/badge/react-19-61dafb.svg" alt="React 19">
  <img src="https://img.shields.io/badge/langgraph-multi--agent-orange.svg" alt="LangGraph">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0-blue.svg" alt="License"></a>
</p>

---

<p align="center">
  A production-ready multi-agent AI travel planner built with LangGraph and React 19.<br>
  Describe your trip in plain English and get comprehensive plans with flights, hotels, weather, visa requirements, and day-by-day itineraries — researched in parallel by 7 specialized AI agents, with full multi-turn conversational follow-ups.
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

TravelBrain AI is a production-ready, multi-agent travel planning system that transforms the tedious process of trip research into a single conversational experience. Instead of juggling multiple browser tabs for flights, hotels, weather, visa rules, and itinerary planning, you describe your trip naturally and **7 specialized AI agents** collaborate to deliver a complete plan.

The system features a **Router Agent** that intelligently dispatches work to the right agents, **4 data agents that run in parallel** (true concurrent fan-out), and **full multi-turn follow-up support** so you can refine any part of your plan without starting over.

| # | Agent | Runs | Responsibility |
|---|-------|------|----------------|
| 0 | 🧭 **Router Agent** | Always (first) | Extracts entities (destination, origin, duration, travelers, start date), detects destination switches, selects the optimal route, persists all extracted data into shared state |
| 1 | 🛫 **Flight Agent** | Parallel | Airport identification, airline recommendations, route analysis via AviationStack MCP |
| 2 | 🏨 **Hotel Agent** | Parallel | Accommodation web search with destination anchoring via Tavily MCP |
| 3 | 🌤️ **Weather Agent** | Parallel | Current conditions + 5-day forecasts aggregated from 3-hourly data via OpenWeather MCP |
| 4 | 🛂 **Visa Agent** | Parallel | Visa requirements, entry rules, and travel advisories via Tavily MCP |
| 5 | 🗺️ **Itinerary Agent** | Sequential (fan-in) | Day-by-day activity planning via `ThreadPoolExecutor`; supports surgical single-day editing |
| 6 | 📋 **Final Agent** | Sequential | 1 LLM call for trip summary; pure-Python budget estimation; full plan assembly |

**Key capabilities:**

- ✅ **Multi-turn conversations** — refine flights, hotels, weather, visa, or specific itinerary days with natural follow-up messages; skipped agents show a **✓ Retained** badge
- ✅ **Smart routing** — Router Agent reads the last 4 message turns and detects destination switches; a hotel-only follow-up costs just 2 LLM calls instead of 8
- ✅ **Surgical day editing** — `"Change day 3"` replaces only that day's markdown; all other days are untouched
- ✅ **Visa & entry requirements** — 4th parallel agent searches visa type, documents, processing time, and travel advisories for your specific origin → destination pair
- ✅ **Saved trips sidebar** — up to 5 trips stored in PostgreSQL (UPSERT on `thread_id`); click any card to restore a plan instantly without re-running agents
- ✅ **iCal / .ics export** — download your itinerary to Apple Calendar, Google Calendar, or Outlook
- ✅ **Real-time SSE streaming** — live agent progress updates arrive in the browser as each LangGraph node completes
- ✅ **Parallel agent execution** — 4 data agents run simultaneously (saves 20–30 s vs sequential)
- ✅ **Persistent sessions** — conversations resume where you left off using PostgreSQL checkpointing (entity fields persist across turns)
- ✅ **Redis caching** — API responses cached with intelligent TTLs; gracefully degrades when Redis is unavailable
- ✅ **MCP integration** — live data via Model Context Protocol (AviationStack stdio, OpenWeather stdio, Tavily HTTP)
- ✅ **Docker-ready** — multi-stage containerized deployment with health checks
- ✅ **Rate-limit resilience** — `RateLimitedChatGroq` auto-retries on Groq 429 errors with exact backoff

## 🏗️ Architecture <a name = "architecture"></a>

TravelBrain uses a hybrid Node.js + Python architecture:

```
┌─────────────────────────────────────────────────────────────┐
│                    React 19 Frontend                         │
│      (Vite + React + Vanilla CSS + EventSource + SSE)        │
└────────────────────────┬────────────────────────────────────┘
                         │ SSE stream  /  JSON REST
┌────────────────────────▼────────────────────────────────────┐
│                 Express.js Server  (:5000)                    │
│       • Session management • CORS • Health checks            │
│       • Python child process orchestration                   │
│         (uv run python run_agent.py  via stdin/stdout)       │
│       • trips UPSERT (PostgreSQL via pg)                     │
└────────────────────────┬────────────────────────────────────┘
                         │ JSON on stdin → newline-JSON on stdout
┌────────────────────────▼────────────────────────────────────┐
│              Python LangGraph Backend (7 Agents)             │
│  ┌──────────────────────────────────────────────────────┐   │
│  │  START ──► router_agent ──► conditional fan-out       │   │
│  │                 │                                     │   │
│  │   "new_plan" ───┼──► flight_agent  ─┐                │   │
│  │                 │    hotel_agent   ─┤──► itinerary   │   │
│  │                 │    weather_agent ─┤    ──► final   │   │
│  │                 │    visa_agent    ─┘    ──► END     │   │
│  │   "hotel"    ───┼──► hotel_agent   ──► itinerary ... │   │
│  │   "flight"   ───┼──► flight_agent  ──► itinerary ... │   │
│  │   "weather"  ───┼──► weather_agent ──► itinerary ... │   │
│  │   "visa"     ───┼──► visa_agent    ──► itinerary ... │   │
│  │   "itinerary"───┼──────────────────► itinerary ...   │   │
│  │   "summary"  ───┼──────────────────────────► final   │   │
│  └──────────────────────────────────────────────────────┘   │
│                           │                                  │
│         ┌─────────────────┼──────────────────┐              │
│         ▼                 ▼                  ▼              │
│    ┌─────────┐     ┌─────────┐      ┌──────────────┐       │
│    │Aviation │     │ Tavily  │      │ OpenWeather  │        │
│    │Stack MCP│     │MCP (HTTP│      │  MCP (stdio)  │       │
│    │ (stdio) │     │ hotels  │      │  weather_     │       │
│    └─────────┘     │  +visa) │      │  server.py    │       │
│                    └─────────┘      └──────────────┘       │
└─────────────────────────────────────────────────────────────┘
                         │
            ┌────────────┴────────────┐
            ▼                         ▼
     ┌─────────────┐           ┌──────────┐
     │  PostgreSQL │           │  Redis   │
     │(Checkpointer│           │ (Cache)  │
     │ + Trips DB) │           └──────────┘
     └─────────────┘
```

**Component breakdown:**

- **Client** (`/client`): Vite-powered React 19 SPA. Key components: `AgentPanel` (7-agent live dashboard), `TripSidebar` (saved trips), `ResultCard`, `FlightResults`, `WeatherResults`, `ItineraryResults`, `TripSummary`, `TripTips`, `WorldMapBackground`, `FlightPathAnimation`. Hooks: `useTravel`, `useTheme`.
- **Server** (`/server`): Express.js v5 backend handling sessions (`express-session`), spawning Python agents via `pythonRunner.js`, and PostgreSQL trips UPSERT via `server/db/trips.js`. API routes: `/api/travel`, `/api/trips`, `/health`.
- **Python Backend** (`/src`): LangGraph StateGraph with 7 specialized agents, two local stdio MCP servers (AviationStack, OpenWeather) and one remote HTTP server (Tavily), plus Redis caching and PostgreSQL checkpointing.
- **Database**: PostgreSQL for LangGraph checkpoints (conversation state + entity field persistence across turns) and the trips sidebar table.
- **Cache**: Redis for API response caching with configurable TTLs per resource type.

**Data flow (streaming mode):**

1. User submits a travel request through the React UI
2. Browser opens a **Server-Sent Events** connection to `GET /api/travel/stream`
3. Express spawns `run_agent.py` via `uv run python` and sends JSON on stdin
4. `run_agent.py` pre-populates entity fields from the previous PostgreSQL checkpoint, then calls `graph.stream()`
5. **Router Agent** runs first — extracts entities, detects destination switches, selects route
6. LangGraph executes the conditional fan-out: for `new_plan`, **flight, hotel, weather, visa agents run in parallel**
7. Each completed node emits one JSON line on stdout → forwarded as an SSE event → live UI update
8. Itinerary agent runs after all active parallel agents finish (fan-in), generating days in parallel via `ThreadPoolExecutor`
9. Final agent makes **1 LLM call** for a trip summary; budget is computed with pure Python
10. A final `{ type: "done" }` SSE event delivers the complete plan; Node auto-saves the trip to PostgreSQL

**LLM call count:**

| Scenario | LLM calls |
|---|---|
| New 5-day plan | ~8 (1 router + 1 flight + 5 itinerary days + 1 final) |
| Follow-up: hotels only | ~2 (1 router + 1 final) |
| Follow-up: change day 3 | ~2 (1 router + 1 itinerary day) |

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
- 🧭 **Router Agent** — reads last 4 message turns + trip context for LLM-based intent classification; keyword short-circuit avoids unnecessary LLM calls; detects destination switches and clears stale state
- 🗃️ **Entity persistence** — `destination`, `origin`, `duration_days`, `travelers`, `trip_start_date` persisted in PostgreSQL checkpoint and carried forward automatically to every follow-up turn
- ✂️ **Surgical day editing** — `_splice_day_into_itinerary()` regex-replaces only the targeted `## Day N` section in existing markdown; all other days untouched
- 📡 **SSE streaming** — real-time agent progress delivered via Server-Sent Events; `{ type: "progress" }` per node; `active_agents` list drives retained-vs-running UI logic
- 💾 **Persistent state** — LangGraph checkpointer saves full `TravelState` to PostgreSQL per `thread_id`
- 🗂️ **Trips UPSERT** — `server/db/trips.js` UPSERTs on `thread_id`; prunes to 5 trips per session automatically
- 🚀 **Redis caching** — configurable TTLs per resource type (airports: 7d, hotels: 6h, visa: 6h, weather: 10m)
- 🐳 **Docker deployment** — multi-stage build with non-root user
- 🏥 **Health checks** — `/health` endpoint for container orchestration
- 🔄 **Graceful fallbacks** — AviationStack free-tier restrictions detected and handled; Redis down = transparent fallthrough to live APIs
- 🔄 **Rate-limit auto-retry** — `RateLimitedChatGroq` parses Groq's `"try again in Xs"` and sleeps exactly that long (up to 5 retries)
- 🧪 **Test coverage** — Vitest + React Testing Library for frontend components

## 🏁 Getting Started <a name = "getting_started"></a>

### Prerequisites

- **Python 3.11+**
- **Node.js 18+** and **npm**
- **[uv](https://docs.astral.sh/uv/)** — Python package manager
- **PostgreSQL** — local or cloud ([Neon](https://neon.tech/), [Render](https://render.com/), [Supabase](https://supabase.com/))
- **Redis** (optional) — for caching API responses
- **API keys** (all have free tiers):
  - [Groq](https://console.groq.com/) — LLM inference
  - [Tavily](https://tavily.com/) — hotel search + visa search
  - [AviationStack](https://aviationstack.com/) — flight data
  - [OpenWeather](https://openweathermap.org/api) — weather forecasts

### Local Installation

**1. Clone the repository**

```bash
git clone https://github.com/KalyanM45/TravelBrain-Multi-Agent-AI-Travel-Planner.git
cd TravelBrain-Multi-Agent-AI-Travel-Planner
```

**2. Install Python dependencies**

```bash
uv sync
```

This creates a virtual environment at `.venv` and installs all packages from `pyproject.toml`.

**3. Install Node.js dependencies**

```bash
# Server (Express.js backend)
cd server
npm install
cd ..

# Client (React frontend)
cd client
npm install
cd ..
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
AVIATIONSTACK_API_KEY=xxxxxxxxxxxxx
OPENWEATHER_API_KEY=xxxxxxxxxxxxx

# ---- LangGraph checkpointer + trips DB ----
DATABASE_URL=postgresql://user:password@host:5432/dbname

# ---- Redis cache (optional) ----
REDIS_URL=redis://localhost:6379/0
CACHE_ENABLED=true

# ---- Server ----
HOST=127.0.0.1
PORT=8000
```

**Environment variable reference:**

| Variable | Required | Purpose | Default |
|---|:---:|---|---|
| `GROQ_API_KEY` | ✅ | AI model (Groq inference) | — |
| `DATABASE_URL` | ✅ | PostgreSQL for checkpoints + trips table | — |
| `TAVILY_API_KEY` | ✅ | Hotel search + visa search via Tavily MCP | — |
| `AVIATIONSTACK_API_KEY` | ✅ | Flight/airport data | — |
| `OPENWEATHER_API_KEY` | ✅ | Weather forecasts | — |
| `GROQ_MODEL` | ❌ | LLM model identifier | `openai/gpt-oss-20b` |
| `REDIS_URL` | ❌ | Cache server connection string | `redis://localhost:6379/0` |
| `CACHE_ENABLED` | ❌ | Enable/disable Redis caching | `true` |
| `CACHE_RECONNECT_SECONDS` | ❌ | Seconds before retrying failed Redis | `60` |
| `HOST` | ❌ | Server bind address | `127.0.0.1` |
| `PORT` | ❌ | Express server port | `8000` |
| `APP_PORT` | ❌ | Host-side port for Docker Compose | `8000` |
| `LANGCHAIN_TRACING_V2` | ❌ | LangSmith tracing (optional) | — |
| `LANGCHAIN_API_KEY` | ❌ | LangSmith API key (optional) | — |

**Optional cache TTL overrides (seconds):**

```dotenv
# CACHE_TTL_AIRPORTS=604800   # 7 days
# CACHE_TTL_AIRLINES=604800   # 7 days
# CACHE_TTL_HOTELS=21600      # 6 hours
# CACHE_TTL_VISA=21600        # 6 hours
# CACHE_TTL_FORECAST=3600     # 1 hour
# CACHE_TTL_WEATHER=600       # 10 minutes
```

**5. Setup PostgreSQL database**

Create a database for LangGraph checkpoints and the trips table. If using local PostgreSQL:

```bash
psql -U postgres
CREATE DATABASE travelbrain;
CREATE USER travelbrain WITH PASSWORD 'your_password';
GRANT ALL PRIVILEGES ON DATABASE travelbrain TO travelbrain;
\q
```

Then set `DATABASE_URL=postgresql://travelbrain:your_password@localhost:5432/travelbrain`

The LangGraph checkpointer and trips table are both created automatically on first run.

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
- Create the `trips` table in PostgreSQL on startup

**8. Access the application**

Open **http://127.0.0.1:5000** in your browser.

> **Development mode**: open **http://localhost:5173** instead (Vite dev server with HMR). API calls and SSE streams are proxied from Vite to Express on port 5000 automatically.

### Docker Installation

```bash
# Copy .env file
cp .env.example .env
# Edit .env with your API keys

# Build and start all services
docker compose up -d

# View logs
docker compose logs -f app

# Stop services
docker compose down
```

This starts:
- **app** — TravelBrain Python/Express backend (port 8000)
- **redis** — Cache server (port 6379)

For local PostgreSQL via Docker:

```bash
docker compose --profile local-db up -d
```

Then set `DATABASE_URL=postgresql://travelbrain:travelbrain@localhost:5432/travelbrain?sslmode=disable`

## 🚀 Deployment <a name = "deployment"></a>

### Vercel (Frontend) + Render (Backend)

This is the recommended production deployment strategy.

**Backend on Render:**

1. Create a new **Web Service** on [Render](https://render.com/)
2. Connect your GitHub repository
3. Configure:
   - **Environment**: Docker
   - **Health Check Path**: `/health`
4. Add environment variables (all your API keys from `.env`)
5. Deploy

Render will build the Docker image, bind to port 10000 (override with `PORT`), and provide a URL like `https://travelbrain-api.onrender.com`.

**Frontend on Vercel:**

1. Update `vercel.json` with your Render API URL:

```json
{
  "rewrites": [
    {
      "source": "/api/:path*",
      "destination": "https://your-render-app.onrender.com/api/:path*"
    }
  ]
}
```

2. Deploy:

```bash
vercel --prod
```

**Environment variables for Render:**

```
GROQ_API_KEY=gsk_xxxxxxxxxxxxx
DATABASE_URL=postgresql://user:pass@host:5432/db
TAVILY_API_KEY=tvly-xxxxxxxxxxxxx
AVIATIONSTACK_API_KEY=xxxxxxxxxxxxx
OPENWEATHER_API_KEY=xxxxxxxxxxxxx
REDIS_URL=redis://:password@redis-host:6379
PORT=10000
```

### Docker Compose (Self-Hosted)

```bash
# Production
docker compose up -d

# With local PostgreSQL
docker compose --profile local-db up -d

# Update after git pull
docker compose down
docker compose build --no-cache
docker compose up -d
```

**Nginx reverse proxy example:**

```nginx
server {
    listen 80;
    server_name travelbrain.example.com;

    location / {
        proxy_pass http://localhost:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host $host;
        proxy_cache_bypass $http_upgrade;
    }
}
```

### Redis Setup

**Option 1: Redis Cloud (recommended for production)**

1. Create a free database at [Redis Cloud](https://redis.com/try-free/)
2. Set `REDIS_URL=redis://:password@redis-12345.c123.us-east-1-1.ec2.cloud.redislabs.com:12345`

**Option 2: Local Redis**

```bash
docker run -d -p 6379:6379 redis:7-alpine
```

**Option 3: Render Key-Value Store**

Create a **Key Value** service on Render and use the **Internal URL** for `REDIS_URL`.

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

   Results are organized into tabs:
   - **Plan**: Executive summary with budget breakdown
   - **Flights**: Airports, airlines, estimated costs
   - **Hotels**: Accommodation recommendations with links
   - **Weather**: 5-day forecast with travel advice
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

After your first plan, ask follow-up questions in the same conversation — TravelBrain carries your trip context forward automatically:

```
What about more budget-friendly hotels?
```
→ Runs only the **Hotel Agent**; all other results retained.

```
Change day 3 to focus on food and markets
```
→ Runs only **Itinerary Agent** with surgical day-3 splice; days 1, 2, 4, 5+ untouched.

```
Do I need a visa from the UK?
```
→ Runs only the **Visa Agent** with your destination preserved from state.

```
What's the weather like in late March?
```
→ Runs only **Weather Agent**; city is auto-resolved from persisted state.

Skipped agents show a **✓ Retained** badge and preserve their previous output.

### Saved Trips Sidebar

- **View history**: All trips (up to 5) appear in the left sidebar
- **Resume a trip**: Click any trip card to instantly restore the full plan — no agents re-run
- **Follow-ups update the same card**: The sidebar uses UPSERT on `thread_id`, so follow-up queries refresh the existing card instead of creating a duplicate
- **Start fresh**: Click **New trip** to begin a new planning session

### Calendar Export

After generating an itinerary with a start date:

1. Click the **📅 calendar icon** in the result card toolbar
2. A `.ics` file is downloaded with Morning / Afternoon / Evening events for each day
3. Import into Apple Calendar, Google Calendar, Outlook, or any standards-compliant calendar app

### Using the Trip Builder

If you prefer structured input:

1. Click the **sliders icon** next to the chat input
2. Fill in origin, destination, travel dates, traveler count, budget level, and interests
3. Click **Write my prompt** — your request is composed automatically
4. Review and send, or edit before submitting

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
│   ├── db/                  # trips.js (PostgreSQL UPSERT, prune to 5)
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

**Terminal 1: Start Redis (optional, but recommended)**

```bash
docker run -d -p 6379:6379 redis:7-alpine
```

**Terminal 2: Start Express backend**

```bash
cd server
npm run dev  # Uses nodemon for auto-reload
```

**Terminal 3: Start Vite dev server**

```bash
cd client
npm run dev  # Hot module replacement
```

Open `http://localhost:5173`. API requests and SSE streams are automatically proxied to Express on port **5000** via `vite.config.js`. SSE proxy buffering is disabled so streaming events arrive in real time.

### Testing

**Frontend tests (Vitest + React Testing Library):**

```bash
cd client
npm test              # Run once
npm run test:watch    # Watch mode
npm run test:ui       # UI dashboard
```

**Python (manual testing):**

```bash
# Test the agent graph directly
uv run python -m src.graph.runner

# Test via stdin bridge (simulates Node.js)
echo '{"message":"Plan a trip to Paris"}' | uv run python run_agent.py

# Test a follow-up (with thread_id from a previous run)
echo '{"message":"What about cheaper hotels?","thread_id":"user_abc123"}' | uv run python run_agent.py
```

### Adding a New Agent

1. **Create agent file** in `src/agents/`:

```python
# src/agents/your_agent.py
from src.graph.state import TravelState
from langchain_core.messages import AIMessage

def your_agent(state: TravelState):
    # Your logic here
    return {
        "your_result": "...",
        "messages": [AIMessage(content="Done")],
    }
```

2. **Update state** in `src/graph/state.py`:

```python
class TravelState(TypedDict):
    # ... existing fields
    your_result: str
```

3. **Update graph** in `src/graph/graph.py` — add node and wire conditional edges:

```python
graph.add_node("your_agent", your_agent)

# Add to router's conditional dispatch:
graph.add_conditional_edges("router_agent", _route_decision, {
    # ...existing routes...
    "your_route": "your_agent",
})
graph.add_edge("your_agent", "itinerary_agent")
```

4. **Update the router** in `src/agents/router_agent.py` — add keyword matching and LLM instruction for the new route.

5. **Test**:

```bash
uv run python -m src.graph.runner
```

### Shared Graph State

All agents communicate through a single `TypedDict` that LangGraph manages:

```python
class TravelState(TypedDict):
    messages:         Annotated[list[AnyMessage], operator.add]  # append-only
    user_query:       str
    route:            str            # set by router_agent
    flight_results:   str
    hotel_results:    str
    weather_results:  str
    visa_results:     str
    itinerary:        str
    answer:           str
    llm_calls:        Annotated[int, operator.add]  # safe parallel increment

    # Persistent entity fields — extracted by router_agent, survive across turns
    destination:      str            # e.g. "Tokyo"
    origin:           str            # e.g. "New York"
    duration_days:    int            # e.g. 5
    travelers:        int            # e.g. 2
    trip_start_date:  str            # e.g. "2025-03-15"
```

The `Annotated[..., operator.add]` reducer lets parallel nodes safely write to the same field simultaneously. Entity fields persist in the PostgreSQL checkpoint across turns, enabling true multi-turn context carry-forward.

## 🤔 Troubleshooting <a name = "troubleshooting"></a>

<details>
<summary><b>Port already in use</b></summary>

If you see `EADDRINUSE: address already in use :::5000`:

```bash
# Windows
netstat -ano | findstr :5000
taskkill /PID <PID> /F

# Linux/Mac
lsof -ti:8000 | xargs kill -9
```

Or change the port in `.env`:

```dotenv
PORT=5001
```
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

Follow-up queries require the same `thread_id` to be passed on each request. The browser session stores `thread_id` automatically — this only breaks if:

- You clear `sessionStorage` between requests
- The Express session expires (default: in-memory, lost on server restart)

**Fix:** Reload the page to start a fresh session, or implement Redis-backed sessions for production persistence.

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
3. Enable Redis caching to avoid re-searching the same route: `CACHE_ENABLED=true`

If origin/destination aren't extracted, the visa query defaults to generic terms. Mention both cities explicitly: *"Plan a trip from London to Japan"*.
</details>

<details>
<summary><b>Flight/hotel data missing</b></summary>

**AviationStack free tier**: Airport/airline lookups may be blocked.
→ The flight agent detects `"function_access_restricted"` and provides generic guidance instead.

**Tavily free tier**: 1000 searches/month.
→ Enable Redis caching to minimize repeat searches.
</details>

<details>
<summary><b>Plans take too long</b></summary>

**Expected timing:**
- With cache hits: 15–30 seconds
- Cold cache (new_plan): 45–90 seconds
- Follow-up (single agent): 5–15 seconds

**If consistently > 2 minutes:**

1. **Enable Redis caching**
2. **Check Groq status** — Groq is typically fast; check https://status.groq.com
3. **Reduce trip length** — 10+ day itineraries generate more parallel LLM calls
</details>

<details>
<summary><b>Trips sidebar not saving</b></summary>

The trips table is created automatically on server startup. If trips don't appear:

1. Check the server console for `ensureTripsTable` errors
2. Verify `DATABASE_URL` is correct and the user has `CREATE TABLE` permission
3. The sidebar shows up to **5** trips — older ones are pruned automatically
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

**Error: "no space left on device"**

```bash
docker system prune -a --volumes
```

**Error: uv cannot find Python 3.11**

Ensure the base image in `Dockerfile` matches:

```dockerfile
FROM python:3.11-slim-bookworm
```
</details>

<details>
<summary><b>Redis connection refused</b></summary>

```
Error: Connection refused [Errno 61] Connection refused
```

**Fixes:**

1. **Disable caching** (temporary):
   ```dotenv
   CACHE_ENABLED=false
   ```

2. **Start Redis**:
   ```bash
   docker run -d -p 6379:6379 redis:7-alpine
   ```

3. In Docker Compose, use the service name:
   ```dotenv
   REDIS_URL=redis://redis:6379/0
   ```
</details>

<details>
<summary><b>Vercel deployment 404s</b></summary>

**Symptom**: API calls fail with CORS errors

**Fix**: Update `vercel.json` with your Render backend URL:

```json
{
  "rewrites": [
    {
      "source": "/api/:path*",
      "destination": "https://your-app.onrender.com/api/:path*"
    }
  ]
}
```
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
git clone https://github.com/your-username/TravelBrain-Multi-Agent-AI-Travel-Planner.git
cd TravelBrain-Multi-Agent-AI-Travel-Planner
```

2. **Install dependencies**

```bash
uv sync
cd server && npm install && cd ..
cd client && npm install && cd ..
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
cd client && npm test

# Build check
cd client && npm run build

# Manual Python test
uv run python -m src.graph.runner

# No secrets in commits
git diff --cached | grep -i "api_key\|password\|secret"
```

### Areas for Contribution

**Infrastructure:**
- [ ] Redis session store for production (currently in-memory)
- [ ] LangSmith / Langfuse tracing integration

**Testing:**
- [ ] Unit tests for Python agents
- [ ] E2E tests with Playwright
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
- [AviationStack](https://aviationstack.com/) — aviation data
- [OpenWeather](https://openweathermap.org/) — weather forecasts

**Infrastructure:**
- [Model Context Protocol](https://modelcontextprotocol.io/) — standardized LLM-tool integration
- [PostgreSQL](https://www.postgresql.org/) — reliable persistence (checkpoints + trips)
- [Redis](https://redis.io/) — high-performance caching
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

[Report Bug](https://github.com/KalyanM45/TravelBrain-Multi-Agent-AI-Travel-Planner/issues) · [Request Feature](https://github.com/KalyanM45/TravelBrain-Multi-Agent-AI-Travel-Planner/issues)

</div>
