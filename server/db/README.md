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

- `node --test server/test/trips.test.js server/test/travel.test.js` runs each suite against its own temporary database. The travel test runs the built-in Python bridge with synthetic providers. Install the project virtual environment with `uv sync` first.
- `python -m unittest discover -s tests` uses a temporary schema, a real LangGraph PostgresSaver and a deterministic graph.
- `npm --prefix client test -- src/App.test.jsx` verifies client behavior using simulated HTTP responses and EventSource.

### Optional browser scenario

Build the UI with `npm --prefix client run build`. Make `playwright-core` available to Node, for example via `NODE_PATH` pointing to a temporary installation's node_modules directory. Set `TRAVEL_BROWSER=msedge` for installed Edge and run `node --test server/test/travel.test.js` with the disposable URL configured. The test launches a headless browser, blocks external page requests and uses two independent cookie stores.

### Release and recovery checks

1. Confirm both profiles have separate histories and that Paris still has five days after a hotel update. Verify Tokyo stays unchanged. Repeat a weather check and inspect the focused answer.
2. Watch for `[travel] save_failed`, `resume_denied` and `unexpected_itinerary`. Denied access and failed writes are expected in the negative test cases. Redact query strings at any proxy and disable tracing for synthetic tests.
3. If routing regresses, restore the last verified session-isolated build, including the matching React build. Recheck ownership and saved data before allowing traffic. This rollback does not require reverting the ownership migration.
4. If isolation fails, block both planning endpoints and every history route at the gateway or stop the API. Preserve writes, reproduce the issue against an isolated copy and verify the fix with both profiles. Never switch back to a shared-history version.
