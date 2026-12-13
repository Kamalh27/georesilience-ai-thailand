"""User-defined monitoring areas: preview, create, pause/resume, delete; worker status.

Creating an area only writes a row with ``setup_status = 'pending'``. The worker
(ml/floodml/worker.py) does the rest: loads exposure layers, back-fills past passes in the
monitoring window, then keeps polling for new passes until ``monitor_end``.
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

from ..config import settings
from ..db import fetch_all, fetch_one, fetch_val

router = APIRouter(tags=["monitoring"])

THAILAND = (97.3, 5.6, 105.7, 20.5)   # lon/lat extent accepted for new areas
MIN_KM2, MAX_KM2 = 25.0, 2500.0
MAX_BACKFILL_DAYS = 365
STAC_SEARCH = "https://planetarycomputer.microsoft.com/api/stac/v1/search"


def _today() -> dt.date:
    return dt.date.today()


class Window(BaseModel):
    bbox: tuple[float, float, float, float] = Field(..., description="[min_lon, min_lat, max_lon, max_lat]")
    monitor_start: dt.date
    monitor_end: dt.date | None = Field(None, description="Leave empty to keep monitoring")

    @field_validator("bbox")
    @classmethod
    def _bbox(cls, b):
        x0, y0, x1, y1 = b
        if not (x0 < x1 and y0 < y1):
            raise ValueError("bbox must be [min_lon, min_lat, max_lon, max_lat]")
        tx0, ty0, tx1, ty1 = THAILAND
        if x0 < tx0 or x1 > tx1 or y0 < ty0 or y1 > ty1:
            raise ValueError("the area must lie within Thailand")
        return b

    @model_validator(mode="after")
    def _window(self):
        if self.monitor_end and self.monitor_end < self.monitor_start:
            raise ValueError("monitoring end date is before the start date")
        earliest = _today() - dt.timedelta(days=MAX_BACKFILL_DAYS)
        if self.monitor_start < earliest:
            raise ValueError(f"back-fill is limited to {MAX_BACKFILL_DAYS} days: start on or after {earliest}")
        return self


class AreaRequest(Window):
    name: str = Field(..., min_length=3, max_length=80)
    name_th: str | None = Field(None, max_length=80)
    description: str | None = Field(None, max_length=500)
    auto_alerts: bool = True


class AreaPatch(BaseModel):
    active: bool | None = None
    monitor_end: dt.date | None = None
    auto_alerts: bool | None = None
    retry_setup: bool = False


def _wkt(b) -> str:
    x0, y0, x1, y1 = b
    return f"SRID=4326;POLYGON(({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0}))"


async def _area_checks(b) -> dict:
    row = await fetch_one(
        """SELECT ST_Area(g::geography) / 1e6 AS km2,
                  EXISTS (SELECT 1 FROM admin_units u WHERE u.level = 1 AND ST_Intersects(u.geom, g)) AS in_thailand,
                  (SELECT array_agg(DISTINCT p.name ORDER BY p.name) FROM admin_units p
                    WHERE p.level = 1 AND ST_Intersects(p.geom, g)) AS provinces,
                  (SELECT array_agg(slug) FROM aois a WHERE ST_Intersects(a.geom, g)) AS overlaps
           FROM (SELECT ST_GeomFromEWKT(%s) AS g) x""",
        (_wkt(b),),
    )
    km2 = row["km2"]
    if not row["in_thailand"]:
        raise HTTPException(422, "the area does not touch any Thai province")
    if km2 < MIN_KM2 or km2 > MAX_KM2:
        raise HTTPException(422, f"area is {km2:,.0f} km²; draw between {MIN_KM2:.0f} and {MAX_KM2:,.0f} km²")
    return row


def _minutes_per_run(km2: float) -> float:
    # observed: 1.4-11 min for 1,500-1,800 km² AOIs on an Apple-silicon laptop (cached baselines are faster)
    return round(1 + 5 * km2 / 1000, 1)


async def _stac_passes(b, start: dt.date, end: dt.date) -> list[dict]:
    """Sentinel-1 IW passes (date + relative orbit) over the bbox, RTC or GRD."""
    body = {
        "collections": ["sentinel-1-rtc", "sentinel-1-grd"],
        "bbox": list(b),
        "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z",
        "query": {"sar:instrument_mode": {"eq": "IW"}},
        "limit": 250,
        "fields": {"include": ["id", "collection", "bbox", "properties.datetime", "properties.platform",
                               "properties.sat:relative_orbit", "properties.sat:orbit_state"],
                   "exclude": ["assets", "links", "geometry"]},
    }
    url = settings.stac_search_url or STAC_SEARCH
    feats: list[dict] = []
    async with httpx.AsyncClient(timeout=30) as client:
        for _ in range(6):  # 6 x 250 items covers a year comfortably
            r = await client.post(url, json=body)
            r.raise_for_status()
            page = r.json()
            feats += page.get("features", [])
            nxt = next((link for link in page.get("links", []) if link.get("rel") == "next"), None)
            if not nxt or not nxt.get("body"):
                break
            body = nxt["body"]
    x0, y0, x1, y1 = b
    aoi_area = (x1 - x0) * (y1 - y0)
    passes: dict[tuple, dict] = {}
    for f in feats:
        p = f["properties"]
        when = p["datetime"]
        key = (when[:10], p.get("sat:relative_orbit"))
        fb = f.get("bbox") or [x0, y0, x1, y1]
        ix = max(0.0, min(x1, fb[2]) - max(x0, fb[0])) * max(0.0, min(y1, fb[3]) - max(y0, fb[1]))
        cov = ix / aoi_area if aoi_area else 0
        e = passes.setdefault(key, {"date": when[:10], "time": when[11:16], "platform": p.get("platform"),
                                    "relative_orbit": p.get("sat:relative_orbit"),
                                    "orbit_state": p.get("sat:orbit_state"), "collections": [], "coverage": 0.0})
        coll = f["collection"].replace("sentinel-1-", "")
        if coll not in e["collections"]:
            e["collections"].append(coll)
        e["coverage"] = round(min(1.0, max(e["coverage"], cov)), 2)
    return sorted(passes.values(), key=lambda e: (e["date"], e["time"]))


@router.post("/aois/preview")
async def preview_area(req: Window):
    """Area, provinces and the Sentinel-1 passes the back-fill would process, before creating it."""
    chk = await _area_checks(req.bbox)
    today = _today()
    past_end = min(req.monitor_end or today, today)
    passes: list[dict] = []
    stac_error = None
    if req.monitor_start <= past_end:
        try:
            passes = await _stac_passes(req.bbox, req.monitor_start, past_end)
        except httpx.HTTPError as exc:
            stac_error = f"could not reach the Sentinel-1 catalogue: {exc}"
    usable = [p for p in passes if p["coverage"] >= 0.5]
    per_run = _minutes_per_run(chk["km2"])
    return {
        "area_km2": round(chk["km2"], 1),
        "provinces": chk["provinces"] or [],
        "overlaps": chk["overlaps"] or [],
        "passes": passes,
        "backfill_passes": len(usable),
        "minutes_per_run": per_run,
        "backfill_minutes": round(per_run * len(usable)),
        "ongoing": req.monitor_end is None or req.monitor_end >= today,
        "stac_error": stac_error,
    }


def _slugify(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s[:40] or "area"


@router.post("/aois", status_code=201)
async def create_area(req: AreaRequest):
    """Start monitoring an area. The worker sets it up, back-fills the window, then polls for new passes."""
    await _area_checks(req.bbox)
    base = _slugify(req.name)
    slug, i = base, 2
    while await fetch_val("SELECT 1 FROM aois WHERE slug = %s", (slug,)):
        slug, i = f"{base}-{i}", i + 1
    return await fetch_one(
        """INSERT INTO aois (slug, name, name_th, description, geom, active, monitor_start, monitor_end,
                             auto_alerts, setup_status, setup_progress, setup_message, user_defined)
           VALUES (%s, %s, %s, %s, ST_GeomFromEWKT(%s), true, %s, %s, %s, 'pending', 0,
                   'waiting for the worker', true)
           RETURNING id, slug, setup_status""",
        (slug, req.name.strip(), req.name_th, req.description, _wkt(req.bbox), req.monitor_start,
         req.monitor_end, req.auto_alerts),
    )


@router.patch("/aois/{slug}")
async def update_area(slug: str, req: AreaPatch):
    """Pause / resume, change the end date (null = open-ended), toggle auto alerts, retry a failed setup."""
    sets, params = [], []
    if req.active is not None:
        sets.append("active = %s")
        params.append(req.active)
    if "monitor_end" in req.model_fields_set:
        start = await fetch_val("SELECT monitor_start FROM aois WHERE slug = %s", (slug,))
        if req.monitor_end and start and req.monitor_end < start:
            raise HTTPException(422, "end date is before the start date")
        sets.append("monitor_end = %s")
        params.append(req.monitor_end)
    if req.auto_alerts is not None:
        sets.append("auto_alerts = %s")
        params.append(req.auto_alerts)
    if req.retry_setup:
        sets.append("setup_status = CASE WHEN setup_status = 'failed' THEN 'pending' ELSE setup_status END")
        sets.append("setup_message = CASE WHEN setup_status = 'failed' THEN 'waiting for the worker' "
                    "ELSE setup_message END")
    if not sets:
        raise HTTPException(422, "nothing to change")
    row = await fetch_one(
        f"UPDATE aois SET {', '.join(sets)} WHERE slug = %s RETURNING slug, active, monitor_start, monitor_end, "
        "auto_alerts, setup_status",
        (*params, slug),
    )
    if not row:
        raise HTTPException(404, "area not found")
    return row


@router.delete("/aois/{slug}", status_code=204)
async def delete_area(slug: str):
    """Delete a user-defined area with its runs, impact, risk and alerts (built-in areas cannot be deleted)."""
    area = await fetch_one("SELECT id, user_defined FROM aois WHERE slug = %s", (slug,))
    if not area:
        raise HTTPException(404, "area not found")
    if not area["user_defined"]:
        raise HTTPException(403, "built-in areas can be paused but not deleted")
    if await fetch_val("SELECT 1 FROM flood_runs WHERE aoi_id = %s AND status = 'running'", (area["id"],)):
        raise HTTPException(409, "a run is in progress for this area; pause it and try again when it finishes")
    await fetch_val("DELETE FROM aois WHERE id = %s RETURNING id", (area["id"],))


@router.get("/worker/status")
async def worker_status():
    workers = await fetch_all(
        """SELECT id, state, detail, started_at, heartbeat, heartbeat > now() - interval '90 seconds' AS alive
           FROM worker_status ORDER BY heartbeat DESC"""
    )
    queue = await fetch_one(
        """SELECT count(*) FILTER (WHERE status = 'queued') AS queued,
                  count(*) FILTER (WHERE status = 'running') AS running,
                  count(*) FILTER (WHERE status = 'failed' AND finished_at > now() - interval '1 day') AS failed_24h
           FROM flood_runs"""
    )
    return {"online": any(w["alive"] for w in workers), "workers": workers, "queue": queue,
            "poll_minutes": settings.nrt_poll_minutes}
