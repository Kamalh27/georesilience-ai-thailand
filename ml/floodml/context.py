"""Reference & exposure layers in PostGIS, loadable per AOI (used by the worker and the CLI).

* admin units  - geoBoundaries ADM1/ADM2 for all of Thailand (CC-BY 4.0), loaded once
* WorldPop     - 2025 constrained 100 m (CC-BY 4.0): populated pixels stored as vector squares
                 (worldpop_px), read with rasterio. No raster support is needed in PostgreSQL.
* Overture     - buildings, roads, facilities (ODbL / CDLA) for the AOI bbox

Overture buildings merge Google Open Buildings, Microsoft and OSM footprints, so this
replaces the plan's separate Google Open Buildings V3 download with a single source.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
import psycopg
import requests

from .aois import DEFAULT_AOIS, bbox_wkt
from .config import settings

OVERTURE_RELEASE = "2026-11-18.0"
OVERTURE = f"s3://overturemaps-us-west-2/release/{OVERTURE_RELEASE}"
WORLDPOP_URL = (
    "https://data.worldpop.org/GIS/Population/Global_2015_2030/R2025A/2025/THA/v1/100m/"
    "constrained/tha_pop_2025_CN_100m_R2025A_v1.tif"
)

HEALTH = {"hospital", "clinic", "medical_center", "emergency_room", "community_health_center",
          "general_hospital", "public_health_clinic", "urgent_care_clinic", "health_center"}
EDUCATION = {"school", "elementary_school", "middle_school", "high_school", "college_university",
             "education", "public_school", "preschool", "kindergarten"}
EMERGENCY = {"fire_station", "police_station", "fire_department", "disaster_relief_services",
             "emergency_service", "community_center"}

Report = Callable[[float, str], None]


def _noop(_p: float, msg: str) -> None:
    print(msg, flush=True)


def conn() -> psycopg.Connection:
    return psycopg.connect(settings.database_url, autocommit=True)


def raw_dir() -> Path:
    d = settings.data_dir / "raw"
    d.mkdir(parents=True, exist_ok=True)
    return d


def download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    print(f"download {url}", flush=True)
    with requests.get(url, stream=True, timeout=300) as r:
        r.raise_for_status()
        tmp = dest.with_suffix(".part")
        with open(tmp, "wb") as fh:
            for chunk in r.iter_content(1 << 20):
                fh.write(chunk)
        tmp.rename(dest)
    return dest


# ----------------------------------------------------------------------------- admin
def load_admin() -> None:
    import geopandas as gpd
    from shapely.geometry import MultiPolygon

    with conn() as c:
        for level in (1, 2):
            meta = requests.get(f"https://www.geoboundaries.org/api/current/gbOpen/THA/ADM{level}/", timeout=60).json()
            path = download(meta["gjDownloadURL"], raw_dir() / f"geoBoundaries-THA-ADM{level}.geojson")
            gdf = gpd.read_file(path).to_crs(4326)
            gdf["geometry"] = gdf.geometry.make_valid()
            rows = []
            for _, r in gdf.iterrows():
                g = r.geometry
                if g.geom_type == "Polygon":
                    g = MultiPolygon([g])
                elif g.geom_type == "GeometryCollection":
                    g = MultiPolygon([p for p in g.geoms if p.geom_type == "Polygon"])
                rows.append((level, r["shapeID"], r["shapeName"], g.wkb_hex))
            c.execute("DELETE FROM admin_units WHERE level = %s", (level,))
            with c.cursor() as cur:
                cur.executemany(
                    "INSERT INTO admin_units (level, code, name, geom) "
                    "VALUES (%s, %s, %s, ST_Multi(ST_GeomFromWKB(decode(%s, 'hex'), 4326)))",
                    rows,
                )
            print(f"ADM{level}: {len(rows)} units", flush=True)
        # Thai district names (backend/sql/003_thai_names.sql) need the units to exist first.
        for cand in (Path(__file__).resolve().parents[2] / "backend" / "sql", Path("/app/sql")):
            f = cand / "003_thai_names.sql"
            if f.exists():
                c.execute(f.read_text())
                break
        c.execute(
            """UPDATE admin_units d SET parent_code = p.code
               FROM admin_units p
               WHERE d.level = 2 AND p.level = 1 AND ST_Intersects(p.geom, ST_PointOnSurface(d.geom))"""
        )


# ----------------------------------------------------------------------------- aois
def load_aois() -> None:
    with conn() as c:
        for a in DEFAULT_AOIS:
            c.execute(
                """INSERT INTO aois (slug, name, name_th, description, geom, active, monitor_start, backfilled_at)
                   VALUES (%s, %s, %s, %s, ST_GeomFromText(%s, 4326), %s, CURRENT_DATE, now())
                   ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name, name_th = EXCLUDED.name_th,
                     description = EXCLUDED.description, geom = EXCLUDED.geom""",
                (a["slug"], a["name"], a["name_th"], a["description"], bbox_wkt(a["bbox"]), a["active"]),
            )
    print(f"AOIs: {len(DEFAULT_AOIS)}", flush=True)


def aoi_bboxes(slugs: set[str] | None = None) -> list[tuple[str, list[float]]]:
    with conn() as c:
        rows = c.execute(
            "SELECT slug, ST_XMin(geom), ST_YMin(geom), ST_XMax(geom), ST_YMax(geom) FROM aois ORDER BY id"
        ).fetchall()
    return [(r[0], [r[1], r[2], r[3], r[4]]) for r in rows if not slugs or r[0] in slugs]


# ----------------------------------------------------------------------------- worldpop
def worldpop_pixels(src, bbox: list[float], pad: float = 0.02):
    """Populated pixels of an open WorldPop dataset touching ``bbox`` (+ ``pad`` degrees) as
    ``(cell, people, xmin, ymin, xmax, ymax)``; ``cell`` = "row_col" in the dataset's own grid."""
    from rasterio.windows import from_bounds

    x0, y0, x1, y1 = bbox
    win = from_bounds(x0 - pad, y0 - pad, x1 + pad, y1 + pad, src.transform)
    r0, c0 = max(0, int(np.floor(win.row_off))), max(0, int(np.floor(win.col_off)))
    r1 = min(src.height, int(np.ceil(win.row_off + win.height)))
    c1 = min(src.width, int(np.ceil(win.col_off + win.width)))
    if r1 <= r0 or c1 <= c0:
        return
    arr = src.read(1, window=((r0, r1), (c0, c1)))
    t = src.transform
    for r, c in zip(*np.nonzero(arr > 0)):  # nodata (-99999) and empty pixels are skipped
        row, col = r0 + int(r), c0 + int(c)
        left, top = t.c + col * t.a, t.f + row * t.e
        yield f"{row}_{col}", float(arr[r, c]), left, top + t.e, left + t.a, top


