"""Ground reports: people report flooding (or no flooding) at a place and time, with optional photos
or a short video. Open flood photos from Wikimedia Commons can be added per area. A moderator verifies
each report; the worker then compares verified reports with the satellite map of the nearest pass.

Privacy: reporters are anonymous (no name, phone or account), the client address is used only for an
in-memory rate limit, and every file is stripped of metadata. Until verified, a report's text and files
are visible to moderators only.
"""

from __future__ import annotations

import collections
import datetime as dt
import json
import shutil
import time
import uuid
from pathlib import Path
from typing import Literal

import httpx
from fastapi import APIRouter, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..config import settings
from ..security import officer_ok
from ..db import fetch_all, fetch_one, pool
from ..services import commons
from ..services.crowd_media import ICT, Media, MediaError, checks, process

router = APIRouter(tags=["ground reports"])

WATER = ("none", "ankle", "knee", "waist", "chest", "above_head", "unknown")
AGREEMENTS = ("hit", "urban", "miss", "false_alarm", "correct_dry", "no_data")
_recent: dict[str, collections.deque] = collections.defaultdict(collections.deque)


def is_moderator(key: str | None) -> bool:
    return officer_ok(key)


def require_moderator(key: str | None) -> None:
    if not is_moderator(key):
        raise HTTPException(401, "moderation key required")


def _rate_limit(request: Request) -> None:
    # behind Cloudflare the visitor's address is CF-Connecting-IP (X-Forwarded-For can be set by the client)
    ip = (request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for")
          or (request.client.host if request.client else "?")).split(",")[0]
    q, now = _recent[ip.strip()], time.monotonic()
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= settings.crowd_reports_per_hour:
        raise HTTPException(429, "too many reports from this connection; please try again later")
    q.append(now)


async def _read_capped(f: UploadFile) -> bytes:
    cap = max(settings.crowd_max_image_mb, settings.crowd_max_video_mb) * 1024 * 1024
    data = await f.read(cap + 1)
    if len(data) > cap:
        raise HTTPException(413, f"{f.filename}: file too large")
    return data


