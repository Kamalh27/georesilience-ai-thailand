-- GeoResilience-AI Thailand : impact & risk analytics, executed inside PostGIS.
--
--   SELECT compute_impact(run_id);          -- affected buildings, impact per district
--   SELECT compute_risk(run_id);            -- 500 m hexagon risk grid + district risk
--
-- Everything is set-based: exposure layers are reduced once per run to indexed points
-- (building centroids, road midpoints, WorldPop pixel centres) and flood geometry is
-- subdivided, so a 40 x 40 km AOI with ~300k buildings computes in seconds.
-- Projected maths uses UTM 47N (EPSG:32647); areas/lengths use ::geography.

DROP FUNCTION IF EXISTS worldpop_sum(geometry);

-- Population inside a polygon (100 m WorldPop pixels weighted by covered area). Utility for ad-hoc queries.
CREATE OR REPLACE FUNCTION worldpop_sum(g geometry)
RETURNS double precision
LANGUAGE sql STABLE PARALLEL SAFE AS $$
    WITH px AS (
        SELECT (ST_PixelAsPolygons(ST_Clip(w.rast, 1, g, true), 1, true)).*
        FROM worldpop w
        WHERE ST_Intersects(w.rast, g)
    )
    SELECT COALESCE(SUM(
        CASE WHEN val IS NULL OR val < 0 THEN 0
             WHEN ST_CoveredBy(px.geom, g) THEN val
             ELSE val * ST_Area(ST_Intersection(px.geom, g)) / NULLIF(ST_Area(px.geom), 0)
        END), 0)
    FROM px;
$$;


-- Session temp tables shared by compute_impact / compute_risk.
CREATE OR REPLACE FUNCTION _prep_run(p_run integer)
RETURNS geometry
LANGUAGE plpgsql AS $$
DECLARE
    v_aoi geometry;
    v_buf geometry;