def _insert_worldpop(c: psycopg.Connection, slug: str, bbox: list[float]) -> int:
    """Insert the populated pixels touching ``bbox`` on connection ``c``; shared pixels are kept once."""
    import rasterio

    src_path = download(WORLDPOP_URL, raw_dir() / Path(WORLDPOP_URL).name)
    c.execute("CREATE TEMP TABLE IF NOT EXISTS _stage_wp (cell text, pop real, x0 float8, y0 float8, "
              "x1 float8, y1 float8) ON COMMIT DROP")
    c.execute("TRUNCATE _stage_wp")
    with rasterio.open(src_path) as src, c.cursor().copy("COPY _stage_wp FROM STDIN") as cp:
        for row in worldpop_pixels(src, bbox):
            cp.write_row(row)
    n = c.execute(
        """INSERT INTO worldpop_px (cell, pop, geom)
           SELECT cell, pop, ST_MakeEnvelope(x0, y0, x1, y1, 4326) FROM _stage_wp
           ON CONFLICT (cell) DO NOTHING"""
    ).rowcount
    print(f"[{slug}] WorldPop pixels added: {n:,}", flush=True)
    return n


def load_worldpop(slugs: str = "") -> int:
    """Rebuild WorldPop pixels for every AOI, or add those of ``slugs``. One transaction: if
    anything fails the table is left exactly as it was."""
    only = set(filter(None, slugs.split(",")))
    n = 0
    with psycopg.connect(settings.database_url) as c:  # not autocommit: commits at the end of the block
        if not only:
            c.execute("DELETE FROM worldpop_px")
        for slug, b in aoi_bboxes(only or None):
            n += _insert_worldpop(c, slug, b)
    with conn() as c:
        c.execute("ANALYZE worldpop_px")
    return n


def ensure_worldpop(slug: str, bbox: list[float]) -> int:
    """Per-AOI setup: add the pixels of a new area (pixels shared with other areas already exist).
    Returns the number of populated pixels covering the area."""
    with psycopg.connect(settings.database_url) as c:
        _insert_worldpop(c, slug, bbox)
    with conn() as c:
        c.execute("ANALYZE worldpop_px")
        return c.execute("SELECT count(*) FROM worldpop_px WHERE geom && ST_MakeEnvelope(%s, %s, %s, %s, 4326)",
                         tuple(bbox)).fetchone()[0]


# ----------------------------------------------------------------------------- overture
def duck():
    import duckdb

    d = duckdb.connect()
    for ext in ("httpfs", "spatial"):
        d.install_extension(ext)
        d.load_extension(ext)
    d.execute("SET s3_region='us-west-2'")
    d.execute("SET enable_progress_bar = false")
    return d


def _bbox_where(b: list[float]) -> str:
    x0, y0, x1, y1 = (float(v) for v in b)
    return f"bbox.xmin < {x1} AND bbox.xmax > {x0} AND bbox.ymin < {y1} AND bbox.ymax > {y0}"


