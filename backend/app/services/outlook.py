"""Flood outlook for each monitoring area: fetch, compare with the past flood, store, draft alerts.

Data: Open-Meteo (no key; free for non-commercial use, CC BY 4.0)
* forecast API            - ECMWF IFS 0.25° daily rain, past 14 days (model analysis) + next 7 days
* ensemble API            - the same model's 51-member ensemble, for the chance of reaching the past rain
* historical-forecast API - archived ECMWF IFS 0.25° forecasts: rain before the area's past flood
* flood API               - GloFAS river discharge (Copernicus EMS): forecast, and history since 1984

The arithmetic and the thresholds are in outlook_core.py; alert wording in outlook_alerts.py.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
from zoneinfo import ZoneInfo

import httpx

from ..config import settings
from ..db import fetch_all, fetch_one, pool
from . import outlook_core as core
from .outlook_alerts import build_forecast_messages

log = logging.getLogger("outlook")
ICT = ZoneInfo("Asia/Bangkok")

FORECAST = "https://api.open-meteo.com/v1/forecast"
ENSEMBLE = "https://ensemble-api.open-meteo.com/v1/ensemble"
HISTORICAL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
FLOOD = "https://flood-api.open-meteo.com/v1/flood"
RAIN_STEP, RAIN_CAP = 0.1, 16          # rainfall sample grid (degrees, max points)
RIVER_STEP, RIVER_CAP = 0.05, 36       # grid searched once for the area's main river
MIN_RIVER_M3S = 5.0                    # below this mean discharge the area has no significant river


async def _get(client: httpx.AsyncClient, url: str, **params) -> list[dict]:
    r = await client.get(url, params=params)
    r.raise_for_status()
    data = r.json()
    return data if isinstance(data, list) else [data]


def _pts(points):
    return {"latitude": ",".join(str(p[0]) for p in points), "longitude": ",".join(str(p[1]) for p in points)}


def _d(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


# ----------------------------------------------------------------------------- reference event
async def reference_run(aoi_id: int) -> dict | None:
    """The area's most severe mapped flood (by people affected), if it was a real flood."""
    return await fetch_one(
        """SELECT r.id AS run_id, r.event_name, r.acquired_at,
                  (r.metrics->'impact'->>'flooded_km2')::float AS flooded_km2,
                  (r.metrics->'impact'->>'population_affected')::float AS population_affected,
                  (r.metrics->'impact'->>'buildings_affected')::float AS buildings_affected,
                  (SELECT array_agg(n ORDER BY p DESC) FROM (
                      SELECT u.name AS n, i.population_affected AS p FROM impact_admin i
                      JOIN admin_units u ON u.id = i.admin_id
                      WHERE i.run_id = r.id AND i.population_affected > 0
                      ORDER BY i.population_affected DESC LIMIT 3) t) AS districts,
                  (SELECT array_agg(n ORDER BY p DESC) FROM (
                      SELECT COALESCE(u.unit_prefix_th, 'อำเภอ') || COALESCE(u.name_th, u.name) AS n,
                             i.population_affected AS p FROM impact_admin i
                      JOIN admin_units u ON u.id = i.admin_id
                      WHERE i.run_id = r.id AND i.population_affected > 0
                      ORDER BY i.population_affected DESC LIMIT 3) t) AS districts_th
           FROM flood_runs r
           WHERE r.aoi_id = %s AND r.status = 'succeeded' AND NOT r.is_demo AND r.acquired_at IS NOT NULL
             AND ((r.metrics->'impact'->>'population_affected')::float >= 100
                  OR (r.metrics->'impact'->>'flooded_km2')::float >= 2)
           ORDER BY (r.metrics->'impact'->>'population_affected')::float DESC NULLS LAST,
                    (r.metrics->'impact'->>'flooded_km2')::float DESC NULLS LAST
           LIMIT 1""",
        (aoi_id,),
    )