BEGIN
    PERFORM set_config('client_min_messages', 'warning', true);
    SELECT a.geom INTO v_aoi FROM flood_runs r JOIN aois a ON a.id = r.aoi_id WHERE r.id = p_run;
    IF v_aoi IS NULL THEN
        RAISE EXCEPTION 'run % not found', p_run;
    END IF;
    v_buf := ST_Expand(v_aoi, 0.01);

    DROP TABLE IF EXISTS _flood, _urban, _px, _pxf, _b, _rd, _rf, _fac, _units, _units_sub;

    -- open-water flood (high / medium confidence), subdivided for index-friendly joins
    CREATE TEMP TABLE _flood AS
        SELECT confidence, ST_Subdivide(geom, 128) AS geom FROM flood_polygons
        WHERE run_id = p_run AND confidence <> 'urban';
    CREATE INDEX ON _flood USING gist (geom);
    -- possible urban flooding (double-bounce), reported separately as low confidence
    CREATE TEMP TABLE _urban AS
        SELECT ST_Subdivide(geom, 128) AS geom FROM flood_polygons WHERE run_id = p_run AND confidence = 'urban';
    CREATE INDEX ON _urban USING gist (geom);

    -- WorldPop pixels (polygon + centre)
    CREATE TEMP TABLE _px AS
        SELECT p.val, p.geom, ST_Centroid(p.geom) AS pt
        FROM (SELECT (ST_PixelAsPolygons(ST_Clip(w.rast, 1, v_buf, true), 1, true)).*
              FROM worldpop w WHERE ST_Intersects(w.rast, v_buf)) p
        WHERE p.val > 0;
    CREATE INDEX ON _px USING gist (geom);
    CREATE INDEX ON _px USING gist (pt);

    -- people inside the flood: pixel value x covered fraction, located at the covered part
    CREATE TEMP TABLE _pxf AS
        SELECT CASE WHEN ST_CoveredBy(px.geom, f.geom) THEN px.val
                    ELSE px.val * ST_Area(ST_Intersection(px.geom, f.geom)) / ST_Area(px.geom) END AS pop,
               CASE WHEN ST_CoveredBy(px.geom, f.geom) THEN px.pt
                    ELSE ST_PointOnSurface(ST_Intersection(px.geom, f.geom)) END AS pt
        FROM _px px JOIN _flood f ON ST_Intersects(px.geom, f.geom);
    DELETE FROM _pxf WHERE pt IS NULL OR ST_IsEmpty(pt);
    CREATE INDEX ON _pxf USING gist (pt);

    CREATE TEMP TABLE _b AS
        SELECT b.id, ST_PointOnSurface(b.geom) AS pt FROM buildings b WHERE b.geom && v_buf;
    CREATE INDEX ON _b USING gist (pt);
    CREATE INDEX ON _b (id);

    CREATE TEMP TABLE _rd AS
        SELECT r.id, ST_Length(r.geom::geography) AS len_m, ST_LineInterpolatePoint(r.geom, 0.5) AS mid
        FROM roads r WHERE r.geom && v_buf;
    CREATE INDEX ON _rd USING gist (mid);

    CREATE TEMP TABLE _rf AS
        SELECT ST_Length(x.g::geography) AS len_m, ST_PointOnSurface(x.g) AS mid
        FROM (SELECT ST_CollectionExtract(ST_Intersection(r.geom, f.geom), 2) AS g
              FROM roads r JOIN _flood f ON ST_Intersects(r.geom, f.geom)) x
        WHERE NOT ST_IsEmpty(x.g);
    CREATE INDEX ON _rf USING gist (mid);

    CREATE TEMP TABLE _fac AS
        SELECT x.id, x.category, x.geom,
               EXISTS (SELECT 1 FROM _flood f WHERE ST_DWithin(x.geom::geography, f.geom::geography, 25)) AS affected
        FROM facilities x WHERE x.geom && ST_Expand(v_aoi, 0.2);
    CREATE INDEX ON _fac USING gist (geom);

    -- districts clipped to the AOI, plus a subdivided copy for point-in-polygon joins
    CREATE TEMP TABLE _units AS
        SELECT u.id, ST_Multi(ST_CollectionExtract(ST_Intersection(u.geom, v_aoi), 3)) AS geom
        FROM admin_units u WHERE u.level = 2 AND ST_Intersects(u.geom, v_aoi);
    DELETE FROM _units WHERE ST_IsEmpty(geom);
    CREATE TEMP TABLE _units_sub AS SELECT id, ST_Subdivide(geom, 256) AS geom FROM _units;
    CREATE INDEX ON _units_sub USING gist (geom);

    ANALYZE _flood; ANALYZE _urban; ANALYZE _px; ANALYZE _pxf; ANALYZE _b; ANALYZE _rd; ANALYZE _rf; ANALYZE _fac; ANALYZE _units_sub;
    RETURN v_aoi;
END;
$$;


CREATE OR REPLACE FUNCTION compute_impact(p_run integer)
RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
    v_summary jsonb;