def _copy(c: psycopg.Connection, table: str, cols: list[str], rows, geom_wrap: str = "{}") -> int:
    """COPY rows (last column = hex WKB) into a text staging table, then cast into ``table``."""
    n = 0
    tmp = f"_stage_{table}"
    c.execute(f"DROP TABLE IF EXISTS {tmp}")
    c.execute(f"CREATE TEMP TABLE {tmp} ({', '.join(f'{x} text' for x in cols)})")
    with c.cursor().copy(f"COPY {tmp} ({', '.join(cols)}) FROM STDIN") as cp:
        for r in rows:
            cp.write_row(r)
            n += 1
    g = f"ST_SetSRID(ST_GeomFromWKB(decode({cols[-1]}, 'hex')), 4326)"
    sel = ", ".join(cols[:-1] + [geom_wrap.format(g)])
    c.execute(
        f"INSERT INTO {table} ({', '.join(cols)}) SELECT {sel} FROM {tmp} "
        "ON CONFLICT (source_id) DO NOTHING"
    )
    return n


def _facility_kind(cat: str, hierarchy: list[str]) -> str | None:
    cat = (cat or "").lower()
    hier = {h.lower() for h in (hierarchy or [])}
    if cat in HEALTH or ("health_care" in hier and ("hospital" in cat or "clinic" in cat)):
        return "health"
    if cat in EDUCATION or ("education" in hier and "school" in cat):
        return "education"
    if cat in EMERGENCY:
        return "emergency"
    return None


def load_overture_bbox(slug: str, b: list[float], parts: set[str] | None = None, report: Report = _noop,
                       p0: float = 0.0, p1: float = 1.0) -> dict[str, int]:
    """Overture buildings / roads / facilities intersecting ``b``; existing features are kept."""
    want = parts or {"buildings", "roads", "facilities"}
    d = duck()
    where = _bbox_where(b)
    counts: dict[str, int] = {}
    order = [p for p in ("buildings", "roads", "facilities") if p in want]
    span = (p1 - p0) / max(1, len(order))
    with conn() as c:
        for i, part in enumerate(order):
            report(p0 + i * span, f"Overture {part} ({OVERTURE_RELEASE})")
            if part == "buildings":
                q = f"""
                    SELECT id, sources[1].dataset AS src, class, ST_AsHEXWKB(geometry) AS wkb
                    FROM read_parquet('{OVERTURE}/theme=buildings/type=building/*', hive_partitioning=1)
                    WHERE {where} AND ST_GeometryType(geometry) IN ('POLYGON', 'MULTIPOLYGON')
                """
                counts[part] = _copy(c, "buildings", ["source_id", "source", "class", "geom"],
                                     d.execute(q).fetchall(), geom_wrap="ST_GeometryN(ST_Multi({}), 1)")
            elif part == "roads":
                q = f"""
                    SELECT id, class, names.primary AS name, ST_AsHEXWKB(geometry) AS wkb
                    FROM read_parquet('{OVERTURE}/theme=transportation/type=segment/*', hive_partitioning=1)
                    WHERE {where} AND subtype = 'road' AND ST_GeometryType(geometry) = 'LINESTRING'
                      AND class NOT IN ('footway', 'steps', 'path', 'cycleway', 'pedestrian', 'bridleway')
                """
                counts[part] = _copy(c, "roads", ["source_id", "class", "name", "geom"], d.execute(q).fetchall())
            else:
                # 2026 schema: basic_category + taxonomy{primary, hierarchy}
                q = f"""
                    SELECT id, basic_category, taxonomy.hierarchy, names.primary, ST_AsHEXWKB(geometry)
                    FROM read_parquet('{OVERTURE}/theme=places/type=place/*', hive_partitioning=1)
                    WHERE {where} AND (confidence IS NULL OR confidence >= 0.5)
                      AND (operating_status IS NULL OR operating_status = 'open')
                """
                fac = []
                for pid, cat, hier, name, wkb in d.execute(q).fetchall():
                    kind = _facility_kind(cat, hier)
                    if kind:
                        fac.append((pid, kind, cat, name, wkb))
                counts[part] = _copy(c, "facilities", ["source_id", "category", "subtype", "name", "geom"], fac)
            print(f"[{slug}] {part} {counts[part]}", flush=True)
            c.execute(f"ANALYZE {part}")
    return counts


def load_overture(parts: str = "buildings,roads,facilities", slugs: str = "") -> None:
    """Overture exposure layers for every AOI. Resumable: ``overture facilities hat-yai,mae-sai``."""
    only = set(filter(None, slugs.split(",")))
    for slug, b in aoi_bboxes(only or None):
        load_overture_bbox(slug, b, set(parts.split(",")))


# ----------------------------------------------------------------------------- one AOI
def setup_aoi(slug: str, bbox: list[float], report: Report = _noop) -> dict:
    """Everything a new monitoring area needs before its first run (DEM, JRC and WorldCover
    are read from STAC per run, admin units already cover the whole country)."""
    counts = load_overture_bbox(slug, bbox, report=report, p0=0.02, p1=0.85)
    report(0.88, "WorldPop 2025 population (100 m)")
    return {**counts, "population_pixels": ensure_worldpop(slug, bbox)}
