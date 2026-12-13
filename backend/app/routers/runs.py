from __future__ import annotations

import datetime as dt
import re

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
                  round((ST_Area(a.geom::geography) / 1e6)::numeric, 1)::float AS area_km2,
                  (SELECT max(acquired_at) FROM scenes s WHERE ST_Intersects(s.footprint, a.geom)) AS latest_scene,
                  a.monitor_start, a.monitor_end, a.auto_alerts, a.user_defined, a.setup_status, a.setup_message,
                  a.setup_progress, a.backfilled_at, a.last_polled_at, a.created_at, a.outlook_level, a.outlook_at,
                  CASE WHEN a.setup_status <> 'ready' THEN a.setup_status
                       WHEN NOT a.active THEN 'paused'
                       WHEN a.monitor_end < CURRENT_DATE THEN 'ended'
                       WHEN a.monitor_start > CURRENT_DATE THEN 'scheduled'
                       WHEN a.backfilled_at IS NULL OR q.backfill_open > 0 THEN 'backfilling'
                       ELSE 'monitoring' END AS monitor_state,
                  q.succeeded AS runs, q.succeeded, q.queued, q.running, q.failed, q.backfill_total, q.backfill_open,
                  q.last_run_id, q.last_acquired,
                  (SELECT count(*) FROM alerts al JOIN flood_runs r ON r.id = al.run_id
                    WHERE r.aoi_id = a.id AND al.status = 'draft') AS draft_alerts
           FROM aois a
           CROSS JOIN LATERAL (
               SELECT count(*) FILTER (WHERE r.status = 'succeeded') AS succeeded,
                      count(*) FILTER (WHERE r.status = 'queued') AS queued,
                      count(*) FILTER (WHERE r.status = 'running') AS running,
                      count(*) FILTER (WHERE r.status = 'failed') AS failed,
                      count(*) FILTER (WHERE r.trigger = 'backfill') AS backfill_total,
                      count(*) FILTER (WHERE r.trigger = 'backfill' AND r.status IN ('queued', 'running')) AS backfill_open,
                      (array_agg(r.id ORDER BY r.acquired_at DESC NULLS LAST) FILTER (WHERE r.status = 'succeeded'))[1]
                          AS last_run_id,
                      max(r.acquired_at) FILTER (WHERE r.status = 'succeeded') AS last_acquired
               FROM flood_runs r WHERE r.aoi_id = a.id) q
           ORDER BY a.id"""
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


# Monitoring passes carry per-pass names ("NRT 2026-11-24 sentinel-1d"); anything else names an event.
MONITOR_NAME = re.compile(r"^(NRT|Back-fill|Manual check)\b", re.I)
EPISODE_GAP = dt.timedelta(days=30)


def _event_key(name: str | None) -> str | None:
    return None if not name or MONITOR_NAME.match(name) else name.strip()


def same_event(rows: list[dict], run_id: int) -> list[dict]:
    """The passes of the selected run's flood event, oldest first.

    Named event runs group by name. Monitoring passes group into episodes: a gap of more
    than EPISODE_GAP between consecutive passes starts a new one. One area can then hold
    floods from different years without the chart joining them into one line.
    """
    target = next((r for r in rows if r["id"] == run_id), None)
    if target is None:
        return []
    key = _event_key(target["event_name"])
    if key is not None:
        return [r for r in rows if _event_key(r["event_name"]) == key]
    episode: list[dict] = []
    for r in (r for r in rows if _event_key(r["event_name"]) is None):
        if episode and r["acquired_at"] - episode[-1]["acquired_at"] > EPISODE_GAP:
            if any(e["id"] == run_id for e in episode):
                break
            episode = []
        episode.append(r)
    return episode


@router.get("/runs/{run_id}/timeline")
async def run_timeline(run_id: int):
    """Flooded area / affected people for every pass of the selected run's event (event evolution)."""
    rows = await fetch_all(
        """SELECT r.id, r.acquired_at, r.event_name, r.is_demo,
                  (r.metrics->'impact'->>'flooded_km2')::float AS flooded_km2,
                  (r.metrics->'impact'->>'population_affected')::float AS population_affected,
                  (r.metrics->'impact'->>'buildings_affected')::int AS buildings_affected
           FROM flood_runs r
           WHERE r.aoi_id = (SELECT aoi_id FROM flood_runs WHERE id = %s) AND r.status = 'succeeded'
           ORDER BY r.acquired_at, r.id""",
        (run_id,),
    )
    return same_event(rows, run_id)