BEGIN
    PERFORM _prep_run(p_run);

    -- 1. Affected building footprints (any overlap with the flood extent).
    DELETE FROM affected_buildings WHERE run_id = p_run;
    INSERT INTO affected_buildings (run_id, building_id, confidence)
    SELECT p_run, b.id, CASE WHEN bool_or(f.confidence = 'high') THEN 'high' ELSE 'medium' END
    FROM buildings b JOIN _flood f ON ST_Intersects(b.geom, f.geom)
    GROUP BY b.id;
    INSERT INTO affected_buildings (run_id, building_id, confidence)
    SELECT DISTINCT p_run, b.id, 'urban'
    FROM buildings b JOIN _urban u ON ST_Intersects(b.geom, u.geom)
    ON CONFLICT DO NOTHING;

    -- 2. District (amphoe) impact for every district touching the AOI.
    DELETE FROM impact_admin WHERE run_id = p_run;
    INSERT INTO impact_admin
    WITH
      fl AS (SELECT s.id, SUM(ST_Area(ST_Intersection(f.geom, s.geom)::geography)) AS m2
             FROM _units_sub s JOIN _flood f ON ST_Intersects(f.geom, s.geom) GROUP BY s.id),
      bt AS (SELECT s.id, count(*) AS n FROM _units_sub s JOIN _b ON ST_Intersects(s.geom, _b.pt) GROUP BY s.id),
      ba AS (SELECT s.id, count(*) AS n FROM _units_sub s JOIN _b ON ST_Intersects(s.geom, _b.pt)
             JOIN affected_buildings ab ON ab.building_id = _b.id AND ab.run_id = p_run
             WHERE ab.confidence <> 'urban' GROUP BY s.id),
      pt AS (SELECT s.id, SUM(px.val) AS v FROM _units_sub s JOIN _px px ON ST_Intersects(s.geom, px.pt) GROUP BY s.id),
      pa AS (SELECT s.id, SUM(p.pop) AS v FROM _units_sub s JOIN _pxf p ON ST_Intersects(s.geom, p.pt) GROUP BY s.id),
      rt AS (SELECT s.id, SUM(r.len_m) AS m FROM _units_sub s JOIN _rd r ON ST_Intersects(s.geom, r.mid) GROUP BY s.id),
      rf AS (SELECT s.id, SUM(r.len_m) AS m FROM _units_sub s JOIN _rf r ON ST_Intersects(s.geom, r.mid) GROUP BY s.id),
      fa AS (SELECT s.id,
                    count(*) FILTER (WHERE x.category = 'health') AS health_total,
                    count(*) FILTER (WHERE x.category = 'health' AND x.affected) AS health_aff,
                    count(*) FILTER (WHERE x.category = 'education' AND x.affected) AS edu_aff
             FROM _units_sub s JOIN _fac x ON ST_Intersects(s.geom, x.geom) GROUP BY s.id)
    SELECT p_run, u.id,
           ST_Area(u.geom::geography) / 1e6,
           COALESCE(fl.m2, 0) / 1e6,
           COALESCE(fl.m2, 0) / NULLIF(ST_Area(u.geom::geography), 0),
           COALESCE(bt.n, 0), COALESCE(ba.n, 0),
           COALESCE(pt.v, 0), COALESCE(pa.v, 0),
           COALESCE(rt.m, 0) / 1000, COALESCE(rf.m, 0) / 1000,
           COALESCE(fa.health_total, 0), COALESCE(fa.health_aff, 0), COALESCE(fa.edu_aff, 0)
    FROM _units u
    LEFT JOIN fl USING (id) LEFT JOIN bt USING (id) LEFT JOIN ba USING (id) LEFT JOIN pt USING (id)
    LEFT JOIN pa USING (id) LEFT JOIN rt USING (id) LEFT JOIN rf USING (id) LEFT JOIN fa USING (id);

    SELECT jsonb_build_object(
        'flooded_km2',          COALESCE(SUM(flooded_km2), 0),
        'buildings_affected',   COALESCE(SUM(buildings_affected), 0),
        'buildings_total',      COALESCE(SUM(buildings_total), 0),
        'population_affected',  COALESCE(SUM(population_affected), 0),
        'population_total',     COALESCE(SUM(population_total), 0),
        'roads_flooded_km',     COALESCE(SUM(roads_flooded_km), 0),
        'health_affected',      COALESCE(SUM(health_affected), 0),
        'education_affected',   COALESCE(SUM(education_affected), 0),
        'districts',            count(*) FILTER (WHERE flooded_km2 > 0.01)
    ) INTO v_summary
    FROM impact_admin WHERE run_id = p_run;

    v_summary := v_summary || jsonb_build_object('urban_possible', jsonb_build_object(
        'km2', (SELECT COALESCE(SUM(area_m2), 0) / 1e6 FROM flood_polygons WHERE run_id = p_run AND confidence = 'urban'),
        'buildings', (SELECT count(*) FROM affected_buildings WHERE run_id = p_run AND confidence = 'urban'),
        'population', (SELECT COALESCE(SUM(CASE WHEN ST_CoveredBy(px.geom, u.geom) THEN px.val
                                                ELSE px.val * ST_Area(ST_Intersection(px.geom, u.geom)) / ST_Area(px.geom) END), 0)
                       FROM _px px JOIN _urban u ON ST_Intersects(px.geom, u.geom))));

    UPDATE flood_runs SET metrics = metrics || jsonb_build_object('impact', v_summary) WHERE id = p_run;
    RETURN v_summary;
END;
$$;


