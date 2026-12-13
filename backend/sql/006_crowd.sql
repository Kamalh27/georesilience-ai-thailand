-- Ground reports: flood observations from people (text, photos, videos) and from open sources
-- (geotagged, openly licensed photos on Wikimedia Commons). Used to check each satellite flood map
-- and, once verified and with consent, as point labels for training. Idempotent.

CREATE TABLE IF NOT EXISTS crowd_reports (
    id            serial PRIMARY KEY,
    source        text NOT NULL DEFAULT 'app',        -- app | wikimedia
    source_id     text,                               -- id at the source (e.g. Commons page id)
    source_url    text,
    author        text,                               -- attribution, open sources only (app reports are anonymous)
    licence       text NOT NULL,                      -- CC-BY-4.0 for app reports (reporter's consent) or the source's licence
    observed_at   timestamptz NOT NULL,
    submitted_at  timestamptz NOT NULL DEFAULT now(),
    geom          geometry(Point, 4326) NOT NULL,
    accuracy_m    real,                               -- reported location accuracy (browser GPS), if known
    location_source text NOT NULL DEFAULT 'map',      -- gps | map | source
    water         text NOT NULL,                      -- none | ankle | knee | waist | chest | above_head | unknown
    description   text,
    lang          text,
    admin_id      integer REFERENCES admin_units(id),  -- district the point falls in
    checks        jsonb NOT NULL DEFAULT '{}',        -- automatic credibility checks (photo GPS/time, duplicates)
    training_ok   boolean NOT NULL DEFAULT false,     -- reporter agreed to use for model training
    status        text NOT NULL DEFAULT 'pending',    -- pending | verified | rejected
    reviewed_by   text,
    reviewed_at   timestamptz,
    review_note   text,
    UNIQUE (source, source_id)
);
CREATE INDEX IF NOT EXISTS crowd_reports_geom_idx ON crowd_reports USING gist (geom);
CREATE INDEX IF NOT EXISTS crowd_reports_time_idx ON crowd_reports (observed_at);

CREATE TABLE IF NOT EXISTS crowd_media (
    id          serial PRIMARY KEY,
    report_id   integer NOT NULL REFERENCES crowd_reports(id) ON DELETE CASCADE,
    kind        text NOT NULL,                        -- image | video
    path        text,                                 -- under data/crowd/, metadata (EXIF, GPS) removed; null for remote
    thumb_path  text,
    remote_url  text,                                 -- open sources: link to the file, not copied
    remote_thumb text,
    mime        text,
    bytes       integer,
    width       integer,
    height      integer,
    duration_s  real,
    sha256      text,                                 -- of the uploaded file (exact re-uploads)
    phash       bigint,                               -- 64-bit difference hash of the image (resized re-posts)
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS crowd_media_report_idx ON crowd_media (report_id);
CREATE INDEX IF NOT EXISTS crowd_media_sha_idx ON crowd_media (sha256);

-- What each satellite map showed at a report's location (written by the worker, ml/floodml/crowd.py)
CREATE TABLE IF NOT EXISTS crowd_matches (
    report_id     integer NOT NULL REFERENCES crowd_reports(id) ON DELETE CASCADE,
    run_id        integer NOT NULL REFERENCES flood_runs(id) ON DELETE CASCADE,
    hours_from_pass real NOT NULL,                    -- report time minus pass time
    flood_class   smallint,                           -- highest class within ~30 m: 0 dry, 1 medium, 2 high, 3 urban possible; null = no data
    probability   smallint,                           -- model water probability at the point, 0-100
    delta_db      real,                               -- backscatter change at the point
    agreement     text NOT NULL,                      -- hit | urban | miss | false_alarm | correct_dry | no_data
    matched_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (report_id, run_id)
);
CREATE INDEX IF NOT EXISTS crowd_matches_run_idx ON crowd_matches (run_id);
