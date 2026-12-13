"""End-to-end flood-mapping run for one AOI and one post-event Sentinel-1 pass.

    S1 post pass ─┐                                   ┌─> water_post ─┐
                  ├─> OlmoEarth embeddings ─> EmbUNet ┤               ├─> new water ─> physics/XAI gate ─> polygons
    S1 baseline ──┘   (frozen, Ai2)          (head)   └─> water_pre ──┘      (Δσ0 < -3 dB, slope < 5°)        │
    JRC permanent water ───────────────────────────────────────────────┘                                    ▼
                                                                    PostGIS: compute_impact() + compute_risk()

CLI:
    python -m floodml.pipeline --aoi hat-yai --date 2025-11-24 --event "Hat Yai flood, Nov 2025"
    python -m floodml.pipeline --run 12          # execute an existing queued run
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import time
import traceback
from pathlib import Path

import numpy as np
import psycopg
import rasterio
import torch
from PIL import Image
from rasterio.features import shapes
from rasterio.warp import Resampling, calculate_default_transform, reproject, transform_geom
from scipy import ndimage
from shapely.geometry import MultiPolygon, shape

from .config import settings
from .embed import OlmoEarthS1Encoder, pick_device
from .model import load_head, sar_features
from .sardata import Grid, SceneGroup, coregister, load_pass, load_static, make_grid, search_passes, slope_degrees


# ----------------------------------------------------------------------------- helpers
def db() -> psycopg.Connection:
    return psycopg.connect(settings.database_url, autocommit=True)


def set_status(run_id: int, **kw) -> None:
    cols = ", ".join(f"{k} = %({k})s" for k in kw)
    with db() as c:
        c.execute(f"UPDATE flood_runs SET {cols} WHERE id = %(id)s", {**kw, "id": run_id})


def lee_filter(img_db: np.ndarray, size: int = 5) -> np.ndarray:
    """Lee speckle filter on linear intensity; input/output in dB, NaN-safe."""
    lin = np.where(np.isfinite(img_db), 10 ** (img_db / 10), np.nan)
    valid = np.isfinite(lin)
    z = np.where(valid, lin, 0.0)
    n = ndimage.uniform_filter(valid.astype("float32"), size)
    mean = ndimage.uniform_filter(z, size) / np.maximum(n, 1e-6)
    sq = ndimage.uniform_filter(z * z, size) / np.maximum(n, 1e-6)
    var = np.maximum(sq - mean**2, 0)
    noise = np.nanmean(var[valid]) / max(np.nanmean(mean[valid]) ** 2, 1e-12) if valid.any() else 0
    noise_var = noise * mean**2
    w = var / np.maximum(var + noise_var, 1e-12)
    out = mean + w * (z - mean)
    return np.where(valid, 10 * np.log10(np.maximum(out, 1e-6)), np.nan).astype("float32")


def nanmedian_stack(arrs: list[np.ndarray]) -> np.ndarray:
    with np.errstate(all="ignore"):
        return np.nanmedian(np.stack(arrs), axis=0).astype("float32")


@torch.no_grad()
def predict_water(head, emb: np.ndarray, s1_db: np.ndarray, device, tile: int = 1024, pad: int = 64) -> np.ndarray:
    """Tiled full-resolution inference. emb [D, H/4, W/4]; s1_db [H, W, 2] -> probability [H, W]."""
    H, W = s1_db.shape[:2]
    prob = np.zeros((H, W), "float32")
    s1 = np.nan_to_num(s1_db, nan=-25.0)
    for y in range(0, H, tile):
        for x in range(0, W, tile):
            y0, x0 = max(0, y - pad), max(0, x - pad)
            y1, x1 = min(H, y + tile + pad), min(W, x + tile + pad)
            y0, x0 = y0 - y0 % 4, x0 - x0 % 4
            y1, x1 = y1 - (y1 - y0) % 4, x1 - (x1 - x0) % 4
            e = torch.from_numpy(emb[:, y0 // 4 : y1 // 4, x0 // 4 : x1 // 4].astype("float32"))[None].to(device)
            s = torch.from_numpy(s1[y0:y1, x0:x1]).to(device)
            p = torch.sigmoid(head(e, sar_features(s[None, ..., 0], s[None, ..., 1])))[0, 0].cpu().numpy()
            yy, xx = min(H, y + tile), min(W, x + tile)
            prob[y:yy, x:xx] = p[y - y0 : yy - y0, x - x0 : xx - x0]
    return prob


def write_cog(path: Path, arr: np.ndarray, grid: Grid, dtype: str, nodata=None) -> None:
    profile = dict(driver="GTiff", height=grid.height, width=grid.width, count=1, dtype=dtype, crs=grid.crs,
                   transform=grid.transform, compress="deflate", tiled=True, blockxsize=512, blockysize=512,
                   nodata=nodata)
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(arr.astype(dtype), 1)


def to_web_png(path: Path, arr: np.ndarray, grid: Grid, colorize) -> list[list[float]]:
    """Warp to EPSG:3857 and write an RGBA PNG; returns the 4 lon/lat corners MapLibre needs."""
    from pyproj import Transformer

    dst_crs = "EPSG:3857"
    tr, w, h = calculate_default_transform(grid.crs, dst_crs, grid.width, grid.height,
                                           *rasterio.transform.array_bounds(grid.height, grid.width, grid.transform))
    scale = max(1, max(w, h) // 3000)  # keep overlays light for the browser
    tr = tr * rasterio.Affine.scale(scale)
    w, h = w // scale, h // scale
    dst = np.full((h, w), np.nan, "float32")
    reproject(arr.astype("float32"), dst, src_transform=grid.transform, src_crs=grid.crs, dst_transform=tr,
              dst_crs=dst_crs, resampling=Resampling.bilinear, src_nodata=np.nan, dst_nodata=np.nan)
    Image.fromarray(colorize(dst), "RGBA").save(path, optimize=True)
    inv = Transformer.from_crs(dst_crs, "EPSG:4326", always_xy=True)
    x0, y0 = tr * (0, 0)
    x1, y1 = tr * (w, h)
    tl, tr_, br, bl = inv.transform(x0, y0), inv.transform(x1, y0), inv.transform(x1, y1), inv.transform(x0, y1)
    return [list(tl), list(tr_), list(br), list(bl)]


def gray(lo: float, hi: float):
    def f(a):
        v = np.clip((a - lo) / (hi - lo), 0, 1)
        g = (v * 255).astype("uint8")
        alpha = np.where(np.isfinite(a), 255, 0).astype("uint8")
        return np.dstack([g, g, g, alpha])
    return f


def blue_ramp(a):
    v = np.nan_to_num(np.clip(a, 0, 1))
    r = (8 + (1 - v) * 60).astype("uint8")
    g = (81 + (1 - v) * 100).astype("uint8")
    b = (156 + v * 99).astype("uint8")
    alpha = np.where(v > 0.3, (v * 220).astype("uint8"), 0).astype("uint8")
    return np.dstack([r, g, b, alpha])


def diverging(a):
    v = np.nan_to_num(np.clip(a / 10.0, -1, 1))
    r = np.where(v < 0, 255 * (1 + v) * 0.3, 200 + 55 * v).astype("uint8")
    g = np.where(v < 0, 120 + 80 * (1 + v), 120 + 80 * (1 - v)).astype("uint8")
    b = np.where(v < 0, 255, 255 * (1 - v) * 0.3).astype("uint8")
    alpha = np.where(np.isfinite(a) & (np.abs(a) > 1.5), np.clip(np.abs(a) * 25, 0, 220), 0).astype("uint8")
    return np.dstack([r, g, b, alpha])


# ----------------------------------------------------------------------------- core
def choose_passes(bbox, post_date: dt.date | None, post_scene_id: str | None):
    """Pick the post-event pass (RTC preferred, GRD fast path if newer) and same-orbit baseline passes."""
    end = post_date or dt.date.today()
    start = end - dt.timedelta(days=settings.nrt_lookback_days)
    rtc = search_passes(bbox, start, end + dt.timedelta(days=1), "sentinel-1-rtc", min_coverage=0.5)
    grd = search_passes(bbox, start, end + dt.timedelta(days=1), "sentinel-1-grd", min_coverage=0.5)
    cands = rtc + grd
    if post_scene_id:
        cands = [g for g in cands if post_scene_id in g.ids] or cands
    if not cands:
        raise RuntimeError(f"no Sentinel-1 pass covering the AOI between {start} and {end}")
    # newest acquisition wins; on ties prefer RTC (terrain-corrected)
    post = sorted(cands, key=lambda g: (g.acquired.date(), g.collection == "sentinel-1-rtc", g.coverage))[-1]

    b_end = post.acquired.date() - dt.timedelta(days=settings.baseline_end_offset_days)
    b_start = b_end - dt.timedelta(days=settings.baseline_days)
    pool = search_passes(bbox, b_start, b_end, "sentinel-1-rtc", min_coverage=0.5)
    same = [g for g in pool if g.relative_orbit == post.relative_orbit]
    pre = (same or pool)[:6]
    if not pre:
        raise RuntimeError("no baseline Sentinel-1 passes found")
    return post, pre


def run_pipeline(run_id: int) -> dict:
    t0 = time.time()
    with db() as c:
        row = c.execute(
            """SELECT r.post_date, r.post_scene_id, a.slug,
                      ARRAY[ST_XMin(a.geom), ST_YMin(a.geom), ST_XMax(a.geom), ST_YMax(a.geom)]
               FROM flood_runs r JOIN aois a ON a.id = r.aoi_id WHERE r.id = %s""",
            (run_id,),
        ).fetchone()
    post_date, post_scene_id, slug, bbox = row
    out_dir = settings.products_dir / f"run_{run_id}"
    out_dir.mkdir(parents=True, exist_ok=True)

    def step(p: float, msg: str) -> None:
        print(f"[run {run_id}] {p:4.0%} {msg}", flush=True)
        set_status(run_id, progress=p, message=msg)

    step(0.02, "searching Sentinel-1 passes")
    post, pre = choose_passes(bbox, post_date, post_scene_id)
    grid = make_grid(bbox)
    with db() as c:
        for g in [post, *pre]:
            for it in g.items:
                c.execute(
                    """INSERT INTO scenes (id, collection, platform, orbit_state, relative_orbit, acquired_at, footprint)
                       VALUES (%s, %s, %s, %s, %s, %s, ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326))
                       ON CONFLICT (id) DO NOTHING""",
                    (it.id, g.collection, g.platform, g.orbit_state, g.relative_orbit, it.datetime,
                     json.dumps(it.geometry)),
                )
    set_status(run_id, post_scene_id=post.ids[0], pre_scene_ids=[g.ids[0] for g in pre], acquired_at=post.acquired)

    step(0.08, f"loading post pass {post.acquired:%Y-%m-%d %H:%M} ({post.collection}, {post.platform})")
    post_db = load_pass(post, grid)
    step(0.18, f"loading {len(pre)} baseline passes")
    pre_stack = [load_pass(g, grid) for g in pre]
    pre_db = nanmedian_stack(pre_stack)
    pre_dates = [g.acquired.date() for g in pre]
    pre_mid = pre_dates[len(pre_dates) // 2]
    coreg = None
    if post.collection == "sentinel-1-grd":
        step(0.26, "co-registering GRD fast-path image to the RTC baseline")
        post_db, coreg = coregister(post_db, pre_db)

    step(0.30, "loading Copernicus DEM (slope) and JRC permanent water")
    dem = load_static("cop-dem-glo-30", "data", grid)
    slope = slope_degrees(dem)
    jrc = load_static("jrc-gsw", "occurrence", grid, resampling="nearest")
    worldcover = load_static("esa-worldcover", "map", grid, resampling="nearest")

    step(0.38, "OlmoEarth embeddings (post)")
    device = pick_device()
    enc = OlmoEarthS1Encoder()
    emb_post = enc.encode_raster(post_db[None], [post.acquired.date()])[0]
    step(0.52, "OlmoEarth embeddings (baseline)")
    emb_pre = enc.encode_raster(pre_db[None], [pre_mid])[0]

    step(0.62, "classifier head inference")
    head, meta = load_head(settings.head_checkpoint, device)
    prob_post = predict_water(head, emb_post, post_db, device)
    prob_pre = predict_water(head, emb_pre, pre_db, device)

    step(0.72, "change detection + physics/XAI gate")
    valid = np.isfinite(post_db[..., 0]) & np.isfinite(pre_db[..., 0])
    post_f, pre_f = lee_filter(post_db[..., 0]), lee_filter(pre_db[..., 0])
    delta = post_f - pre_f
    thr = settings.water_threshold
    water_post = (prob_post > thr) & valid
    permanent = np.nan_to_num(jrc) >= settings.permanent_water_occurrence
    water_pre = (prob_pre > thr) | permanent
    candidate = water_post & ~water_pre
    pass_delta = delta < settings.delta_db_threshold
    pass_slope = slope < settings.max_slope_deg
    high = candidate & pass_delta & pass_slope & (prob_post > 0.7)
    medium = candidate & pass_slope & (pass_delta | (prob_post > 0.85)) & ~high
    flood_cls = np.zeros(grid.shape, "uint8")
    flood_cls[medium] = 1
    flood_cls[high] = 2
    # morphology: drop speckle-sized blobs, fill pin-holes
    min_px = int(settings.min_polygon_m2 / (10 * 10))
    mask = ndimage.binary_closing(flood_cls > 0, iterations=1)
    lab, n = ndimage.label(mask)
    sizes = ndimage.sum(mask, lab, index=np.arange(1, n + 1))
    keep = np.zeros(n + 1, bool)
    keep[1:] = sizes >= min_px
    mask = keep[lab]
    flood_cls = np.where(mask, np.maximum(flood_cls, 1), 0).astype("uint8")
    flood_cls[mask & high] = 2

    # Possible urban flooding: in built-up areas floodwater creates a double-bounce *increase*
    # in backscatter, invisible to the open-water rules above. Kept as a separate low-confidence class.
    built = worldcover == 50
    win = 11  # ~110 m
    built_share = ndimage.uniform_filter(built.astype("float32"), win)
    inc_share = ndimage.uniform_filter(((delta > settings.urban_delta_db) & valid).astype("float32"), win)
    urban = (built_share > settings.urban_builtup_share) & (inc_share > settings.urban_increase_share) \
        & pass_slope & (flood_cls == 0)
    lab_u, n_u = ndimage.label(urban)
    if n_u:
        sizes_u = ndimage.sum(urban, lab_u, index=np.arange(1, n_u + 1))
        keep_u = np.zeros(n_u + 1, bool)
        keep_u[1:] = sizes_u >= settings.urban_min_m2 / 100
        urban = keep_u[lab_u]
    flood_cls[urban] = 3

    px_km2 = 100 / 1e6
    xai = {
        "candidate_km2": round(float(candidate.sum()) * px_km2, 3),
        "flood_km2": round(float(((flood_cls == 1) | (flood_cls == 2)).sum()) * px_km2, 3),
        "urban_possible_km2": round(float((flood_cls == 3).sum()) * px_km2, 3),
        "builtup_km2": round(float((built & valid).sum()) * px_km2, 3),
        "high_km2": round(float((flood_cls == 2).sum()) * px_km2, 3),
        "rejected_by_physics_km2": round(float((candidate & ~(high | medium)).sum()) * px_km2, 3),
        "rejected_by_slope_km2": round(float((candidate & ~pass_slope).sum()) * px_km2, 3),
        "rejected_by_delta_km2": round(float((candidate & ~pass_delta & ~(prob_post > 0.85)).sum()) * px_km2, 3),
        "permanent_water_km2": round(float((permanent & valid).sum()) * px_km2, 3),
        "pre_existing_water_km2": round(float((water_post & water_pre).sum()) * px_km2, 3),
        "mean_prob_flood": round(float(prob_post[(flood_cls == 1) | (flood_cls == 2)].mean()) if mask.any() else 0, 3),
        "mean_delta_db_flood": round(float(np.nanmean(delta[(flood_cls == 1) | (flood_cls == 2)])) if mask.any() else 0, 2),
        "mean_delta_db_urban": round(float(np.nanmean(delta[flood_cls == 3])) if (flood_cls == 3).any() else 0, 2),
        "physics_agreement": round(float((pass_delta & water_post & ~water_pre).sum() / max(1, candidate.sum())), 3),
        "valid_coverage": round(float(valid.mean()), 3),
        "thresholds": {"prob": thr, "delta_db": settings.delta_db_threshold, "slope_deg": settings.max_slope_deg,
                       "permanent_water_occurrence": settings.permanent_water_occurrence,
                       "urban_delta_db": settings.urban_delta_db, "urban_increase_share": settings.urban_increase_share},
    }

    step(0.80, "writing raster products")
    write_cog(out_dir / "flood_probability.tif", (prob_post * 100).round(), grid, "uint8")
    write_cog(out_dir / "flood_class.tif", flood_cls, grid, "uint8", nodata=255)
    write_cog(out_dir / "delta_db.tif", np.nan_to_num(delta, nan=-9999), grid, "float32", nodata=-9999)
    corners = to_web_png(out_dir / "sar_post.png", post_f, grid, gray(-25, 0))
    to_web_png(out_dir / "sar_pre.png", pre_f, grid, gray(-25, 0))
    to_web_png(out_dir / "probability.png", np.where(valid, prob_post, np.nan), grid, blue_ramp)
    to_web_png(out_dir / "change.png", np.where(valid, delta, np.nan), grid, diverging)

    step(0.86, "vectorising flood extent")
    rows = []
    for cls_mask, kind in (((flood_cls == 1) | (flood_cls == 2), "open"), (flood_cls == 3, "urban")):
        comp, ncomp = ndimage.label(cls_mask)
        if not ncomp:
            continue
        idx = np.arange(1, ncomp + 1)
        mprob = ndimage.mean(prob_post, comp, idx)
        mdelta = ndimage.mean(np.nan_to_num(delta), comp, idx)
        hshare = ndimage.mean((flood_cls == 2).astype("float32"), comp, idx)
        polys: dict[int, list] = {}
        for geom, val in shapes(comp.astype("int32"), mask=comp > 0, transform=grid.transform, connectivity=8):
            polys.setdefault(int(val), []).append(shape(geom))
        for cid, parts in polys.items():
            mp = MultiPolygon([p for p in parts if p.geom_type == "Polygon"]).buffer(0).simplify(5)
            if mp.is_empty:
                continue
            conf = "urban" if kind == "urban" else ("high" if hshare[cid - 1] >= 0.5 else "medium")
            g4326 = transform_geom(grid.crs, "EPSG:4326", mp.__geo_interface__)
            rows.append((run_id, conf, float(mprob[cid - 1]), float(mdelta[cid - 1]), float(mp.area), json.dumps(g4326)))

    step(0.90, f"publishing {len(rows)} flood polygons to PostGIS")
    with db() as c:
        c.execute("DELETE FROM flood_polygons WHERE run_id = %s", (run_id,))
        with c.cursor() as cur:
            cur.executemany(
                """INSERT INTO flood_polygons (run_id, confidence, mean_prob, mean_delta_db, area_m2, geom)
                   VALUES (%s, %s, %s, %s, %s, ST_Multi(ST_CollectionExtract(ST_MakeValid(
                       ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)), 3)))""",
                rows,
            )
        products = {
            "corners": corners,
            "layers": {k: f"run_{run_id}/{k}.png" for k in ("sar_post", "sar_pre", "probability", "change")},
            "rasters": {k: f"run_{run_id}/{k}.tif" for k in ("flood_probability", "flood_class", "delta_db")},
        }
        model_name = f"{meta['encoder'].lower()}+{meta['kind']}"
        processing = {
            "post": {"collection": post.collection, "platform": post.platform, "acquired": post.acquired.isoformat(),
                     "orbit": post.orbit_state, "relative_orbit": post.relative_orbit, "coverage": round(post.coverage, 3)},
            "baseline": {"n": len(pre), "dates": [d.isoformat() for d in pre_dates]},
            "coregistration": coreg,
            "grid": {"crs": grid.crs, "res_m": 10, "width": grid.width, "height": grid.height},
            "head_metrics": meta.get("results", {}).get("test", {}).get("model"),
        }
        c.execute(
            """UPDATE flood_runs SET model = %s, products = %s, bbox = %s,
                   metrics = metrics || %s WHERE id = %s""",
            (model_name, json.dumps(products), list(bbox),
             json.dumps({"xai": xai, "processing": processing}), run_id),
        )
        step(0.93, "PostGIS impact analytics (buildings, population, roads, facilities)")
        impact = c.execute("SELECT compute_impact(%s)", (run_id,)).fetchone()[0]
        step(0.97, "PostGIS risk index (500 m hex grid + districts)")
        risk = c.execute("SELECT compute_risk(%s)", (run_id,)).fetchone()[0]
        elapsed = time.time() - t0
        latency_h = (dt.datetime.now(dt.timezone.utc) - post.acquired).total_seconds() / 3600
        c.execute(
            """UPDATE flood_runs SET status = 'succeeded', progress = 1, message = 'done', finished_at = now(),
                   metrics = metrics || %s WHERE id = %s""",
            (json.dumps({"timing": {"processing_s": round(elapsed, 1), "hours_since_acquisition": round(latency_h, 1)}}),
             run_id),
        )
    print(f"[run {run_id}] done in {elapsed:.0f}s  impact={impact} risk={risk}", flush=True)
    return {"impact": impact, "risk": risk, "xai": xai}


def execute(run_id: int) -> None:
    set_status(run_id, status="running", started_at=dt.datetime.now(dt.timezone.utc), progress=0.0, message="starting")
    try:
        run_pipeline(run_id)
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        first = (str(exc).strip().splitlines() or [""])[0]
        set_status(run_id, status="failed", message=f"{type(exc).__name__}: {first}"[:300],
                   finished_at=dt.datetime.now(dt.timezone.utc))
        raise


def create_run(aoi_slug: str, post_date: dt.date | None, event: str | None, trigger: str = "manual",
               post_scene_id: str | None = None) -> int:
    """Queue a run. ``post_scene_id`` must already exist in ``scenes`` (the NRT poller inserts it)."""
    with db() as c:
        row = c.execute(
            """INSERT INTO flood_runs (aoi_id, event_name, trigger, post_date, post_scene_id, status, priority)
               SELECT id, %s, %s, %s, %s, 'queued', %s FROM aois WHERE slug = %s RETURNING id""",
            (event, trigger, post_date, post_scene_id, {"nrt": 0, "backfill": 2, "event": 3}.get(trigger, 1), aoi_slug),
        ).fetchone()
    if row is None:
        raise ValueError(f"unknown AOI {aoi_slug!r}")
    return row[0]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=int)
    ap.add_argument("--aoi")
    ap.add_argument("--date", type=dt.date.fromisoformat)
    ap.add_argument("--event")
    a = ap.parse_args()
    run_id = a.run or create_run(a.aoi, a.date, a.event)
    execute(run_id)


if __name__ == "__main__":
    main()