-- Risk index (0..1) on a hexagon grid, INFORM-style geometric aggregation:
--   hazard        H = max(flooded share / 0.5, possible-urban-flood share (half weight), 0.6 * exp(-distance_to_flood / 750 m))
--   exposure      E = 0.6 * log1p(pop) / log1p(pop_ref) + 0.4 * log1p(bldg) / log1p(bldg_ref)
--   vulnerability V = 0.3 + 0.35 * share of roads cut + 0.35 * min(1, km to nearest dry health facility / 5)
--   risk          R = H^wh * E^we * V^wv   (default weights 0.4 / 0.4 / 0.2: V is only an access proxy,
--                                           so it modulates rather than dominates the index)
-- V is a coping-capacity / access proxy derived from the event itself; socio-economic
-- vulnerability (NSO poverty, elderly share, TPMAP) can be multiplied in when available.
CREATE OR REPLACE FUNCTION compute_risk(
    p_run integer,
    p_hex_edge_m double precision DEFAULT 500,
    p_wh double precision DEFAULT 0.4,
    p_we double precision DEFAULT 0.4,
    p_wv double precision DEFAULT 0.2)
RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
    v_aoi geometry;
    v_cell_km2 double precision := (3 * sqrt(3) / 2 * p_hex_edge_m ^ 2) / 1e6;
    v_pop_ref  double precision := 10000 * (3 * sqrt(3) / 2 * p_hex_edge_m ^ 2) / 1e6;  -- 10k people / km2
    v_bldg_ref double precision := 2500  * (3 * sqrt(3) / 2 * p_hex_edge_m ^ 2) / 1e6;  -- 2.5k bldgs / km2
    v_summary jsonb;
