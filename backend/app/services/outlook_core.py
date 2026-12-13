"""Flood outlook arithmetic: no I/O, so every rule here is unit-tested.

The outlook compares the *forecast* with what preceded the area's own past flood, using the
same weather model for both (ECMWF IFS 0.25°: archived forecasts for the past event, the live
forecast now). A coarse model under-estimates extreme rain (Hat Yai, Nov 2025: ~350 mm in 3
days in the model, ~630 mm at the rain gauge), so comparing model with model is what makes the
ratio meaningful.

Two indicators, because floods have two main causes:
* rainfall over the area, accumulated over 1, 3 and 7 days (flash and urban floods, e.g. Hat Yai);
* discharge of the area's main river (GloFAS), for floods coming from upstream (e.g. Chao Phraya,
  where local rain before the Oct 2024 flood was unremarkable).

Thresholds are initial heuristics, to be calibrated with more events and with TMD / DDPM / RID
operational thresholds.
"""

from __future__ import annotations

import datetime as dt
import math
from statistics import median

WINDOWS = (1, 3, 7)                 # rainfall accumulation windows (days)
RAIN_HORIZON = 7                    # forecast days used for rainfall
FLOW_HORIZON = 15                   # forecast days used for river discharge
VERY_HEAVY_MM = 90.1                # TMD "very heavy rain" (mm/day): watch even without a past event

RAIN_RATIO = {"watch": 0.5, "warning": 0.75, "severe": 1.0}
FLOW_RATIO = {"watch": 0.75, "warning": 0.9, "severe": 1.0}
ENSEMBLE_P = {"warning": 0.2, "severe": 0.5}    # share of ensemble members reaching the past-event rain
LEVELS = ("normal", "watch", "warning", "severe")
HOLD_HOURS = 24                     # a raised level is kept this long: up at once, down only after it


def grid_points(bbox, step: float, cap: int) -> list[tuple[float, float]]:
    """Cell centres of a regular grid over the bbox (lat, lon), coarsened to at most ``cap`` points."""
    x0, y0, x1, y1 = bbox
    while True:
        nx = max(1, round((x1 - x0) / step))
        ny = max(1, round((y1 - y0) / step))
        if nx * ny <= cap:
            break
        step *= 1.25
    dx, dy = (x1 - x0) / nx, (y1 - y0) / ny
    return [(round(y0 + (j + 0.5) * dy, 4), round(x0 + (i + 0.5) * dx, 4)) for j in range(ny) for i in range(nx)]


def area_mean(series: list[list[float | None]]) -> list[float | None]:
    """Mean across points for each day (None when no point has data that day)."""
    out = []
    for vals in zip(*series):
        ok = [v for v in vals if v is not None]
        out.append(sum(ok) / len(ok) if ok else None)
    return out


def rolling_max(values: list[float | None], w: int, first_end: int, last_end: int) -> tuple[float | None, int | None]:
    """Largest ``w``-day sum among windows ending at index ``first_end``..``last_end`` (inclusive).
    Missing days count as 0; returns (sum, end index)."""
    best, best_i = None, None
    for i in range(max(first_end, w - 1), min(last_end, len(values) - 1) + 1):
        s = sum(v or 0.0 for v in values[i - w + 1: i + 1])
        if best is None or s > best:
            best, best_i = s, i
    return best, best_i


def level_from(ratio: float | None, thresholds: dict[str, float]) -> str:
    if ratio is None:
        return "normal"
    for lvl in ("severe", "warning", "watch"):
        if lvl in thresholds and ratio >= thresholds[lvl]:
            return lvl
    return "normal"


def max_level(*levels: str) -> str:
    return max(levels, key=LEVELS.index)


def classify(rain: dict, flow: dict | None) -> tuple[str, list[str]]:
    """Overall level and the reasons for it.

    rain: {"windows": {w: {"forecast", "reference", "ratio", "p_exceed"}}, "max_day_mm"}
    flow: {"peak", "reference", "ratio", "reference_kind"} or None
    """
    level, why = "normal", []
    for w, x in rain.get("windows", {}).items():
        lv = level_from(x.get("ratio"), RAIN_RATIO)
        if lv != "normal":
            why.append(f"{w}-day rain {x['ratio']:.0%} of the past event")
        level = max_level(level, lv)
        p = x.get("p_exceed")
        if p is not None:
            lp = level_from(p, ENSEMBLE_P)
            if lp != "normal":
                why.append(f"{p:.0%} of ensemble members reach the past {w}-day rain")
            level = max_level(level, lp)
    if (rain.get("max_day_mm") or 0) >= VERY_HEAVY_MM:
        why.append(f"very heavy rain forecast ({rain['max_day_mm']:.0f} mm in a day)")
        level = max_level(level, "watch")
    if flow and flow.get("ratio") is not None:
        lv = level_from(flow["ratio"], FLOW_RATIO)
        if lv != "normal":
            why.append(f"river discharge {flow['ratio']:.0%} of the {flow.get('reference_kind', 'reference')}")
        level = max_level(level, lv)
    return level, why


def next_pass(acquisitions: list[tuple[int, dt.datetime]], now: dt.datetime) -> dt.datetime | None:
    """Next expected Sentinel-1 pass from recent (relative orbit, time) acquisitions: each orbit
    repeats at its median observed interval (12 days for one satellite)."""
    by_orbit: dict[int, list[dt.datetime]] = {}
    for orbit, t in acquisitions:
        by_orbit.setdefault(orbit, []).append(t)
    best = None
    for times in by_orbit.values():
        times = sorted(set(times))
        gaps = [(b - a).total_seconds() / 86400 for a, b in zip(times, times[1:]) if (b - a).days >= 5]
        repeat = median(gaps) if gaps else 12.0
        k = max(1, math.ceil((now - times[-1]).total_seconds() / 86400 / repeat))
        nxt = times[-1] + dt.timedelta(days=repeat * k)
        if best is None or nxt < best:
            best = nxt
    return best


def hold(level: str, recent: list[tuple[str, dt.datetime]], now: dt.datetime) -> tuple[str, str | None]:
    """Apply the hold: the highest level issued in the last HOLD_HOURS wins over a lower new level.
    Returns (level, reason or None). Forecasts flip between runs; warnings should not."""
    cut = now - dt.timedelta(hours=HOLD_HOURS)
    held = [(lv, t) for lv, t in recent if t >= cut and LEVELS.index(lv) > LEVELS.index(level)]
    if not held:
        return level, None
    lv, t = max(held, key=lambda x: (LEVELS.index(x[0]), x[1]))
    return lv, f"{lv} held for {HOLD_HOURS} h from the outlook of {t:%d %b %H:%M} UTC"
