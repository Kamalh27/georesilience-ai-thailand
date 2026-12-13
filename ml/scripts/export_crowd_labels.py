"""Export verified ground reports as point labels for checking or fine-tuning the flood model.

Only reports that a moderator verified, whose reporter (or open licence) allows training use, and that
fall inside a successful satellite pass within CROWD_MATCH_HOURS are exported. Each label carries the
run it belongs to and its pixel position on that run's 10 m grid, so features (SAR, embeddings) can be
re-extracted from the same pass for sparse-label fine-tuning of the EmbUNet head.

    .venv/bin/python scripts/export_crowd_labels.py                 # -> data/crowd/labels.geojson
    .venv/bin/python scripts/export_crowd_labels.py --out labels.geojson --include-pending

Label: 1 = water reported (any depth), 0 = reported dry. Water depth is kept for weighting.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import rasterio
from psycopg.rows import dict_row
from rasterio.warp import transform as warp

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from floodml.config import ROOT, settings  # noqa: E402
from floodml.crowd import WET  # noqa: E402
from floodml.pipeline import db  # noqa: E402

SQL = """
SELECT r.id, r.source, r.licence, r.author, r.water, r.observed_at, ST_X(r.geom) AS lon, ST_Y(r.geom) AS lat,
       r.accuracy_m, r.status, m.run_id, m.hours_from_pass, m.flood_class, m.probability, m.delta_db, m.agreement,
       f.acquired_at
FROM crowd_reports r
JOIN crowd_matches m ON m.report_id = r.id
JOIN flood_runs f ON f.id = m.run_id
WHERE r.training_ok AND r.status = ANY(%s) AND m.agreement <> 'no_data'
ORDER BY r.id, abs(m.hours_from_pass), m.run_id DESC
"""


def pixel(run_id: int, lon: float, lat: float) -> tuple[int, int] | None:
    p = settings.products_dir / f"run_{run_id}" / "flood_class.tif"
    if not p.exists():
        return None
    with rasterio.open(p) as src:
        xs, ys = warp("EPSG:4326", src.crs, [lon], [lat])
        r, c = src.index(xs[0], ys[0])
    return int(r), int(c)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "crowd" / "labels.geojson")
    ap.add_argument("--include-pending", action="store_true", help="also export reports not yet verified")
    a = ap.parse_args()
    statuses = ["verified", "pending"] if a.include_pending else ["verified"]
    with db() as c:
        c.row_factory = dict_row
        rows = c.execute(SQL, (statuses,)).fetchall()

    feats, seen = [], set()
    for r in rows:
        key = (r["id"], r["acquired_at"])  # one label per report and pass (a pass can be mapped more than once)
        if key in seen:
            continue
        seen.add(key)
        px = pixel(r["run_id"], r["lon"], r["lat"])
        feats.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
            "properties": {
                "report_id": r["id"], "label": int(r["water"] in WET), "water": r["water"],
                "observed_at": r["observed_at"].isoformat(), "run_id": r["run_id"],
                "hours_from_pass": r["hours_from_pass"], "pixel_row": px and px[0], "pixel_col": px and px[1],
                "model_class": r["flood_class"], "model_probability": r["probability"], "delta_db": r["delta_db"],
                "agreement": r["agreement"], "accuracy_m": r["accuracy_m"], "status": r["status"],
                "source": r["source"], "licence": r["licence"], "author": r["author"],
            },
        })
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, indent=1))

    n = Counter(f["properties"]["agreement"] for f in feats)
    wet = n["hit"] + n["urban"] + n["miss"]
    dry = n["false_alarm"] + n["correct_dry"]
    print(f"wrote {len(feats)} labels ({sum(f['properties']['label'] for f in feats)} wet) to {a.out}")
    print("agreement:", dict(n))
    if wet:
        print(f"flooded reports on the map: {(n['hit'] + n['urban']) / wet:.0%} (open water only {n['hit'] / wet:.0%})")
    if dry:
        print(f"dry reports mapped as flood: {n['false_alarm'] / dry:.0%}")
    if len(feats) < 200:
        print("note: fewer than 200 labels - enough to check the map, not yet enough to fine-tune the head")


if __name__ == "__main__":
    main()
