-- GeoResilience-AI Thailand : PostGIS schema
-- Shared contract between the FastAPI service (backend/) and the ML worker (ml/).
-- All geometries are EPSG:4326; area/length maths uses ::geography.

CREATE EXTENSION IF NOT EXISTS postgis;

-- ---------------------------------------------------------------------------
-- Reference layers
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS admin_units (
    id          serial PRIMARY KEY,
    level       smallint NOT NULL,                 -- 1 = changwat (province), 2 = amphoe (district)
    code        text UNIQUE NOT NULL,              -- geoBoundaries shapeID
    name        text NOT NULL,
    parent_code text,
    geom        geometry(MultiPolygon, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS admin_units_geom_idx ON admin_units USING gist (geom);
CREATE INDEX IF NOT EXISTS admin_units_level_idx ON admin_units (level);

-- Monitored areas of interest (near-real-time watch list)
CREATE TABLE IF NOT EXISTS aois (
    id          serial PRIMARY KEY,
    slug        text UNIQUE NOT NULL,
    name        text NOT NULL,
    name_th     text,
    description text,
    geom        geometry(Polygon, 4326) NOT NULL,
    active      boolean NOT NULL DEFAULT true,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS aois_geom_idx ON aois USING gist (geom);

-- Exposure: building footprints (Overture Maps, includes Google Open Buildings + OSM + Microsoft)
CREATE TABLE IF NOT EXISTS buildings (
    id        bigserial PRIMARY KEY,
    source_id text UNIQUE,
    source    text,
    class     text,
    geom      geometry(Polygon, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS buildings_geom_idx ON buildings USING gist (geom);

-- Exposure: road network (Overture transportation segments, OSM-derived)
CREATE TABLE IF NOT EXISTS roads (
    id        bigserial PRIMARY KEY,
    source_id text UNIQUE,
    class     text,
    name      text,
    geom      geometry(LineString, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS roads_geom_idx ON roads USING gist (geom);

-- Exposure: critical facilities (hospitals, clinics, schools, shelters...)
CREATE TABLE IF NOT EXISTS facilities (
    id        bigserial PRIMARY KEY,
    source_id text UNIQUE,
    category  text NOT NULL,          -- health | education | emergency | other
    subtype   text,
    name      text,
    geom      geometry(Point, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS facilities_geom_idx ON facilities USING gist (geom);

-- Exposure: WorldPop 2025 population counts as vector pixels, one row per populated 100 m pixel
-- (loaded by ml/floodml/context.py). Impact and risk only need pixel squares with a value, so
-- storing them as geometry keeps the postgis_raster extension (GDAL inside PostgreSQL) out of
-- the runtime path. cell = "row_col" in the national WorldPop grid, so overlapping areas share
-- pixels instead of counting people twice.
CREATE TABLE IF NOT EXISTS worldpop_px (
    cell text PRIMARY KEY,
    pop  real NOT NULL,
    geom geometry(Polygon, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS worldpop_px_geom_idx ON worldpop_px USING gist (geom);

-- ---------------------------------------------------------------------------
-- Satellite scenes and pipeline runs
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS scenes (
    id            text PRIMARY KEY,               -- STAC item id
    collection    text NOT NULL,
    platform      text,
    orbit_state   text,
    relative_orbit integer,
    acquired_at   timestamptz NOT NULL,
    footprint     geometry(Geometry, 4326),
    discovered_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS scenes_acq_idx ON scenes (acquired_at DESC);
CREATE INDEX IF NOT EXISTS scenes_fp_idx ON scenes USING gist (footprint);

-- A flood-mapping run = one post-event acquisition over one AOI.
-- status: queued -> running -> succeeded | failed.  Doubles as the worker job queue.
CREATE TABLE IF NOT EXISTS flood_runs (
    id            serial PRIMARY KEY,
    aoi_id        integer NOT NULL REFERENCES aois(id) ON DELETE CASCADE,
    event_name    text,
    trigger       text NOT NULL DEFAULT 'manual',   -- manual | nrt | backfill | event
    post_date     date,                             -- requested post-event date (search window end)
    post_scene_id text REFERENCES scenes(id),
    pre_scene_ids text[],
    acquired_at   timestamptz,
    model         text,                             -- e.g. olmoearth-v1_1-nano+embunet
    status        text NOT NULL DEFAULT 'queued',
    progress      real NOT NULL DEFAULT 0,
    message       text,
    metrics       jsonb NOT NULL DEFAULT '{}'::jsonb, -- XAI / QA metrics
    bbox          double precision[],               -- [minx,miny,maxx,maxy] of products
    products      jsonb NOT NULL DEFAULT '{}'::jsonb, -- {"probability_png": "...", "sar_png": ...}
    is_demo       boolean NOT NULL DEFAULT false,
    created_at    timestamptz NOT NULL DEFAULT now(),
    started_at    timestamptz,
    finished_at   timestamptz
);
CREATE INDEX IF NOT EXISTS flood_runs_status_idx ON flood_runs (status, created_at);
CREATE INDEX IF NOT EXISTS flood_runs_aoi_idx ON flood_runs (aoi_id, acquired_at DESC);

-- Vectorised flood extent (after physics/XAI gating)
CREATE TABLE IF NOT EXISTS flood_polygons (
    id          bigserial PRIMARY KEY,
    run_id      integer NOT NULL REFERENCES flood_runs(id) ON DELETE CASCADE,
    confidence  text NOT NULL,          -- high | medium
    mean_prob   real,
    mean_delta_db real,                 -- mean backscatter change (post - pre), dB
    area_m2     double precision,
    geom        geometry(MultiPolygon, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS flood_polygons_geom_idx ON flood_polygons USING gist (geom);
CREATE INDEX IF NOT EXISTS flood_polygons_run_idx ON flood_polygons (run_id);

-- ---------------------------------------------------------------------------
-- Impact & risk products (filled by SQL functions in 002_functions.sql)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS affected_buildings (
    run_id      integer NOT NULL REFERENCES flood_runs(id) ON DELETE CASCADE,
    building_id bigint  NOT NULL REFERENCES buildings(id) ON DELETE CASCADE,
    confidence  text,
    PRIMARY KEY (run_id, building_id)
);

CREATE TABLE IF NOT EXISTS impact_admin (
    run_id              integer NOT NULL REFERENCES flood_runs(id) ON DELETE CASCADE,
    admin_id            integer NOT NULL REFERENCES admin_units(id) ON DELETE CASCADE,
    area_km2            double precision,  -- part of the unit inside the AOI
    flooded_km2         double precision,
    flooded_frac        double precision,
    buildings_total     integer,
    buildings_affected  integer,
    population_total    double precision,
    population_affected double precision,
    roads_total_km      double precision,
    roads_flooded_km    double precision,
    health_total        integer,
    health_affected     integer,
    education_affected  integer,
    PRIMARY KEY (run_id, admin_id)
);

-- Risk on a 1 km hexagon grid and per district.
-- risk = (H^wh * E^we * V^wv), INFORM-style geometric aggregation of 0..1 indicators.
CREATE TABLE IF NOT EXISTS risk_cells (
    run_id      integer NOT NULL REFERENCES flood_runs(id) ON DELETE CASCADE,
    cell_id     text NOT NULL,
    hazard      real,
    exposure    real,
    vulnerability real,
    risk        real,
    risk_class  text,
    population  real,
    buildings   integer,
    geom        geometry(Polygon, 4326) NOT NULL,
    PRIMARY KEY (run_id, cell_id)
);
CREATE INDEX IF NOT EXISTS risk_cells_geom_idx ON risk_cells USING gist (geom);

CREATE TABLE IF NOT EXISTS risk_admin (
    run_id      integer NOT NULL REFERENCES flood_runs(id) ON DELETE CASCADE,
    admin_id    integer NOT NULL REFERENCES admin_units(id) ON DELETE CASCADE,
    hazard      real,
    exposure    real,
    vulnerability real,
    risk        real,
    risk_class  text,
    rank        integer,
    PRIMARY KEY (run_id, admin_id)
);

-- ---------------------------------------------------------------------------
-- Human-in-the-loop alerts
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS alerts (
    id          serial PRIMARY KEY,
    run_id      integer NOT NULL REFERENCES flood_runs(id) ON DELETE CASCADE,
    admin_id    integer REFERENCES admin_units(id) ON DELETE SET NULL,
    level       text NOT NULL,           -- watch | warning | emergency
    lang        text NOT NULL,           -- th | en
    title       text NOT NULL,
    body        text NOT NULL,
    status      text NOT NULL DEFAULT 'draft',   -- draft | approved | rejected
    reviewed_by text,
    reviewed_at timestamptz,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS alerts_run_idx ON alerts (run_id);
