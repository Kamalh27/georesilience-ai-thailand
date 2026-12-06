"""Load reference & exposure layers for Thailand into PostGIS.

    python scripts/load_context.py all            # everything below
    python scripts/load_context.py admin          # geoBoundaries ADM1/ADM2 (CC-BY 4.0)
    python scripts/load_context.py aois           # default monitored AOIs
    python scripts/load_context.py worldpop       # WorldPop 2025 constrained 100 m (CC-BY 4.0)
    python scripts/load_context.py overture       # Overture buildings, roads, facilities (ODbL / CDLA)

Overture buildings merge Google Open Buildings, Microsoft and OSM footprints, so this
replaces the plan's separate Google Open Buildings V3 download with a single source.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import duckdb
import geopandas as gpd
import psycopg
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from floodml.aois import DEFAULT_AOIS, bbox_wkt  # noqa: E402
from floodml.config import settings  # noqa: E402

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
                    from shapely.geometry import MultiPolygon

                    g = MultiPolygon([g])
                elif g.geom_type == "GeometryCollection":
                    from shapely.geometry import MultiPolygon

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
                """INSERT INTO aois (slug, name, name_th, description, geom, active)
                   VALUES (%s, %s, %s, %s, ST_GeomFromText(%s, 4326), %s)
                   ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name, name_th = EXCLUDED.name_th,
                     description = EXCLUDED.description, geom = EXCLUDED.geom""",
                (a["slug"], a["name"], a["name_th"], a["description"], bbox_wkt(a["bbox"]), a["active"]),
            )
    print(f"AOIs: {len(DEFAULT_AOIS)}", flush=True)


def aoi_bboxes() -> list[tuple[str, list[float]]]:
    with conn() as c:
        rows = c.execute(
            "SELECT slug, ST_XMin(geom), ST_YMin(geom), ST_XMax(geom), ST_YMax(geom) FROM aois ORDER BY id"
        ).fetchall()
    return [(r[0], [r[1], r[2], r[3], r[4]]) for r in rows]


# ----------------------------------------------------------------------------- worldpop
def load_worldpop() -> None:
    src = download(WORLDPOP_URL, raw_dir() / Path(WORLDPOP_URL).name)
    with conn() as c:
        c.execute("TRUNCATE worldpop")
    for slug, (x0, y0, x1, y1) in aoi_bboxes():
        pad = 0.02
        with tempfile.TemporaryDirectory() as td:
            clip = Path(td) / f"wp_{slug}.tif"
            subprocess.run(
                ["gdal_translate", "-q", "-projwin", str(x0 - pad), str(y1 + pad), str(x1 + pad), str(y0 - pad),
                 "-co", "COMPRESS=DEFLATE", str(src), str(clip)],
                check=True,
            )
            sql = subprocess.run(
                ["raster2pgsql", "-a", "-s", "4326", "-t", "100x100", "-N", "-99999", str(clip), "worldpop"],
                check=True, capture_output=True,
            ).stdout
            subprocess.run(["psql", settings.database_url, "-q", "-v", "ON_ERROR_STOP=1"], input=sql, check=True)
        print(f"WorldPop clipped & loaded for {slug}", flush=True)
    with conn() as c:
        n = c.execute("SELECT count(*) FROM worldpop").fetchone()[0]
        c.execute("ANALYZE worldpop")
    print(f"WorldPop tiles: {n}", flush=True)


# ----------------------------------------------------------------------------- overture
def duck() -> duckdb.DuckDBPyConnection:
    d = duckdb.connect()
    for ext in ("httpfs", "spatial"):
        d.install_extension(ext)
        d.load_extension(ext)
    d.execute("SET s3_region='us-west-2'")
    return d


def _bbox_where(b: list[float]) -> str:
    x0, y0, x1, y1 = b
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


def load_overture(parts: str = "buildings,roads,facilities", slugs: str = "") -> None:
    """Overture exposure layers. Resumable: ``overture facilities hat-yai,mae-sai``."""
    want = set(parts.split(","))
    only = set(filter(None, slugs.split(",")))
    d = duck()
    with conn() as c:
        for slug, b in aoi_bboxes():
            if only and slug not in only:
                continue
            where = _bbox_where(b)
            if "buildings" in want:
                q = f"""
                    SELECT id, sources[1].dataset AS src, class, ST_AsHEXWKB(geometry) AS wkb
                    FROM read_parquet('{OVERTURE}/theme=buildings/type=building/*', hive_partitioning=1)
                    WHERE {where} AND ST_GeometryType(geometry) IN ('POLYGON', 'MULTIPOLYGON')
                """
                n = _copy(c, "buildings", ["source_id", "source", "class", "geom"], d.execute(q).fetchall(),
                          geom_wrap="ST_GeometryN(ST_Multi({}), 1)")
                print(f"[{slug}] buildings {n}", flush=True)
            if "roads" in want:
                q = f"""
                    SELECT id, class, names.primary AS name, ST_AsHEXWKB(geometry) AS wkb
                    FROM read_parquet('{OVERTURE}/theme=transportation/type=segment/*', hive_partitioning=1)
                    WHERE {where} AND subtype = 'road' AND ST_GeometryType(geometry) = 'LINESTRING'
                      AND class NOT IN ('footway', 'steps', 'path', 'cycleway', 'pedestrian', 'bridleway')
                """
                n = _copy(c, "roads", ["source_id", "class", "name", "geom"], d.execute(q).fetchall())
                print(f"[{slug}] roads {n}", flush=True)
            if "facilities" in want:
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
                n = _copy(c, "facilities", ["source_id", "category", "subtype", "name", "geom"], fac)
                print(f"[{slug}] facilities {n}", flush=True)
        c.execute("ANALYZE buildings; ANALYZE roads; ANALYZE facilities;")


def main(step: str = "all", *args: str) -> None:
    steps = {"admin": load_admin, "aois": load_aois, "worldpop": load_worldpop, "overture": load_overture}
    for name, fn in steps.items():
        if step in ("all", name):
            fn(*args) if step == name else fn()


if __name__ == "__main__":
    main(*sys.argv[1:])