BEGIN
    v_aoi := _prep_run(p_run);

    DROP TABLE IF EXISTS _cells, _dryhealth;
    CREATE TEMP TABLE _cells AS
        SELECT format('%s_%s', h.i, h.j) AS cell_id, ST_Transform(h.geom, 4326) AS geom
        FROM ST_HexagonGrid(p_hex_edge_m, ST_Transform(v_aoi, 32647)) h
        WHERE ST_Intersects(h.geom, ST_Transform(v_aoi, 32647));
    CREATE INDEX ON _cells USING gist (geom);
    CREATE TEMP TABLE _dryhealth AS SELECT geom FROM _fac WHERE category = 'health' AND NOT affected;
    CREATE INDEX ON _dryhealth USING gist (geom);
    ANALYZE _cells;

    DELETE FROM risk_cells WHERE run_id = p_run;
    INSERT INTO risk_cells (run_id, cell_id, hazard, exposure, vulnerability, risk, risk_class, population, buildings, geom)
    WITH
      fl AS (SELECT c.cell_id, SUM(ST_Area(ST_Intersection(f.geom, c.geom)::geography)) AS m2
             FROM _cells c JOIN _flood f ON ST_Intersects(f.geom, c.geom) GROUP BY c.cell_id),
      fu AS (SELECT c.cell_id, SUM(ST_Area(ST_Intersection(u.geom, c.geom)::geography)) AS m2
             FROM _cells c JOIN _urban u ON ST_Intersects(u.geom, c.geom) GROUP BY c.cell_id),
      pp AS (SELECT c.cell_id, SUM(px.val) AS v FROM _cells c JOIN _px px ON ST_Intersects(c.geom, px.pt) GROUP BY c.cell_id),
      bb AS (SELECT c.cell_id, count(*) AS n FROM _cells c JOIN _b ON ST_Intersects(c.geom, _b.pt) GROUP BY c.cell_id),
      rt AS (SELECT c.cell_id, SUM(r.len_m) AS m FROM _cells c JOIN _rd r ON ST_Intersects(c.geom, r.mid) GROUP BY c.cell_id),
      rf AS (SELECT c.cell_id, SUM(r.len_m) AS m FROM _cells c JOIN _rf r ON ST_Intersects(c.geom, r.mid) GROUP BY c.cell_id),
      m AS (
        SELECT c.cell_id, c.geom,
               COALESCE(fl.m2, 0) / (v_cell_km2 * 1e6) AS flood_frac,
               COALESCE(fu.m2, 0) / (v_cell_km2 * 1e6) AS urban_frac,
               COALESCE(pp.v, 0) AS pop, COALESCE(bb.n, 0)::int AS bldg,
               COALESCE(rf.m, 0) / NULLIF(rt.m, 0) AS road_cut,
               COALESCE((SELECT ST_Distance(f.geom::geography, ST_Centroid(c.geom)::geography)
                           FROM _flood f ORDER BY f.geom <-> ST_Centroid(c.geom) LIMIT 1), 1e6) AS dist_flood,
               COALESCE((SELECT ST_Distance(d.geom::geography, ST_Centroid(c.geom)::geography)
                           FROM _dryhealth d ORDER BY d.geom <-> ST_Centroid(c.geom) LIMIT 1), 20000) AS dist_health
        FROM _cells c
        LEFT JOIN fl USING (cell_id) LEFT JOIN fu USING (cell_id) LEFT JOIN pp USING (cell_id) LEFT JOIN bb USING (cell_id)
        LEFT JOIN rt USING (cell_id) LEFT JOIN rf USING (cell_id)),
      s AS (
        SELECT cell_id, geom, pop, bldg,
               LEAST(1, GREATEST(LEAST(flood_frac, 1) / 0.5, LEAST(urban_frac, 1), 0.6 * exp(-dist_flood / 750.0))) AS h,
               LEAST(1, 0.6 * ln(1 + pop) / ln(1 + v_pop_ref) + 0.4 * ln(1 + bldg) / ln(1 + v_bldg_ref)) AS e,
               LEAST(1, 0.3 + 0.35 * LEAST(COALESCE(road_cut, 0), 1) + 0.35 * LEAST(1, dist_health / 5000.0)) AS v
        FROM m)
    SELECT p_run, cell_id, h, e, v, power(h, p_wh) * power(e, p_we) * power(v, p_wv), NULL, pop, bldg, geom
    FROM s
    WHERE s.h > 0.02 OR s.pop > 1;

    UPDATE risk_cells SET risk_class = CASE
            WHEN risk >= 0.8 THEN 'very_high' WHEN risk >= 0.6 THEN 'high'
            WHEN risk >= 0.4 THEN 'medium'    WHEN risk >= 0.2 THEN 'low' ELSE 'very_low' END
    WHERE run_id = p_run;

    -- District risk = population-weighted mean of cell indicators (cells assigned by centroid).
    DELETE FROM risk_admin WHERE run_id = p_run;
    INSERT INTO risk_admin (run_id, admin_id, hazard, exposure, vulnerability, risk)
    SELECT p_run, x.id,
           SUM(x.hazard * w) / SUM(w), SUM(x.exposure * w) / SUM(w),
           SUM(x.vulnerability * w) / SUM(w), SUM(x.risk * w) / SUM(w)
    FROM (SELECT DISTINCT ON (rc.cell_id) s.id, rc.hazard, rc.exposure, rc.vulnerability, rc.risk,
                 rc.population + 1 AS w
          FROM risk_cells rc JOIN _units_sub s ON ST_Intersects(s.geom, ST_Centroid(rc.geom))
          WHERE rc.run_id = p_run) x
    GROUP BY x.id;

    UPDATE risk_admin ra SET
        risk_class = CASE
            WHEN risk >= 0.8 THEN 'very_high' WHEN risk >= 0.6 THEN 'high'
            WHEN risk >= 0.4 THEN 'medium'    WHEN risk >= 0.2 THEN 'low' ELSE 'very_low' END,
        rank = x.rk
    FROM (SELECT admin_id, rank() OVER (ORDER BY risk DESC) AS rk FROM risk_admin WHERE run_id = p_run) x
    WHERE ra.run_id = p_run AND ra.admin_id = x.admin_id;

    SELECT jsonb_build_object(
        'cells', count(*),
        'cells_high_or_above', count(*) FILTER (WHERE risk >= 0.6),
        'population_high_or_above', COALESCE(SUM(population) FILTER (WHERE risk >= 0.6), 0),
        'weights', jsonb_build_object('hazard', p_wh, 'exposure', p_we, 'vulnerability', p_wv),
        'hex_edge_m', p_hex_edge_m)
    INTO v_summary FROM risk_cells WHERE run_id = p_run;

    UPDATE flood_runs SET metrics = metrics || jsonb_build_object('risk', v_summary) WHERE id = p_run;
    RETURN v_summary;
END;
$$;
