"""Sentinel-1 / DEM / permanent-water access via STAC (Microsoft Planetary Computer by default).

Two Sentinel-1 paths:

* RTC  (sentinel-1-rtc): radiometrically terrain-corrected gamma0, analysis-ready. Preferred,
       but published days after acquisition.
* GRD  (sentinel-1-grd): the fast path for near-real-time. Calibrated here to sigma0 with the
       product's own calibration LUT and geocoded with its GCPs (no terrain flattening, which
       is acceptable on the flat flood plains this is used for; the slope mask removes the rest).

Everything is returned on one common grid: the AOI's UTM zone (47N = EPSG:32647 for most of
Thailand, 48N east of 102°E), 10 m, AOI-aligned.
"""

from __future__ import annotations

import datetime as dt
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import numpy as np
import planetary_computer as pc
import pystac
import pystac_client
import rasterio
import requests
from affine import Affine
from odc.geo.geobox import GeoBox
from odc.stac import load as odc_load
from rasterio.control import GroundControlPoint
from rasterio.crs import CRS
from rasterio.warp import Resampling, reproject, transform_bounds
from scipy.interpolate import RegularGridInterpolator
from shapely.geometry import box, shape

from .config import settings

GRID_CRS = "EPSG:32647"  # default (UTM 47N); make_grid picks the AOI's own zone


