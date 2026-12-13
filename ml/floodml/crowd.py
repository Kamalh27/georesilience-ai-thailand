"""Compare ground reports with satellite flood maps.

For every report and every successful run in the same area whose pass is within CROWD_MATCH_HOURS of
the report, read the run's rasters at the report's position and record what the map showed. The worker
calls ``match_reports()`` in its loop, so new reports and new runs are compared within a minute.

The highest flood class in a 3 x 3 pixel window (about 30 m) is used, because phone GPS is often 5-20 m
off and reporters stand at the edge of the water.
"""

from __future__ import annotations

import numpy as np
import rasterio
from psycopg.rows import dict_row
from rasterio.warp import transform as warp
from rasterio.windows import Window

from .config import settings
from .pipeline import db

WET = {"ankle", "knee", "waist", "chest", "above_head", "unknown"}
NODATA = 255


def agreement(water: str, flood_class: int | None) -> str:
    """hit / urban / miss for wet reports, false_alarm / correct_dry for dry ones, no_data off the map."""
    if flood_class is None:
        return "no_data"
    if water in WET:
        return {1: "hit", 2: "hit", 3: "urban"}.get(flood_class, "miss")
    return "false_alarm" if flood_class in (1, 2) else "correct_dry"


def window_class(block: np.ndarray) -> int | None:
    """Highest-priority class in a block: open-water flood (2 > 1), then urban (3), then dry; None if all nodata."""
    vals = block[block != NODATA]
    if vals.size == 0:
        return None
    for c in (2, 1, 3):
        if (vals == c).any():
            return c
    return 0


def sample(run_id: int, lon: float, lat: float) -> tuple[int | None, int | None, float | None]:
    d = settings.products_dir / f"run_{run_id}"
    cls_p, prob_p, dlt_p = d / "flood_class.tif", d / "flood_probability.tif", d / "delta_db.tif"
    if not cls_p.exists():
        return None, None, None
    with rasterio.open(cls_p) as src:
        try:
            xs, ys = warp("EPSG:4326", src.crs, [lon], [lat])
            r, c = src.index(xs[0], ys[0])
        except Exception:  # noqa: BLE001 - GDAL raises its own (CPLE_*) errors far outside the projection
            return None, None, None
        if not (0 <= r < src.height and 0 <= c < src.width):
            return None, None, None
        r0, c0 = max(r - 1, 0), max(c - 1, 0)
        block = src.read(1, window=Window(c0, r0, min(c + 2, src.width) - c0, min(r + 2, src.height) - r0))
        fc = window_class(block)
    prob = dlt = None
    if fc is not None and prob_p.exists():
        with rasterio.open(prob_p) as src:
            prob = int(src.read(1, window=Window(c, r, 1, 1))[0, 0])
    if fc is not None and dlt_p.exists():
        with rasterio.open(dlt_p) as src:
            v = float(src.read(1, window=Window(c, r, 1, 1))[0, 0])
            dlt = None if v <= -9999 else round(v, 2)
    return fc, prob, dlt


def match_reports(limit: int = 500) -> int:
    """Compare reports with runs not yet compared (or re-run since). Returns pairs written."""
    with db() as c:
        c.row_factory = dict_row
        pairs = c.execute(
            """SELECT r.id AS report_id, f.id AS run_id, ST_X(r.geom) AS lon, ST_Y(r.geom) AS lat, r.water,
                      extract(epoch FROM r.observed_at - f.acquired_at) / 3600 AS hours
               FROM crowd_reports r
               JOIN flood_runs f ON f.status = 'succeeded' AND f.acquired_at IS NOT NULL AND NOT f.is_demo
                AND f.acquired_at BETWEEN r.observed_at - make_interval(hours => %(h)s)
                                      AND r.observed_at + make_interval(hours => %(h)s)
               JOIN aois a ON a.id = f.aoi_id AND ST_Intersects(a.geom, r.geom)
               LEFT JOIN crowd_matches m ON m.report_id = r.id AND m.run_id = f.id
               WHERE r.status <> 'rejected'
                 AND (m.report_id IS NULL OR m.matched_at < f.finished_at)
               LIMIT %(limit)s""",
            {"h": settings.crowd_match_hours, "limit": limit},
        ).fetchall()
        for p in pairs:
            fc, prob, dlt = sample(p["run_id"], p["lon"], p["lat"])
            c.execute(
                """INSERT INTO crowd_matches (report_id, run_id, hours_from_pass, flood_class, probability, delta_db,
                                              agreement)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (report_id, run_id) DO UPDATE SET hours_from_pass = EXCLUDED.hours_from_pass,
                     flood_class = EXCLUDED.flood_class, probability = EXCLUDED.probability,
                     delta_db = EXCLUDED.delta_db, agreement = EXCLUDED.agreement, matched_at = now()""",
                (p["report_id"], p["run_id"], round(float(p["hours"]), 2), fc, prob, dlt, agreement(p["water"], fc)),
            )
    if pairs:
        print(f"compared {len(pairs)} ground report(s) with flood maps", flush=True)
    return len(pairs)
