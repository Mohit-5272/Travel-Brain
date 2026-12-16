# Private trip history rollout

A browser session owns up to five saved plans. Tabs in the same browser profile share the cookie. Clearing it or letting the 12-hour idle period expire ends access. A fresh session cannot reclaim the old history. Deleting or pruning a sidebar record removes permission to resume that thread. LangGraph checkpoints have a separate retention lifecycle.

## Configuration

- Set a stable random `SESSION_SECRET` on every API instance. Production startup requires it. Rotation invalidates the session cookies. The PostgreSQL session store encrypts the payload, including credential overrides. Cookie metadata remains visible to the database.
- Use `DATABASE_URL` for the shared session store and trip history. An optional session database override applies to checkpoints. Changing the effective connection string prevents resuming a trip until the original configuration is restored.
- Use `COOKIE_SECURE=true` for HTTPS. Set `TRUST_PROXY_HOPS` only when the network restricts inbound traffic to a known proxy chain that overwrites forwarding headers. Local HTTP Compose defaults to insecure cookies. For cross-site cookies configure `COOKIE_SAMESITE=none` with HTTPS.

## Existing database

1. Schedule downtime, stop every old API writer and take a restorable database backup. Verify the configured target and record the count of rows in `public.trips`. Use a migration role with schema creation privileges.
2. From the repository root install server dependencies with `npm ci --prefix server`. Run `node server/db/trips.js --migrate` once against the intended database. This command reads the root environment file. Never run it against a shared database during active writes.
3. The migration copies legacy rows into `travelbrain_archive.trips_backup`, moves the original table into that schema and creates empty owned history. Compare counts on both archived tables against the recorded count. The schema denies public access. Keep its ownership separate from the runtime role and restrict backups to authorized operators.
4. Grant the runtime role usage on the public schema and select, insert, update and delete rights on `public.trips` and `public.travel_sessions`. Retain the existing LangGraph permissions. Start only the new API. A fresh database initializes on startup with a role allowed to create tables. An unmigrated legacy table prevents startup. Verify the session cookie through the deployed proxy, open two private browser profiles and check isolation before restoring traffic.
5. If verification fails, stop traffic, preserve any new writes and repair in staging. The migration runs in one transaction. A failure before commit rolls back its changes. Never expose the archived rows through shared history.

## Isolated verification

Set `PHASE2_TEST_URL` to a disposable loopback PostgreSQL database with permission to create databases and schemas. Keep tracing disabled. The tests skip database checks when this variable is absent.

- `node --test server/test/trips.test.js` creates and removes its own database. It exercises real Express routes and sessions with a simulated planner.
- `python -m unittest discover -s tests` uses a temporary schema, a real LangGraph PostgresSaver and a deterministic graph.
- `npm --prefix client test -- src/App.test.jsx` verifies client behavior using simulated HTTP responses and EventSource.
