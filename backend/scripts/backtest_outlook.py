"""Back-test the rainfall outlook: what level would it have issued on each day before a flood?

For an issue date D, rain on days before D is the model's best estimate (what had fallen), and rain
on D, D+1, ... D+6 is the forecast as issued 0, 1, ... 6 days earlier (Open-Meteo previous-runs API,
ECMWF IFS 0.25°, area mean). The past-event reference is the same as the live outlook uses.
No ensemble here (not archived), so the ensemble trigger is not tested.

    .venv/bin/python scripts/backtest_outlook.py hat-yai 2025-11-14 2025-11-24
    .venv/bin/python scripts/backtest_outlook.py hat-yai 2025-11-14 2025-11-24 --strict

--strict issues the outlook the evening before: the forecast for day D+j is the run issued j+1
days earlier, and only rain up to D-1 counts as fallen (no information from day D itself).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db import fetch_one, pool  # noqa: E402
from app.services import outlook as svc  # noqa: E402
from app.services import outlook_core as core  # noqa: E402

PREVIOUS = "https://previous-runs-api.open-meteo.com/v1/forecast"
LEADS = range(0, 8)


async def main(slug: str, first: str, last: str, strict: bool = False) -> None:
    await pool.open()
    aoi = await fetch_one(svc.AOI_SQL + " WHERE a.slug = %s", (slug,))
    ref = await svc.reference_run(aoi["id"])
    points = core.grid_points(aoi["bbox"], svc.RAIN_STEP, svc.RAIN_CAP)
    d0, d1 = dt.date.fromisoformat(first), dt.date.fromisoformat(last)
    var = ",".join(["precipitation"] + [f"precipitation_previous_day{k}" for k in LEADS if k])
    async with httpx.AsyncClient(timeout=60) as client:
        ref_data = await svc._reference_data(client, aoi["id"], ref, points, None) if ref else None
        res = await svc._get(client, PREVIOUS, **svc._pts(points), hourly=var, timezone="Asia/Bangkok",
                             models=svc.settings.outlook_model, start_date=(d0 - dt.timedelta(days=7)).isoformat(),
                             end_date=(d1 + dt.timedelta(days=7)).isoformat())
    await pool.close()

    # daily area-mean rain per lead (0 = best estimate)
    def daily(key):
        per_point = []
        for p in res:
            days: dict[str, float] = {}
            for t, v in zip(p["hourly"]["time"], p["hourly"][key]):
                if v is not None:
                    days[t[:10]] = days.get(t[:10], 0.0) + v
            per_point.append(days)
        dates = sorted(set().union(*per_point))
        return dates, {d: sum(pp.get(d, 0) for pp in per_point) / len(per_point) for d in dates}

    dates, best = daily("precipitation")
    lead = {k: daily(f"precipitation_previous_day{k}")[1] for k in LEADS if k}
    lead[0] = best
    ref_rain = (ref_data or {}).get("rain") or {}
    print("mode: strict (issued the evening before)" if strict else "mode: issued in the morning")
    print(f"{slug}: reference flood {ref['acquired_at']:%Y-%m-%d} (run {ref['run_id']}), past-event rain "
          + ", ".join(f"{w} d {ref_rain[str(w)]['mm']:.0f} mm" for w in core.WINDOWS if ref_rain.get(str(w))))
    print(f"{'issued':<11} {'fallen 3 d':>10} {'1 d fc/ref':>11} {'3 d fc/ref':>11} {'7 d fc/ref':>11} {'max day':>8}  level")
    d = d0
    issued: list[tuple[str, dt.datetime]] = []
    while d <= d1:
        # series: 14 days of best estimate before D, then the forecast issued on D for D .. D+6
        series_dates = [d + dt.timedelta(days=j) for j in range(-14, 7)]
        vals = []
        for sd in series_dates:
            j = (sd - d).days
            src = best if j < 0 else lead.get(j + 1 if strict else j, {})
            vals.append(src.get(sd.isoformat()))
        i0 = 14
        windows = {}
        for w in core.WINDOWS:
            s, _ = core.rolling_max(vals, w, i0, len(vals) - 1)
            r = ref_rain.get(str(w))
            windows[w] = {"forecast": s, "reference": r["mm"] if r else None,
                          "ratio": (s / r["mm"]) if r and r["mm"] else None, "p_exceed": None}
        max_day = max(v or 0 for v in vals[i0:])
        level, _ = core.classify({"windows": windows, "max_day_mm": max_day}, None)
        raw = level
        level, held = core.hold(level, issued, dt.datetime.combine(d, dt.time()))
        issued.append((raw, dt.datetime.combine(d, dt.time())))
        fallen = sum(v or 0 for v in vals[i0 - 3:i0])
        cells = [f"{windows[w]['forecast']:>4.0f} {windows[w]['ratio']:>5.0%}" if windows[w]['ratio'] is not None
                 else f"{windows[w]['forecast']:>4.0f}   n/a" for w in core.WINDOWS]
        print(f"{d.isoformat():<11} {fallen:>8.0f}mm {cells[0]:>11} {cells[1]:>11} {cells[2]:>11} {max_day:>6.0f}mm  {level}{' (held)' if held else ''}")
        d += dt.timedelta(days=1)


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:4], strict="--strict" in sys.argv))