async def _reference_data(client, aoi_id: int, ref: dict, points, cell) -> dict:
    """Rain (and river peak) before the reference flood, from the same model; cached per run."""
    cached = await fetch_one(
        "SELECT data FROM outlook_references WHERE aoi_id = %s AND run_id = %s AND model = %s",
        (aoi_id, ref["run_id"], settings.outlook_model),
    )
    if cached and (cached["data"].get("flow") is not None or not cell):
        return cached["data"]
    day = ref["acquired_at"].astimezone(ICT).date()
    start, end = day - dt.timedelta(days=14), day + dt.timedelta(days=1)
    res = await _get(client, HISTORICAL, **_pts(points), daily="precipitation_sum", timezone="Asia/Bangkok",
                     models=settings.outlook_model, start_date=start.isoformat(), end_date=end.isoformat())
    times = res[0]["daily"]["time"]
    mm = core.area_mean([p["daily"]["precipitation_sum"] for p in res])
    i_day = times.index(day.isoformat())
    rain = {}
    if any(v is not None for v in mm):
        for w in core.WINDOWS:
            s, i = core.rolling_max(mm, w, i_day - 10, i_day + 1)
            rain[str(w)] = {"mm": round(s, 1), "end": times[i]} if s is not None else None
    flow = None
    if cell:
        q = await _get(client, FLOOD, latitude=cell["lat"], longitude=cell["lon"], daily="river_discharge",
                       start_date=(day - dt.timedelta(days=10)).isoformat(),
                       end_date=(day + dt.timedelta(days=3)).isoformat())
        qs, qt = q[0]["daily"]["river_discharge"], q[0]["daily"]["time"]
        if any(v is not None for v in qs):
            k = max(range(len(qs)), key=lambda j: qs[j] or 0)
            flow = {"peak": round(qs[k], 1), "date": qt[k]}
    data = {"rain": rain, "daily": [{"date": t, "mm": None if v is None else round(v, 1)} for t, v in zip(times, mm)],
            "flow": flow, "day": day.isoformat()}
    async with pool.connection() as c:
        await c.execute(
            """INSERT INTO outlook_references (aoi_id, run_id, model, data) VALUES (%s, %s, %s, %s)
               ON CONFLICT (aoi_id, run_id, model) DO UPDATE SET data = EXCLUDED.data, computed_at = now()""",
            (aoi_id, ref["run_id"], settings.outlook_model, json.dumps(data)),
        )
    return data


# ----------------------------------------------------------------------------- river
async def _river_cell(client, aoi: dict) -> dict | None:
    """The GloFAS cell with the largest mean discharge in the area (its main river), found once."""
    rc = aoi.get("river_cell")
    if rc is None:
        today = dt.date.today()
        points = core.grid_points(aoi["bbox"], RIVER_STEP, RIVER_CAP)
        res = await _get(client, FLOOD, **_pts(points), daily="river_discharge",
                         start_date=(today - dt.timedelta(days=365)).isoformat(), end_date=today.isoformat())
        best = None
        for p in res:
            v = [x for x in p["daily"]["river_discharge"] if x is not None]
            m = sum(v) / len(v) if v else 0
            if best is None or m > best["mean"]:
                best = {"lat": p["latitude"], "lon": p["longitude"], "mean": round(m, 1)}
        rc = best if best and best["mean"] >= MIN_RIVER_M3S else {"none": True}
        async with pool.connection() as c:
            await c.execute("UPDATE aois SET river_cell = %s WHERE id = %s", (json.dumps(rc), aoi["id"]))
    return None if rc.get("none") else rc