@router.post("/reports", status_code=201)
async def create_report(
    request: Request,
    lat: float = Form(...),
    lon: float = Form(...),
    observed_at: dt.datetime = Form(...),
    water: str = Form(...),
    consent: bool = Form(...),
    training_ok: bool = Form(False),
    accuracy_m: float | None = Form(None),
    location_source: Literal["gps", "map"] = Form("map"),
    description: str | None = Form(None),
    lang: Literal["th", "en"] | None = Form(None),
    files: list[UploadFile] = File(default=[]),
):
    """Submit a ground report (multipart form). Files: up to 4 photos (JPEG/PNG/WebP) or short videos."""
    if not consent:
        raise HTTPException(422, "please agree to the terms before sending")
    if water not in WATER[:-1]:
        raise HTTPException(422, f"water must be one of {', '.join(WATER[:-1])}")
    if len(files) > settings.crowd_max_files:
        raise HTTPException(422, f"at most {settings.crowd_max_files} files")
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=ICT)
    now = dt.datetime.now(dt.UTC)
    if observed_at > now + dt.timedelta(minutes=10):
        raise HTTPException(422, "the time is in the future")
    if observed_at < now - dt.timedelta(days=settings.crowd_max_age_days):
        raise HTTPException(422, f"reports must be about the last {settings.crowd_max_age_days} days")
    if description and len(description) > 1000:
        raise HTTPException(422, "description is limited to 1,000 characters")
    admin = await fetch_one(
        """SELECT d.id, d.name FROM admin_units d
           WHERE d.level = 2 AND ST_Intersects(d.geom, ST_SetSRID(ST_MakePoint(%s, %s), 4326)) LIMIT 1""",
        (lon, lat),
    )
    if not admin:
        raise HTTPException(422, "the location is outside Thailand")
    _rate_limit(request)

    tmp = settings.crowd_dir / f"tmp-{uuid.uuid4().hex}"
    media: list[Media] = []
    try:
        for i, f in enumerate(files):
            data = await _read_capped(f)
            if not data:
                continue
            try:
                media.append(await process(data, f.content_type, tmp, f"m{i}"))
            except MediaError as exc:
                raise HTTPException(422, f"{f.filename or 'file'}: {exc}") from exc
        chk = checks(lat, lon, observed_at, media)
        async with pool.connection() as c:
            async with c.transaction():
                row = await (await c.execute(
                    """INSERT INTO crowd_reports (source, licence, observed_at, geom, accuracy_m, location_source,
                                                  water, description, lang, admin_id, checks, training_ok)
                       VALUES ('app', 'CC-BY-4.0', %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326), %s, %s, %s, %s, %s,
                               %s, %s, %s) RETURNING id""",
                    (observed_at, lon, lat, accuracy_m, location_source, water, (description or "").strip() or None,
                     lang, admin["id"], json.dumps(chk), training_ok),
                )).fetchone()
                rid = row["id"]
                dupes: set[int] = set()
                for m in media:
                    d = await (await c.execute(
                        """SELECT DISTINCT report_id FROM crowd_media
                           WHERE report_id <> %s AND (sha256 = %s OR (%s::bigint IS NOT NULL AND phash IS NOT NULL
                                 AND bit_count((phash # %s::bigint)::bit(64)) <= 6))""",
                        (rid, m.sha256, m.phash, m.phash),
                    )).fetchall()
                    dupes |= {x["report_id"] for x in d}
                    rel = lambda p: f"{rid}/{Path(p).name}"  # noqa: E731
                    await c.execute(
                        """INSERT INTO crowd_media (report_id, kind, path, thumb_path, mime, bytes, width, height,
                                                    duration_s, sha256, phash)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                        (rid, m.kind, rel(m.path), rel(m.thumb_path), m.mime, m.bytes, m.width, m.height,
                         m.duration_s, m.sha256, m.phash),
                    )
                if dupes:
                    chk["duplicate_of"] = sorted(dupes)
                    await c.execute("UPDATE crowd_reports SET checks = %s WHERE id = %s",
                                    (json.dumps(chk), rid))
                if media:
                    tmp.rename(settings.crowd_dir / str(rid))
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    return {"id": rid, "status": "pending", "district": admin["name"], "checks": chk}


def _shape(r: dict, moderator: bool) -> dict:
    show = moderator or r["status"] == "verified"
    media = []
    for m in r.pop("media") or []:
        if m["remote_url"]:
            media.append({"id": m["id"], "kind": m["kind"], "url": m["remote_url"], "thumb": m["remote_thumb"]})
        else:
            media.append({"id": m["id"], "kind": m["kind"], "url": f"/api/reports/media/{m['id']}",
                          "thumb": f"/api/reports/media/{m['id']}?thumb=1", "duration_s": m["duration_s"]})
    r["media"] = media if show else []
    r["media_count"] = len(media)
    if not show:
        r["description"] = None
        r["checks"] = {}
    if not moderator:
        r.pop("reviewed_by", None)
        r.pop("review_note", None)
    return r


REPORT_SQL = """
SELECT r.id, r.source, r.source_url, r.author, r.licence, r.observed_at, r.submitted_at,
       ST_Y(r.geom) AS lat, ST_X(r.geom) AS lon, r.accuracy_m, r.location_source, r.water, r.description, r.lang,
       d.name AS district, r.checks, r.training_ok, r.status, r.reviewed_by, r.reviewed_at, r.review_note,
       (SELECT json_agg(json_build_object('id', m.id, 'kind', m.kind, 'remote_url', m.remote_url,
                        'remote_thumb', m.remote_thumb, 'duration_s', m.duration_s) ORDER BY m.id)
          FROM crowd_media m WHERE m.report_id = r.id) AS media,
       (SELECT json_build_object('run_id', x.run_id, 'agreement', x.agreement, 'hours_from_pass', x.hours_from_pass,
                                 'flood_class', x.flood_class, 'probability', x.probability)
          FROM crowd_matches x WHERE x.report_id = r.id
          ORDER BY (x.run_id = %(run)s) DESC, abs(x.hours_from_pass) LIMIT 1) AS match
FROM crowd_reports r
LEFT JOIN admin_units d ON d.id = r.admin_id
"""


@router.get("/reports")
async def list_reports(
    aoi: str | None = None,
    status: Literal["pending", "verified", "rejected", "all"] = "all",
    days: int = 60,
    run: int | None = None,
    prefer_run: int | None = None,
    x_moderation_key: str | None = Header(None),
):
    """Reports in an area (newest first). `run`: only reports compared with that satellite pass.
    `prefer_run`: all reports, with `match` describing that pass where it was compared."""
    mod = is_moderator(x_moderation_key)
    where = ["r.submitted_at > now() - make_interval(days => %(days)s) OR r.observed_at > now() - make_interval(days => %(days)s)"]
    if run is not None:  # everything compared with this run, however old
        where = ["EXISTS (SELECT 1 FROM crowd_matches x WHERE x.report_id = r.id AND x.run_id = %(run)s)"]
    if aoi:
        where.append("ST_Intersects(r.geom, (SELECT geom FROM aois WHERE slug = %(aoi)s))")
    if status != "all":
        where.append("r.status = %(status)s")
    if not mod:
        where.append("r.status <> 'rejected'")
    rows = await fetch_all(
        REPORT_SQL + " WHERE (" + ") AND (".join(where) + ") ORDER BY r.observed_at DESC LIMIT 500",
        {"aoi": aoi, "status": status, "days": days, "run": run or prefer_run or -1},
    )
    return [_shape(r, mod) for r in rows]


@router.get("/reports/media/{media_id}")
async def media_file(media_id: int, thumb: bool = False, x_moderation_key: str | None = Header(None)):
    m = await fetch_one(
        """SELECT m.path, m.thumb_path, m.mime, r.status FROM crowd_media m JOIN crowd_reports r ON r.id = m.report_id
           WHERE m.id = %s""",
        (media_id,),
    )
    if not m or not m["path"]:
        raise HTTPException(404, "file not found")
    if m["status"] != "verified":
        require_moderator(x_moderation_key)  # the moderation page fetches these with the header
    rel = m["thumb_path"] if thumb else m["path"]
    p = (settings.crowd_dir / rel).resolve()
    if settings.crowd_dir.resolve() not in p.parents or not p.is_file():
        raise HTTPException(404, "file not found")
    return FileResponse(p, media_type="image/jpeg" if thumb else m["mime"],
                        headers={"Cache-Control": "private, max-age=3600"})


class Review(BaseModel):
    status: Literal["pending", "verified", "rejected"]
    reviewed_by: str | None = None
    review_note: str | None = None
    water: Literal[WATER] | None = None  # type: ignore[valid-type]


@router.patch("/reports/{report_id}")
async def review_report(report_id: int, body: Review, x_moderation_key: str | None = Header(None)):
    require_moderator(x_moderation_key)
    if body.status != "pending" and not (body.reviewed_by or "").strip():
        raise HTTPException(422, "reviewer name required")
    row = await fetch_one(
        """UPDATE crowd_reports SET status = %s, reviewed_by = %s, review_note = %s, water = COALESCE(%s, water),
                  reviewed_at = CASE WHEN %s = 'pending' THEN NULL ELSE now() END
           WHERE id = %s RETURNING id""",
        (body.status, body.reviewed_by, body.review_note, body.water, body.status, report_id),
    )
    if not row:
        raise HTTPException(404, "report not found")
    if body.water:  # the comparison depends on the water level: let the worker redo it
        await fetch_one("DELETE FROM crowd_matches WHERE report_id = %s RETURNING report_id", (report_id,))
    return _shape((await fetch_all(REPORT_SQL + " WHERE r.id = %(id)s", {"id": report_id, "run": -1}))[0], True)


@router.delete("/reports/{report_id}", status_code=204)
async def delete_report(report_id: int, x_moderation_key: str | None = Header(None)):
    """Remove a report and its files (e.g. when a reporter asks for it to be deleted)."""
    require_moderator(x_moderation_key)
    row = await fetch_one("DELETE FROM crowd_reports WHERE id = %s RETURNING id", (report_id,))
    if not row:
        raise HTTPException(404, "report not found")
    shutil.rmtree(settings.crowd_dir / str(report_id), ignore_errors=True)


@router.post("/aois/{slug}/reports/import-commons")
async def import_commons(slug: str, days: int | None = None, x_moderation_key: str | None = Header(None)):
    """Add openly licensed, geotagged flood photos from Wikimedia Commons as pending reports."""
    require_moderator(x_moderation_key)
    try:
        return await commons.import_for_aoi(slug, days)
    except LookupError:
        raise HTTPException(404, "area not found") from None
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"Wikimedia Commons unavailable: {exc}") from exc


@router.get("/runs/{run_id}/ground-truth")
async def ground_truth(run_id: int):
    """How the satellite map of this run agrees with ground reports near its pass time."""
    rows = await fetch_all(
        """SELECT r.status, m.agreement, count(*)::int AS n FROM crowd_matches m
           JOIN crowd_reports r ON r.id = m.report_id
           WHERE m.run_id = %s AND r.status <> 'rejected' GROUP BY 1, 2""",
        (run_id,),
    )
    out = {s: dict.fromkeys(AGREEMENTS, 0) for s in ("verified", "pending")}
    for r in rows:
        out[r["status"]][r["agreement"]] = r["n"]
    v = out["verified"]
    wet = v["hit"] + v["urban"] + v["miss"]
    dry = v["false_alarm"] + v["correct_dry"]
    return {
        **out,
        "detected_share": round((v["hit"] + v["urban"]) / wet, 3) if wet else None,
        "detected_share_open_water": round(v["hit"] / wet, 3) if wet else None,
        "false_alarm_share": round(v["false_alarm"] / dry, 3) if dry else None,
        "window_hours": settings.crowd_match_hours,
    }
