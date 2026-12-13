-- Flood outlook: forecast rainfall and river discharge for each area, compared with what came
-- before the area's own past flood (same model), plus bilingual forecast alerts for review.
-- Written by backend/app/services/outlook.py. Idempotent.

ALTER TABLE aois ADD COLUMN IF NOT EXISTS outlook_level text;          -- normal | watch | warning | severe
ALTER TABLE aois ADD COLUMN IF NOT EXISTS outlook_at    timestamptz;
ALTER TABLE aois ADD COLUMN IF NOT EXISTS river_cell    jsonb;         -- GloFAS cell of the area's main river

CREATE TABLE IF NOT EXISTS rain_outlooks (
    id         serial PRIMARY KEY,
    aoi_id     integer NOT NULL REFERENCES aois(id) ON DELETE CASCADE,
    issued_at  timestamptz NOT NULL DEFAULT now(),
    level      text NOT NULL,
    summary    jsonb NOT NULL,     -- windows, ratios, ensemble probability, triggers, next radar pass
    daily      jsonb NOT NULL,     -- [{date, mm, forecast}] area-mean rainfall, past 14 + next 7 days
    discharge  jsonb,              -- {cell, daily: [{date, q, q_max, forecast}], peak, reference}
    reference  jsonb               -- past flood used for comparison (run, date, rainfall, impact)
);
CREATE INDEX IF NOT EXISTS rain_outlooks_aoi_idx ON rain_outlooks (aoi_id, issued_at DESC);

-- Rainfall / discharge before a past flood, computed once per (area, run, model).
CREATE TABLE IF NOT EXISTS outlook_references (
    aoi_id      integer NOT NULL REFERENCES aois(id) ON DELETE CASCADE,
    run_id      integer NOT NULL REFERENCES flood_runs(id) ON DELETE CASCADE,
    model       text NOT NULL,
    data        jsonb NOT NULL,
    computed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (aoi_id, run_id, model)
);

CREATE TABLE IF NOT EXISTS forecast_alerts (
    id          serial PRIMARY KEY,
    aoi_id      integer NOT NULL REFERENCES aois(id) ON DELETE CASCADE,
    outlook_id  integer REFERENCES rain_outlooks(id) ON DELETE SET NULL,
    level       text NOT NULL,                  -- watch | warning | severe
    lang        text NOT NULL,                  -- th | en
    title       text NOT NULL,
    body        text NOT NULL,
    status      text NOT NULL DEFAULT 'draft',  -- draft | approved | rejected | superseded
    reviewed_by text,
    reviewed_at timestamptz,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS forecast_alerts_aoi_idx ON forecast_alerts (aoi_id, created_at DESC);