async def _five_year_high(client, aoi: dict, cell: dict) -> dict:
    """Highest daily discharge of the past 5 years at the cell (comparison when no flood was mapped)."""
    fy = cell.get("five_year")
    if fy and dt.date.fromisoformat(fy["computed"]) > dt.date.today() - dt.timedelta(days=30):
        return fy
    today = dt.date.today()
    q = await _get(client, FLOOD, latitude=cell["lat"], longitude=cell["lon"], daily="river_discharge",
                   start_date=(today - dt.timedelta(days=5 * 365)).isoformat(), end_date=today.isoformat())
    qs, qt = q[0]["daily"]["river_discharge"], q[0]["daily"]["time"]
    k = max(range(len(qs)), key=lambda j: qs[j] or 0)
    fy = {"peak": round(qs[k] or 0, 1), "date": qt[k], "computed": today.isoformat()}
    cell = {**cell, "five_year": fy}
    async with pool.connection() as c:
        await c.execute("UPDATE aois SET river_cell = %s WHERE id = %s", (json.dumps(cell), aoi["id"]))
    return fy


# ----------------------------------------------------------------------------- the outlook
async def compute(aoi: dict) -> dict:
    """Build (and store) the outlook for one area. ``aoi``: id, slug, name, name_th, bbox, river_cell."""
    now = dt.datetime.now(dt.timezone.utc)
    today = now.astimezone(ICT).date()
    points = core.grid_points(aoi["bbox"], RAIN_STEP, RAIN_CAP)
    async with httpx.AsyncClient(timeout=40, headers={"User-Agent": "georesilience-ai-thailand"}) as client:
        fc, ens, cell, ref = await asyncio.gather(
            _get(client, FORECAST, **_pts(points), daily="precipitation_sum", timezone="Asia/Bangkok",
                 models=settings.outlook_model, past_days=14, forecast_days=core.RAIN_HORIZON + 1),
            _get(client, ENSEMBLE, **_pts(points), daily="precipitation_sum", timezone="Asia/Bangkok",
                 models=settings.outlook_model, forecast_days=core.RAIN_HORIZON + 1),
            _river_cell(client, aoi),
            reference_run(aoi["id"]),
        )
        ref_data = await _reference_data(client, aoi["id"], ref, points, cell) if ref else None
        flow_now = None
        if cell:
            q = await _get(client, FLOOD, latitude=cell["lat"], longitude=cell["lon"],
                           daily="river_discharge,river_discharge_max", past_days=7,
                           forecast_days=core.FLOW_HORIZON + 1)
            flow_now = q[0]["daily"]
            flow_ref = (ref_data or {}).get("flow")
            fy = None if flow_ref else await _five_year_high(client, aoi, cell)

    # --- rainfall: deterministic + ensemble, windows ending today .. today + horizon
    times = fc[0]["daily"]["time"]
    mm = core.area_mean([p["daily"]["precipitation_sum"] for p in fc])
    i0 = times.index(today.isoformat())
    i1 = len(times) - 1
    ens_times = ens[0]["daily"]["time"]
    member_keys = [k for k in ens[0]["daily"] if k.startswith("precipitation_sum")]
    members = []
    for k in member_keys:
        m = core.area_mean([p["daily"][k] for p in ens])
        by_day = dict(zip(ens_times, m))
        members.append([by_day.get(t, v) if j >= i0 else v for j, (t, v) in enumerate(zip(times, mm))])

    windows = {}
    for w in core.WINDOWS:
        s, i = core.rolling_max(mm, w, i0, i1)
        r = ((ref_data or {}).get("rain") or {}).get(str(w))
        ratio = round(s / r["mm"], 3) if (r and r["mm"] and s is not None) else None
        p_exceed = None
        if r and r["mm"] and members:
            hits = sum(1 for m in members if (core.rolling_max(m, w, i0, i1)[0] or 0) >= r["mm"])
            p_exceed = round(hits / len(members), 3)
        windows[str(w)] = {"forecast": None if s is None else round(s, 1),
                           "forecast_start": times[i - w + 1] if i is not None else None,
                           "forecast_end": times[i] if i is not None else None,
                           "reference": r["mm"] if r else None, "reference_end": r["end"] if r else None,
                           "ratio": ratio, "p_exceed": p_exceed, "members": len(members)}
    fut = [(t, v) for t, v in zip(times[i0:], mm[i0:]) if v is not None]
    max_day = max(fut, key=lambda x: x[1]) if fut else (None, 0)
    rain = {"windows": windows, "max_day_mm": round(max_day[1], 1), "max_day_date": max_day[0],
            "past_7d_mm": round(sum(v or 0 for v in mm[max(0, i0 - 7): i0]), 1)}

    # --- river discharge
    flow = None
    if cell and flow_now:
        qt, qs, qx = flow_now["time"], flow_now["river_discharge"], flow_now.get("river_discharge_max") or []
        fut_q = [(qt[j], qs[j], qx[j] if j < len(qx) else None) for j in range(len(qt))
                 if qt[j] >= today.isoformat() and qs[j] is not None]
        if fut_q:
            pk = max(fut_q, key=lambda x: x[1])
            base = (ref_data or {}).get("flow") or fy
            kind = "past flood" if (ref_data or {}).get("flow") else "5-year high"
            flow = {"cell": {"lat": cell["lat"], "lon": cell["lon"]}, "peak": round(pk[1], 1), "peak_date": pk[0],
                    "peak_max": None if pk[2] is None else round(pk[2], 1),
                    "now": round(next((q for t, q, _ in fut_q if t == today.isoformat()), fut_q[0][1]), 1),
                    "reference": base["peak"] if base else None, "reference_date": base["date"] if base else None,
                    "reference_kind": kind,
                    "ratio": round(pk[1] / base["peak"], 3) if base and base["peak"] else None,
                    "daily": [{"date": qt[j], "q": qs[j], "q_max": qx[j] if j < len(qx) else None,
                               "forecast": qt[j] >= today.isoformat()} for j in range(len(qt))]}

    level, why = core.classify({"windows": {int(k): v for k, v in windows.items()}, "max_day_mm": rain["max_day_mm"]},
                               flow)
    computed_level = level
    recent = await fetch_all(
        "SELECT level, issued_at FROM rain_outlooks WHERE aoi_id = %s AND issued_at > now() - make_interval(hours => %s)",
        (aoi["id"], core.HOLD_HOURS),
    )
    level, held = core.hold(level, [(r["level"], r["issued_at"]) for r in recent], now)
    if held:
        why.append(held)
    scenes = await fetch_all(
        """SELECT s.relative_orbit, s.acquired_at FROM scenes s JOIN aois a ON ST_Intersects(s.footprint, a.geom)
           WHERE a.id = %s AND s.acquired_at > now() - interval '40 days'""",
        (aoi["id"],),
    )
    nxt = core.next_pass([(s["relative_orbit"], s["acquired_at"]) for s in scenes], now)
    governing = None
    rr = [(v["ratio"], int(k)) for k, v in windows.items() if v["ratio"] is not None]
    if rr:
        governing = {"kind": "rain", "window": max(rr)[1], "ratio": max(rr)[0]}
    if flow and flow.get("ratio") is not None and (governing is None or flow["ratio"] > governing["ratio"]):
        governing = {"kind": "flow", "ratio": flow["ratio"]}
    if governing is None:
        governing = {"kind": "rain", "window": 1, "ratio": None}

    summary = {"model": settings.outlook_model, "issued_at": now.isoformat(), "today": today.isoformat(),
               "points": len(points), "rain": rain, "flow": flow and {k: v for k, v in flow.items() if k != "daily"},
               "level": level, "computed_level": computed_level, "why": why, "governing": governing,
               "next_pass": nxt.isoformat() if nxt else None}
    reference = None
    if ref:
        reference = {"run_id": ref["run_id"], "event_name": ref["event_name"],
                     "date": ref["acquired_at"].astimezone(ICT).date().isoformat(),
                     "flooded_km2": ref["flooded_km2"], "population_affected": ref["population_affected"],
                     "buildings_affected": ref["buildings_affected"], "districts": ref["districts"] or [],
                     "districts_th": ref["districts_th"] or [],
                     "rain": (ref_data or {}).get("rain"), "daily": (ref_data or {}).get("daily"),
                     "flow": (ref_data or {}).get("flow")}
    daily = [{"date": t, "mm": None if v is None else round(v, 1), "forecast": j >= i0,
              "p90": (round(sorted(m[j] or 0 for m in members)[int(0.9 * (len(members) - 1))], 1)
                      if members and j >= i0 else None)}
             for j, (t, v) in enumerate(zip(times, mm))]

    async with pool.connection() as c:
        async with c.transaction():
            row = await (await c.execute(
                """INSERT INTO rain_outlooks (aoi_id, issued_at, level, summary, daily, discharge, reference)
                   VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (aoi["id"], now, level, json.dumps(summary), json.dumps(daily),
                 json.dumps(flow) if flow else None, json.dumps(reference) if reference else None),
            )).fetchone()
            await c.execute("UPDATE aois SET outlook_level = %s, outlook_at = %s WHERE id = %s",
                            (level, now, aoi["id"]))
            await c.execute(
                """DELETE FROM rain_outlooks WHERE aoi_id = %s AND issued_at < now() - interval '30 days'""",
                (aoi["id"],))
    outlook_id = row["id"]
    if aoi.get("auto_alerts", True):
        await _draft_alerts(aoi, outlook_id, summary, reference)
    log.info("outlook %s: %s (%s)", aoi["slug"], level, "; ".join(why) or "no trigger")
    return {"id": outlook_id, "level": level, "summary": summary}


async def _draft_alerts(aoi: dict, outlook_id: int, summary: dict, reference: dict | None) -> int:
    """Draft Thai/English forecast alerts when the level is watch or above, unless an alert of the
    same or a higher level was drafted in the last 24 h. Stale drafts are superseded."""
    level = summary["level"]
    async with pool.connection() as c:
        async with c.transaction():
            if level == "normal":
                await c.execute("UPDATE forecast_alerts SET status = 'superseded' WHERE aoi_id = %s AND status = 'draft'",
                                (aoi["id"],))
                return 0
            last = await (await c.execute(
                """SELECT level, created_at FROM forecast_alerts WHERE aoi_id = %s AND status IN ('draft', 'approved')
                   ORDER BY created_at DESC LIMIT 1""", (aoi["id"],))).fetchone()
            if last and core.LEVELS.index(last["level"]) >= core.LEVELS.index(level) \
                    and last["created_at"] > dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=24):
                return 0
            await c.execute("UPDATE forecast_alerts SET status = 'superseded' WHERE aoi_id = %s AND status = 'draft'",
                            (aoi["id"],))
            msgs = build_forecast_messages(aoi, summary, reference)
            for m in msgs:
                await c.execute(
                    """INSERT INTO forecast_alerts (aoi_id, outlook_id, level, lang, title, body)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    (aoi["id"], outlook_id, level, m["lang"], m["title"], m["body"]),
                )
    return len(msgs)


AOI_SQL = """SELECT a.id, a.slug, a.name, a.name_th, a.auto_alerts, a.river_cell,
                    ARRAY[ST_XMin(a.geom), ST_YMin(a.geom), ST_XMax(a.geom), ST_YMax(a.geom)] AS bbox
             FROM aois a"""


async def refresh_due() -> int:
    """Outlooks for active, ready areas whose last outlook is older than OUTLOOK_MINUTES."""
    aois = await fetch_all(
        AOI_SQL + """ WHERE a.active AND a.setup_status = 'ready'
                        AND (a.monitor_end IS NULL OR a.monitor_end >= CURRENT_DATE)
                        AND (a.outlook_at IS NULL OR a.outlook_at < now() - make_interval(mins => %s))
                      ORDER BY a.outlook_at NULLS FIRST""",
        (settings.outlook_minutes,),
    )
    n = 0
    for a in aois:
        try:
            await compute(a)
            n += 1
        except Exception:  # noqa: BLE001 - one area failing must not stop the others
            log.exception("outlook failed for %s", a["slug"])
    return n


async def loop(every: float = 300.0) -> None:
    while True:
        try:
            await refresh_due()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("outlook loop failed")
        await asyncio.sleep(every)