def utm_crs(bbox4326) -> str:
    """WGS 84 / UTM zone of the bbox centre (north or south)."""
    lon = (bbox4326[0] + bbox4326[2]) / 2
    lat = (bbox4326[1] + bbox4326[3]) / 2
    zone = min(60, max(1, int((lon + 180) // 6) + 1))
    return f"EPSG:{(32600 if lat >= 0 else 32700) + zone}"
# GDAL geolocation method for GRD GCPs: thin-plate spline follows the dense-enough GCP grid
# far better than a single polynomial over a 250 km scene.
_SRC_METHOD: str | None = None  # "GCP_TPS" tested: worse than polynomial (corr 0.75 vs 0.87 after shift)
RES = 10.0


@dataclass
class Grid:
    crs: str
    transform: Affine
    width: int
    height: int
    bbox4326: tuple[float, float, float, float]

    @property
    def geobox(self) -> GeoBox:
        return GeoBox((self.height, self.width), self.transform, self.crs)

    @property
    def shape(self) -> tuple[int, int]:
        return self.height, self.width


def make_grid(bbox4326: list[float] | tuple[float, ...]) -> Grid:
    crs = utm_crs(bbox4326)
    x0, y0, x1, y1 = transform_bounds("EPSG:4326", crs, *bbox4326)
    x0, y1 = np.floor(x0 / RES) * RES, np.ceil(y1 / RES) * RES
    w, h = int(np.ceil((x1 - x0) / RES)), int(np.ceil((y1 - y0) / RES))
    w, h = w - w % 4, h - h % 4  # multiple of the OlmoEarth patch size
    return Grid(crs, Affine(RES, 0, x0, 0, -RES, y1), w, h, tuple(bbox4326))


def catalog() -> pystac_client.Client:
    return pystac_client.Client.open(settings.stac_url, modifier=pc.sign_inplace)


@dataclass
class SceneGroup:
    """All frames of one satellite pass (same day, same relative orbit) over the AOI."""

    collection: str
    items: list[pystac.Item]
    acquired: dt.datetime
    platform: str
    orbit_state: str
    relative_orbit: int
    coverage: float = 0.0
    ids: list[str] = field(default_factory=list)


def search_passes(
    bbox: list[float], start: dt.date, end: dt.date, collection: str | None = None, min_coverage: float = 0.3
) -> list[SceneGroup]:
    collection = collection or settings.s1_collection
    items = list(
        catalog().search(collections=[collection], bbox=bbox, datetime=f"{start.isoformat()}/{end.isoformat()}",
                         query={"sar:instrument_mode": {"eq": "IW"}}).items()
    )
    aoi = box(*bbox)
    groups: dict[tuple, SceneGroup] = {}
    for it in items:
        if collection == "sentinel-1-grd" and "1SDV" not in it.id:  # need dual-pol VV+VH
            continue
        if not {"vv", "vh"} <= set(it.assets):  # some RTC items are VV-only or HH/HV
            continue
        key = (it.datetime.date(), it.properties.get("sat:relative_orbit"))
        g = groups.get(key)
        if g is None:
            g = groups[key] = SceneGroup(
                collection, [], it.datetime, it.properties.get("platform", ""),
                it.properties.get("sat:orbit_state", ""), int(it.properties.get("sat:relative_orbit") or 0),
            )
        if it.id not in g.ids:
            g.items.append(it)
            g.ids.append(it.id)
    out = []
    for g in groups.values():
        fp = shape(g.items[0].geometry)
        for it in g.items[1:]:
            fp = fp.union(shape(it.geometry))
        g.coverage = float(fp.intersection(aoi).area / aoi.area)
        if g.coverage >= min_coverage:
            out.append(g)
    return sorted(out, key=lambda g: g.acquired, reverse=True)


# ----------------------------------------------------------------------------- loading
def _to_db(lin: np.ndarray) -> np.ndarray:
    lin = np.where(np.isfinite(lin) & (lin > 0), lin, np.nan)
    return (10 * np.log10(lin)).astype("float32")


def load_rtc(group: SceneGroup, grid: Grid) -> np.ndarray:
    """-> [H, W, 2] (VV, VH) gamma0 in dB, NaN = nodata."""
    items = []
    for it in group.items:  # some 2026 RTC items tag VH as ["data", "overview"]; odc-stac then hides the band
        it = it.clone()
        for k in ("vv", "vh"):
            it.assets[k].roles = ["data"]
        items.append(it)
    ds = odc_load(items, bands=["vv", "vh"], geobox=grid.geobox, groupby="solar_day",
                  resampling="bilinear", dtype="float32", nodata=0, pool=8)
    vv = ds["vv"].isel(time=0).values
    vh = ds["vh"].isel(time=0).values
    return np.stack([_to_db(vv), _to_db(vh)], -1)


def _calibration_lut(xml_href: str, shape_rc: tuple[int, int]):
    root = ET.fromstring(requests.get(pc.sign(xml_href), timeout=120).content)
    lines, pixels, vals = [], None, []
    for v in root.iter("calibrationVector"):
        lines.append(int(v.find("line").text))
        px = np.array(v.find("pixel").text.split(), dtype="float64")
        sg = np.array(v.find("sigmaNought").text.split(), dtype="float64")
        if pixels is None:
            pixels = px
        vals.append(np.interp(pixels, px, sg))
    return RegularGridInterpolator((np.array(lines, "float64"), pixels), np.array(vals),
                                   bounds_error=False, fill_value=None)


def _grd_band_to_grid(item: pystac.Item, pol: str, grid: Grid) -> np.ndarray:
    href = pc.sign(item.assets[pol].href)
    with rasterio.open(href) as src:
        gcps, gcrs = src.gcps
        # pixel window that covers the AOI: invert the GCP mapping with a fitted affine
        src_rc = np.array([[g.row, g.col] for g in gcps])
        src_xy = np.array([[g.x, g.y] for g in gcps])
        A = np.c_[src_xy, np.ones(len(src_xy))]
        coef, *_ = np.linalg.lstsq(A, src_rc, rcond=None)
        x0, y0, x1, y1 = grid.bbox4326
        corners = np.array([[x0, y0, 1], [x0, y1, 1], [x1, y0, 1], [x1, y1, 1]]) @ coef
        pad = 400
        r0 = int(max(0, corners[:, 0].min() - pad)); r1 = int(min(src.height, corners[:, 0].max() + pad))
        c0 = int(max(0, corners[:, 1].min() - pad)); c1 = int(min(src.width, corners[:, 1].max() + pad))
        if r1 <= r0 or c1 <= c0:
            return np.full(grid.shape, np.nan, "float32")
        win = rasterio.windows.Window(c0, r0, c1 - c0, r1 - r0)
        dn = src.read(1, window=win).astype("float32")
    # radiometric calibration: sigma0 = DN^2 / A_sigma^2
    lut = _calibration_lut(item.assets[f"schema-calibration-{pol}"].href, dn.shape)
    rr, cc = np.meshgrid(np.arange(r0, r1, 16), np.arange(c0, c1, 16), indexing="ij")
    coarse = lut(np.stack([rr.ravel(), cc.ravel()], -1)).reshape(rr.shape)
    full = np.asarray(
        RegularGridInterpolator((np.arange(r0, r1, 16), np.arange(c0, c1, 16)), coarse,
                                bounds_error=False, fill_value=None)(
            np.stack(np.meshgrid(np.arange(r0, r1), np.arange(c0, c1), indexing="ij"), -1).reshape(-1, 2)
        )
    ).reshape(dn.shape)
    sigma0 = np.where(dn > 0, dn**2 / np.maximum(full, 1e-6) ** 2, np.nan).astype("float32")
    # geocode with the product GCPs, shifted into the window
    wgcps = [GroundControlPoint(row=g.row - r0, col=g.col - c0, x=g.x, y=g.y, z=g.z) for g in gcps]
    dst = np.full(grid.shape, np.nan, "float32")
    extra = {"SRC_METHOD": _SRC_METHOD} if _SRC_METHOD else {}
    reproject(sigma0, dst, gcps=wgcps, src_crs=gcrs or CRS.from_epsg(4326), dst_transform=grid.transform,
              dst_crs=grid.crs, resampling=Resampling.bilinear, src_nodata=np.nan, dst_nodata=np.nan, **extra)
    return dst


def load_grd(group: SceneGroup, grid: Grid) -> np.ndarray:
    """GRD fast path -> [H, W, 2] sigma0 dB (calibrated + GCP-geocoded), NaN = nodata."""
    out = np.full((*grid.shape, 2), np.nan, "float32")
    for it in group.items:
        for i, pol in enumerate(("vv", "vh")):
            band = _grd_band_to_grid(it, pol, grid)
            fill = np.isnan(out[..., i]) & np.isfinite(band)
            out[..., i][fill] = band[fill]
    return np.stack([_to_db(out[..., 0]), _to_db(out[..., 1])], -1)


def _cache_path(kind: str, key: str, grid: Grid):
    import hashlib

    h = hashlib.sha1(f"{kind}|{key}|{grid.crs}|{tuple(grid.transform)}|{grid.shape}".encode()).hexdigest()[:16]
    d = settings.data_dir / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{kind}_{h}.npy"


def load_pass(group: SceneGroup, grid: Grid) -> np.ndarray:
    """Load (and cache on disk) one pass on the common grid."""
    path = _cache_path(group.collection, ",".join(sorted(group.ids)), grid)
    if path.exists():
        return np.load(path)
    arr = load_rtc(group, grid) if group.collection == "sentinel-1-rtc" else load_grd(group, grid)
    np.save(path, arr)
    return arr


def load_static(collection: str, asset: str, grid: Grid, resampling: str = "bilinear") -> np.ndarray:
    path = _cache_path(f"{collection}-{asset}", resampling, grid)
    if path.exists():
        return np.load(path)
    arr = _load_static(collection, asset, grid, resampling)
    np.save(path, arr)
    return arr


def _load_static(collection: str, asset: str, grid: Grid, resampling: str) -> np.ndarray:
    x0, y0, x1, y1 = grid.bbox4326
    items = list(catalog().search(collections=[collection], bbox=[x0, y0, x1, y1]).items())
    if collection == "esa-worldcover":  # 2020 and 2021 editions overlap; use the newest only
        newest = max(it.id.split("_")[3] for it in items)
        items = [it for it in items if it.id.split("_")[3] == newest]
    if not items:
        return np.full(grid.shape, np.nan, "float32")
    ds = odc_load(items, bands=[asset], geobox=grid.geobox, resampling=resampling, dtype="float32",
                  groupby="solar_day", pool=8)
    arr = ds[asset].max("time") if "time" in ds[asset].dims else ds[asset]
    return arr.values.astype("float32")


def slope_degrees(dem: np.ndarray, res: float = RES) -> np.ndarray:
    gy, gx = np.gradient(np.nan_to_num(dem, nan=float(np.nanmedian(dem))), res)
    return np.degrees(np.arctan(np.hypot(gx, gy))).astype("float32")


def coregister(post_db: np.ndarray, ref_db: np.ndarray, max_size: int = 2048) -> tuple[np.ndarray, dict]:
    """Align a GRD fast-path image to the RTC baseline and remove the sigma0/gamma0 offset.

    GCP geocoding of GRD leaves a near-constant offset (Hat Yai test: 1.8 / 8.4 px, ~85 m;
    correlation with RTC rises from 0.39 to 0.88 after correction). The offset is estimated with
    sub-pixel phase correlation on VV; radiometric bias is the median difference over stable,
    non-water land (both images > -15 dB, so flooded pixels do not bias it).
    """
    from scipy import ndimage
    from skimage.registration import phase_cross_correlation

    def fill(x):
        return np.where(np.isfinite(x), x, np.nanmedian(x))

    h, w = ref_db.shape[:2]
    cy, cx, s = h // 2, w // 2, min(max_size, h, w) // 2
    win = (slice(cy - s, cy + s), slice(cx - s, cx + s))
    ref_w, post_w = fill(ref_db[..., 0][win]), fill(post_db[..., 0][win])
    shift, _, _ = phase_cross_correlation(ref_w, post_w, upsample_factor=10)

    def corr(a, b):
        return float(np.corrcoef(a.ravel(), b.ravel())[0, 1])

    r_before = corr(ref_w, post_w)
    r_after = corr(ref_w, ndimage.shift(post_w, shift, order=1, mode="nearest"))
    if r_after < r_before:  # registration made it worse (e.g. featureless scene): keep the GCP geocoding
        shift = np.zeros(2)
        r_after = r_before
    out = np.empty_like(post_db)
    valid = ndimage.shift(np.isfinite(post_db[..., 0]).astype("float32"), shift, order=0, cval=0) > 0.5
    bias = []
    for i in range(post_db.shape[-1]):
        band = ndimage.shift(fill(post_db[..., i]), shift, order=1, mode="nearest")
        band[~valid] = np.nan
        land = np.isfinite(band) & np.isfinite(ref_db[..., i]) & (ref_db[..., 0] > -15) & (band > -15 if i == 0 else True)
        b = float(np.median(band[land] - ref_db[..., i][land])) if land.any() else 0.0
        out[..., i] = band - b
        bias.append(round(b, 2))
    return out, {"shift_px": [round(float(v), 2) for v in shift], "bias_db": bias,
                 "corr_before": round(r_before, 3), "corr_after": round(r_after, 3)}
