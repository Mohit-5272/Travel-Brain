-- Run inside a transaction with writes paused. Never infer legacy ownership.
SELECT pg_advisory_xact_lock(hashtext('travelbrain:002_owned_trips'));
DO $migration$
BEGIN
  IF to_regclass('public.trips') IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema='public' AND table_name='trips' AND column_name='owner_id'
  ) THEN
    CREATE SCHEMA IF NOT EXISTS travelbrain_archive;
    REVOKE ALL ON SCHEMA travelbrain_archive FROM PUBLIC;
    LOCK TABLE public.trips IN ACCESS EXCLUSIVE MODE;
    CREATE TABLE travelbrain_archive.trips_backup AS TABLE public.trips;
    ALTER TABLE public.trips SET SCHEMA travelbrain_archive;
    REVOKE ALL ON ALL TABLES IN SCHEMA travelbrain_archive FROM PUBLIC;
  END IF;
END $migration$;

CREATE TABLE IF NOT EXISTS public.trips (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL,
  thread_id varchar(255) NOT NULL UNIQUE,
  database_id text NOT NULL,
  checkpoint_id text NOT NULL,
  title text, destination text, query text,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  full_result jsonb NOT NULL,
  run_id uuid, run_until timestamptz
);
CREATE INDEX IF NOT EXISTS trips_owner_recent ON public.trips(owner_id, created_at DESC, id DESC);
CREATE TABLE IF NOT EXISTS public.travel_sessions (
  sid varchar PRIMARY KEY, sess json NOT NULL, expire timestamp(6) NOT NULL
);
CREATE INDEX IF NOT EXISTS travel_sessions_expiry ON public.travel_sessions(expire);
