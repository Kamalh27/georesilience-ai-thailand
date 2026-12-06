from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..db import fetch_all, fetch_one

router = APIRouter(tags=["runs"])

RUN_COLS = """
    r.id, r.event_name, r.trigger, r.post_date, r.post_scene_id, r.pre_scene_ids, r.acquired_at, r.model,
    r.status, r.progress, r.message, r.metrics, r.bbox, r.products, r.is_demo, r.created_at,
    r.started_at, r.finished_at, a.slug AS aoi_slug, a.name AS aoi_name, a.name_th AS aoi_name_th,
    s.platform, s.collection, s.orbit_state, s.relative_orbit
"""


@router.get("/aois")
async def list_aois():
    return await fetch_all(
        """SELECT a.id, a.slug, a.name, a.name_th, a.description, a.active,
                  ST_AsGeoJSON(a.geom)::json AS geometry,
                  ARRAY[ST_XMin(a.geom), ST_YMin(a.geom), ST_XMax(a.geom), ST_YMax(a.geom)] AS bbox,
                  (SELECT max(acquired_at) FROM scenes s WHERE ST_Intersects(s.footprint, a.geom)) AS latest_scene,
                  (SELECT count(*) FROM flood_runs r WHERE r.aoi_id = a.id AND r.status = 'succeeded') AS runs
           FROM aois a ORDER BY a.id"""
    )


@router.get("/aois/{slug}/scenes")
async def aoi_scenes(slug: str, limit: int = 20):
    """Sentinel-1 acquisitions over the AOI discovered by the near-real-time poller."""
    return await fetch_all(
        """SELECT s.id, s.collection, s.platform, s.orbit_state, s.relative_orbit, s.acquired_at, s.discovered_at,
                  EXISTS (SELECT 1 FROM flood_runs r WHERE r.post_scene_id = s.id AND r.status = 'succeeded') AS processed
           FROM scenes s JOIN aois a ON ST_Intersects(s.footprint, a.geom)
           WHERE a.slug = %s ORDER BY s.acquired_at DESC LIMIT %s""",
        (slug, limit),
    )


@router.get("/runs")
async def list_runs(aoi: str | None = None, status: str | None = None, limit: int = 50):
    return await fetch_all(
        f"""SELECT {RUN_COLS}
            FROM flood_runs r JOIN aois a ON a.id = r.aoi_id LEFT JOIN scenes s ON s.id = r.post_scene_id
            WHERE (%(aoi)s::text IS NULL OR a.slug = %(aoi)s) AND (%(st)s::text IS NULL OR r.status = %(st)s)
            ORDER BY COALESCE(r.acquired_at, r.created_at) DESC LIMIT %(lim)s""",
        {"aoi": aoi, "st": status, "lim": limit},
    )


@router.get("/runs/{run_id}")
async def get_run(run_id: int):
    row = await fetch_one(
        f"""SELECT {RUN_COLS} FROM flood_runs r JOIN aois a ON a.id = r.aoi_id
            LEFT JOIN scenes s ON s.id = r.post_scene_id WHERE r.id = %s""",
        (run_id,),
    )
    if not row:
        raise HTTPException(404, "run not found")
    return row


class RunRequest(BaseModel):
    aoi: str = Field(..., description="AOI slug, e.g. hat-yai")
    date: dt.date | None = Field(None, description="Post-event date; newest pass up to this date is used")
    event_name: str | None = None


@router.post("/runs", status_code=202)
async def queue_run(req: RunRequest):
    """Queue a flood-mapping run; the ML worker (ml/floodml/worker.py) picks it up."""
    row = await fetch_one(
        """INSERT INTO flood_runs (aoi_id, event_name, trigger, post_date, status)
           SELECT id, %s, 'manual', %s, 'queued' FROM aois WHERE slug = %s RETURNING id, status""",
        (req.event_name, req.date, req.aoi),
    )
    if not row:
        raise HTTPException(404, f"unknown AOI {req.aoi}")
    return row


@router.get("/runs/{run_id}/impact")
async def run_impact(run_id: int):
    run = await fetch_one("SELECT metrics FROM flood_runs WHERE id = %s", (run_id,))
    if not run:
        raise HTTPException(404, "run not found")
    districts = await fetch_all(
        """SELECT u.id AS admin_id, u.name, u.name_th, p.name AS province, i.area_km2, i.flooded_km2, i.flooded_frac,
                  i.buildings_total, i.buildings_affected, i.population_total, i.population_affected,
                  i.roads_total_km, i.roads_flooded_km, i.health_total, i.health_affected, i.education_affected,
                  ra.hazard, ra.exposure, ra.vulnerability, ra.risk, ra.risk_class, ra.rank
           FROM impact_admin i
           JOIN admin_units u ON u.id = i.admin_id
           LEFT JOIN admin_units p ON p.code = u.parent_code
           LEFT JOIN risk_admin ra ON ra.run_id = i.run_id AND ra.admin_id = i.admin_id
           WHERE i.run_id = %s
           ORDER BY ra.risk DESC NULLS LAST, i.population_affected DESC""",
        (run_id,),
    )
    return {"summary": (run["metrics"] or {}).get("impact", {}), "risk": (run["metrics"] or {}).get("risk", {}),
            "districts": districts}


@router.get("/runs/{run_id}/timeline")
async def run_timeline(run_id: int):
    """Flooded area / affected people for every succeeded run of the same AOI (event evolution)."""
    return await fetch_all(
        """SELECT r.id, r.acquired_at, r.event_name, r.is_demo,
                  (r.metrics->'impact'->>'flooded_km2')::float AS flooded_km2,
                  (r.metrics->'impact'->>'population_affected')::float AS population_affected,
                  (r.metrics->'impact'->>'buildings_affected')::int AS buildings_affected
           FROM flood_runs r
           WHERE r.aoi_id = (SELECT aoi_id FROM flood_runs WHERE id = %s) AND r.status = 'succeeded'
           ORDER BY r.acquired_at""",
        (run_id,),
    )
