-- User-defined monitoring areas: a monitoring window per AOI, automatic setup of the
-- exposure layers, back-fill of past passes, queue priority, automatic alert drafting and
-- a worker heartbeat. Idempotent: safe to run on an existing database.

ALTER TABLE aois ADD COLUMN IF NOT EXISTS monitor_start date;
ALTER TABLE aois ADD COLUMN IF NOT EXISTS monitor_end   date;          -- NULL = open-ended
ALTER TABLE aois ADD COLUMN IF NOT EXISTS setup_status  text NOT NULL DEFAULT 'ready';
                                                                      -- pending | loading | ready | failed
ALTER TABLE aois ADD COLUMN IF NOT EXISTS setup_message text;
ALTER TABLE aois ADD COLUMN IF NOT EXISTS setup_progress real NOT NULL DEFAULT 1;
ALTER TABLE aois ADD COLUMN IF NOT EXISTS auto_alerts   boolean NOT NULL DEFAULT true;
ALTER TABLE aois ADD COLUMN IF NOT EXISTS backfilled_at timestamptz;   -- set once past passes were queued
ALTER TABLE aois ADD COLUMN IF NOT EXISTS last_polled_at timestamptz;
ALTER TABLE aois ADD COLUMN IF NOT EXISTS user_defined  boolean NOT NULL DEFAULT false;

-- Built-in AOIs were loaded before monitoring windows existed: monitor them from their first run.
UPDATE aois a SET monitor_start = COALESCE(
        (SELECT min(r.acquired_at)::date FROM flood_runs r WHERE r.aoi_id = a.id),
        a.created_at::date),
    backfilled_at = COALESCE(a.backfilled_at, now())
WHERE a.monitor_start IS NULL;

-- 0 = newest near-real-time pass, 1 = operator request, 2 = historical back-fill
ALTER TABLE flood_runs ADD COLUMN IF NOT EXISTS priority smallint NOT NULL DEFAULT 1;
ALTER TABLE flood_runs ADD COLUMN IF NOT EXISTS alerts_generated_at timestamptz;
UPDATE flood_runs SET alerts_generated_at = COALESCE(alerts_generated_at, finished_at, now())
WHERE status = 'succeeded' AND alerts_generated_at IS NULL;   -- existing runs: leave alerts to operators
CREATE INDEX IF NOT EXISTS flood_runs_queue_idx ON flood_runs (priority, created_at) WHERE status = 'queued';

CREATE TABLE IF NOT EXISTS worker_status (
    id        text PRIMARY KEY,           -- hostname:pid
    state     text NOT NULL,              -- idle | polling | setup | running
    detail    text,
    started_at timestamptz NOT NULL DEFAULT now(),
    heartbeat timestamptz NOT NULL DEFAULT now()
);

-- Which worker is executing a run: a run whose worker stops heartbeating is requeued.
ALTER TABLE flood_runs ADD COLUMN IF NOT EXISTS worker_id text;
