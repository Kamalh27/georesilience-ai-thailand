"""Map layers: GeoJSON for light layers, Mapbox Vector Tiles (ST_AsMVT) for building footprints."""

from __future__ import annotations

from fastapi import APIRouter, Response

from ..config import settings
from ..db import fetch_one, fetch_val

router = APIRouter(tags=["layers"])

GEOJSON = "application/geo+json"


def _fc(sql: str) -> str:
    return f"SELECT json_build_object('type', 'FeatureCollection', 'features', COALESCE(json_agg(f), '[]'::json))::text FROM ({sql}) f"


@router.get("/runs/{run_id}/flood.geojson")
async def flood_geojson(run_id: int):
    body = await fetch_val(
        _fc(f"""SELECT 'Feature' AS type, id,
                       ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom, {settings.simplify_deg}), 6)::json AS geometry,
                       json_build_object('confidence', confidence, 'mean_prob', round(mean_prob::numeric, 3),
                                         'mean_delta_db', round(mean_delta_db::numeric, 2),
                                         'area_m2', round(area_m2::numeric)) AS properties
                FROM flood_polygons WHERE run_id = %s"""),
        (run_id,),
    )
    return Response(body, media_type=GEOJSON)


@router.get("/runs/{run_id}/risk/districts.geojson")
async def risk_districts(run_id: int):
    body = await fetch_val(
        _fc("""SELECT 'Feature' AS type, u.id,
                      ST_AsGeoJSON(ST_SimplifyPreserveTopology(u.geom, 0.0005), 5)::json AS geometry,
                      json_build_object('name', u.name, 'name_th', u.name_th, 'risk', round(ra.risk::numeric, 3),
                                        'risk_class', ra.risk_class, 'rank', ra.rank,
                                        'hazard', round(ra.hazard::numeric, 3), 'exposure', round(ra.exposure::numeric, 3),
                                        'vulnerability', round(ra.vulnerability::numeric, 3),
                                        'population_affected', round(i.population_affected::numeric),
                                        'buildings_affected', i.buildings_affected,
                                        'flooded_km2', round(i.flooded_km2::numeric, 2)) AS properties
               FROM risk_admin ra JOIN admin_units u ON u.id = ra.admin_id
               LEFT JOIN impact_admin i ON i.run_id = ra.run_id AND i.admin_id = ra.admin_id
               WHERE ra.run_id = %s"""),
        (run_id,),
    )
    return Response(body, media_type=GEOJSON)


@router.get("/runs/{run_id}/risk/cells.geojson")
async def risk_cells(run_id: int, min_risk: float = 0.05):
    body = await fetch_val(
        _fc("""SELECT 'Feature' AS type, cell_id AS id, ST_AsGeoJSON(geom, 5)::json AS geometry,
                      json_build_object('risk', round(risk::numeric, 3), 'risk_class', risk_class,
                                        'hazard', round(hazard::numeric, 3), 'exposure', round(exposure::numeric, 3),
                                        'vulnerability', round(vulnerability::numeric, 3),
                                        'population', round(population::numeric), 'buildings', buildings) AS properties
               FROM risk_cells WHERE run_id = %s AND risk >= %s"""),
        (run_id, min_risk),
    )
    return Response(body, media_type=GEOJSON)


@router.get("/runs/{run_id}/facilities.geojson")
async def facilities(run_id: int):
    body = await fetch_val(
        _fc("""SELECT 'Feature' AS type, x.id, ST_AsGeoJSON(x.geom, 6)::json AS geometry,
                      json_build_object('name', x.name, 'category', x.category, 'subtype', x.subtype,
                                        'affected', EXISTS (SELECT 1 FROM flood_polygons f WHERE f.run_id = r.id
                                                            AND f.confidence <> 'urban'
                                                            AND ST_DWithin(x.geom::geography, f.geom::geography, 25))
                      ) AS properties
               FROM flood_runs r JOIN aois a ON a.id = r.aoi_id
               JOIN facilities x ON ST_Intersects(x.geom, a.geom)
               WHERE r.id = %s AND x.category IN ('health', 'education', 'emergency')"""),
        (run_id,),
    )
    return Response(body, media_type=GEOJSON)


@router.get("/tiles/buildings/{z}/{x}/{y}.pbf")
async def building_tiles(z: int, x: int, y: int, run: int | None = None):
    """Vector tiles of building footprints with an ``affected`` flag for the selected run."""
    if z < 12:
        return Response(b"", media_type="application/vnd.mapbox-vector-tile")
    row = await fetch_one(
        """WITH bounds AS (SELECT ST_TileEnvelope(%(z)s, %(x)s, %(y)s) AS env),
                mvt AS (
                  SELECT b.id,
                         ST_AsMVTGeom(ST_Transform(b.geom, 3857), bounds.env, 4096, 16, true) AS geom,
                         (ab.building_id IS NOT NULL AND ab.confidence <> 'urban') AS affected,
                         (ab.confidence = 'urban') AS urban,
                         COALESCE(ab.confidence, '') AS confidence
                  FROM buildings b
                  CROSS JOIN bounds
                  LEFT JOIN affected_buildings ab ON ab.building_id = b.id AND ab.run_id = %(run)s
                  WHERE b.geom && ST_Transform(bounds.env, 4326))
           SELECT ST_AsMVT(mvt, 'buildings', 4096, 'geom') AS tile FROM mvt""",
        {"z": z, "x": x, "y": y, "run": run},
    )
    return Response(bytes(row["tile"] or b""), media_type="application/vnd.mapbox-vector-tile",
                    headers={"Cache-Control": "public, max-age=300"})
