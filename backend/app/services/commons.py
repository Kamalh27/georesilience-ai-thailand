"""Open flood photos from Wikimedia Commons for a monitoring area.

Finds geotagged files inside the area whose title or categories mention flooding, that were taken in
the area's monitoring window, and that carry a free licence (CC0, CC BY, CC BY-SA or public domain).
They are stored as *pending* ground reports with author, licence and a link back; the files are not
copied. A moderator verifies them before they count in any comparison.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import html
import logging
import math
import re

import httpx

from ..db import fetch_one, pool

log = logging.getLogger("commons")

API = "https://commons.wikimedia.org/w/api.php"
UA = "GeoResilienceAI-Thailand/0.1 (https://github.com/Kamalh27/georesilience-ai-thailand)"
TILE = 0.1  # degrees; the geosearch API refuses larger boxes
FLOOD = re.compile(r"flood|inundat|น้ำท่วม|อุทกภัย", re.I)
# satellite / aerial images and maps are not ground observations
NOT_GROUND = re.compile(r"satellite|landsat|modis|sentinel|earth observatory|aerial|\bmap\b|แผนที่|ภาพถ่ายดาวเทียม", re.I)
FREE = re.compile(r"^(cc0|cc[ -]by(-sa)?[ -]?\d|public domain|pd)", re.I)
DATE = re.compile(r"(\d{4})[-:/](\d{2})[-:/](\d{2})(?:[ T](\d{2}):(\d{2}))?")
ICT = dt.timezone(dt.timedelta(hours=7))


def tiles(bbox: list[float]) -> list[tuple[float, float, float, float]]:
    """Split a bbox into equal tiles no larger than TILE degrees (counted in whole tiles, so no slivers)."""
    x0, y0, x1, y1 = bbox
    nx, ny = max(1, math.ceil(round((x1 - x0) / TILE, 6))), max(1, math.ceil(round((y1 - y0) / TILE, 6)))
    dx, dy = (x1 - x0) / nx, (y1 - y0) / ny
    return [(round(x0 + i * dx, 6), round(y0 + j * dy, 6), round(x0 + (i + 1) * dx, 6), round(y0 + (j + 1) * dy, 6))
            for j in range(ny) for i in range(nx)]


def strip_html(s: str | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def taken_at(meta: dict) -> dt.datetime | None:
    raw = (meta.get("DateTimeOriginal") or {}).get("value") or ""
    m = DATE.search(strip_html(raw))
    if not m:
        return None
    y, mo, d, hh, mm = m.groups()
    try:
        return dt.datetime(int(y), int(mo), int(d), int(hh or 12), int(mm or 0), tzinfo=ICT)
    except ValueError:
        return None


def candidate(page: dict, geo: dict, start: dt.datetime, end: dt.datetime) -> dict | None:
    """A Commons file -> report fields, or None if it is not a dated, free, flood photo."""
    info = (page.get("imageinfo") or [{}])[0]
    meta = info.get("extmetadata") or {}
    cats = " ".join(c["title"] for c in page.get("categories", []))
    text = page.get("title", "") + " " + cats
    if not FLOOD.search(text) or NOT_GROUND.search(text):
        return None
    lic = strip_html((meta.get("LicenseShortName") or {}).get("value"))
    if not FREE.match(lic):
        return None
    when = taken_at(meta)
    if when is None or not (start <= when <= end):
        return None
    mime = info.get("mime") or ""
    return {
        "source_id": str(page["pageid"]),
        "source_url": info.get("descriptionurl"),
        "author": strip_html((meta.get("Artist") or {}).get("value"))[:200] or None,
        "licence": lic,
        "observed_at": when,
        "lat": geo["lat"],
        "lon": geo["lon"],
        "description": (strip_html((meta.get("ImageDescription") or {}).get("value")) or page["title"])[:500],
        "kind": "video" if mime.startswith("video/") else "image",
        "remote_url": info.get("url"),
        "remote_thumb": info.get("thumburl"),
        "mime": mime,
    }


async def _get(client: httpx.AsyncClient, **params) -> dict:
    r = await client.get(API, params={"action": "query", "format": "json", "formatversion": 2, **params})
    r.raise_for_status()
    d = r.json()
    if "error" in d:
        raise httpx.HTTPError(d["error"].get("info", "Commons API error"))
    return d


async def search(bbox: list[float], start: dt.datetime, end: dt.datetime) -> tuple[int, list[dict]]:
    """Return (geotagged files seen, flood candidates) for a bbox."""
    async with httpx.AsyncClient(timeout=30, headers={"User-Agent": UA}) as client:
        geo: dict[int, dict] = {}
        for x0, y0, x1, y1 in tiles(bbox):
            d = await _get(client, list="geosearch", gsbbox=f"{y1}|{x0}|{y0}|{x1}", gsnamespace=6, gslimit=500)
            for g in d.get("query", {}).get("geosearch", []):
                geo[g["pageid"]] = g
            await asyncio.sleep(0.2)  # be polite to a volunteer-run service
        ids = list(geo)
        out = []
        for i in range(0, len(ids), 50):
            pages: dict[int, dict] = {}
            cont: dict = {}
            while True:  # categories and imageinfo can come back in several continued parts
                d = await _get(client, pageids="|".join(map(str, ids[i:i + 50])), prop="imageinfo|categories",
                               iiprop="url|extmetadata|mime", iiurlwidth=480, clshow="!hidden", cllimit="max",
                               **cont)
                for p in d.get("query", {}).get("pages", []):
                    q = pages.setdefault(p["pageid"], {"pageid": p["pageid"], "title": p.get("title", "")})
                    q.setdefault("categories", []).extend(p.get("categories", []))
                    if p.get("imageinfo"):
                        q["imageinfo"] = p["imageinfo"]
                if "continue" not in d:
                    break
                cont = d["continue"]
                await asyncio.sleep(0.1)
            for pid, p in pages.items():
                if (c := candidate(p, geo[pid], start, end)) is not None:
                    out.append(c)
    return len(ids), out


async def import_for_aoi(slug: str, days: int | None = None) -> dict:
    aoi = await fetch_one(
        """SELECT a.id, a.slug, ARRAY[ST_XMin(a.geom), ST_YMin(a.geom), ST_XMax(a.geom), ST_YMax(a.geom)] AS bbox,
                  LEAST(a.monitor_start, (SELECT min(acquired_at)::date FROM flood_runs f
                                          WHERE f.aoi_id = a.id AND f.status = 'succeeded')) AS start
           FROM aois a WHERE a.slug = %s""",
        (slug,),
    )
    if not aoi:
        raise LookupError(slug)
    end = dt.datetime.now(ICT)
    if days:
        start = end - dt.timedelta(days=days)
    else:
        first = aoi["start"] or (end - dt.timedelta(days=30)).date()
        start = dt.datetime.combine(first, dt.time(), ICT) - dt.timedelta(days=3)
    seen, found = await search(aoi["bbox"], start, end)
    added = 0
    async with pool.connection() as c:
        for f in found:
            row = await (await c.execute(
                """INSERT INTO crowd_reports (source, source_id, source_url, author, licence, observed_at, geom,
                                              location_source, water, description, admin_id, training_ok)
                   SELECT 'wikimedia', %(source_id)s, %(source_url)s, %(author)s, %(licence)s, %(observed_at)s,
                          ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), 4326), 'source', 'unknown', %(description)s,
                          (SELECT id FROM admin_units WHERE level = 2
                             AND ST_Intersects(geom, ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), 4326)) LIMIT 1),
                          true
                   ON CONFLICT (source, source_id) DO NOTHING RETURNING id""",
                f,
            )).fetchone()
            if row:
                added += 1
                await c.execute(
                    """INSERT INTO crowd_media (report_id, kind, remote_url, remote_thumb, mime)
                       VALUES (%s, %s, %s, %s, %s)""",
                    (row["id"], f["kind"], f["remote_url"], f["remote_thumb"], f["mime"]),
                )
    log.info("commons %s: %d geotagged files, %d flood photos in window, %d new", slug, seen, len(found), added)
    return {"area": slug, "from": start.date().isoformat(), "geotagged_files": seen, "flood_photos": len(found),
            "added": added}

