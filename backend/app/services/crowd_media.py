"""Uploaded photos and videos for ground reports.

Every file is checked by content (not by its name or declared type), re-encoded or re-muxed so that
no metadata survives (EXIF, GPS, camera serial, device names), and stored under data/crowd/<report>/.
Before stripping, the photo's own GPS position and time are read once, so a moderator can see whether
they agree with what the reporter entered. They are not stored.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import io
import json
import math
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from ..config import settings

ICT = dt.timezone(dt.timedelta(hours=7))
IMAGE_FORMATS = {"JPEG", "PNG", "WEBP", "MPO"}
MAX_SIDE = 2048
THUMB_SIDE = 480
Image.MAX_IMAGE_PIXELS = 60_000_000  # refuse decompression bombs


class MediaError(ValueError):
    """A file that cannot be accepted; the message is shown to the reporter."""


@dataclass
class Media:
    kind: str
    path: str
    thumb_path: str
    mime: str
    bytes: int
    width: int | None
    height: int | None
    duration_s: float | None
    sha256: str
    phash: int | None = None
    gps: tuple[float, float] | None = None       # (lat, lon) from the file, for the checks only
    taken_at: dt.datetime | None = None
    extra: dict = field(default_factory=dict)


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    (la1, lo1), (la2, lo2) = a, b
    p1, p2 = math.radians(la1), math.radians(la2)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lo2 - lo1) / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(h))


def dhash(img: Image.Image) -> int | None:
    """64-bit difference hash: survives resizing and recompression, so re-posted photos are found."""
    g = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    px = list(g.tobytes())  # 8-bit grey values, row by row
    bits = 0
    for r in range(8):
        for c in range(8):
            bits = (bits << 1) | (px[r * 9 + c] > px[r * 9 + c + 1])
    if bits in (0, (1 << 64) - 1):
        return None  # featureless image (flat colour): the hash would match every other one
    return bits - (1 << 64) if bits >= 1 << 63 else bits  # fit a signed bigint


def _ratio(v) -> float:
    return float(v[0]) / float(v[1]) if isinstance(v, tuple) else float(v)


def exif_gps_time(img: Image.Image) -> tuple[tuple[float, float] | None, dt.datetime | None]:
    try:
        ex = img.getexif()
    except Exception:  # noqa: BLE001 - broken EXIF is common; it only feeds the checks
        return None, None
    gps = None
    try:
        g = ex.get_ifd(0x8825)
        if g and 2 in g and 4 in g:
            lat = sum(_ratio(x) / 60**i for i, x in enumerate(g[2]))
            lon = sum(_ratio(x) / 60**i for i, x in enumerate(g[4]))
            if g.get(1) in ("S", b"S"):
                lat = -lat
            if g.get(3) in ("W", b"W"):
                lon = -lon
            if abs(lat) <= 90 and abs(lon) <= 180 and (lat, lon) != (0, 0):
                gps = (round(lat, 6), round(lon, 6))
    except Exception:  # noqa: BLE001
        gps = None
    taken = None
    raw = ex.get_ifd(0x8769).get(0x9003) or ex.get(0x0132)  # DateTimeOriginal, else DateTime
    if isinstance(raw, str):
        try:
            # EXIF has no time zone; phones store local time, which in Thailand is ICT
            taken = dt.datetime.strptime(raw.strip()[:19], "%Y:%m:%d %H:%M:%S").replace(tzinfo=ICT)
        except ValueError:
            taken = None
    return gps, taken


def process_image(data: bytes, out_dir: Path, stem: str) -> Media:
    if len(data) > settings.crowd_max_image_mb * 1024 * 1024:
        raise MediaError(f"photo larger than {settings.crowd_max_image_mb} MB")
    try:
        img = Image.open(io.BytesIO(data))
        fmt = img.format
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise MediaError("not a readable photo (JPEG, PNG or WebP)") from exc
    if fmt not in IMAGE_FORMATS:
        raise MediaError(f"photo format {fmt} is not accepted (use JPEG, PNG or WebP)")
    gps, taken = exif_gps_time(img)
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    path, thumb = out_dir / f"{stem}.jpg", out_dir / f"{stem}_t.jpg"
    img.save(path, "JPEG", quality=85, optimize=True)  # a fresh JPEG: no EXIF, no GPS
    t = img.copy()
    t.thumbnail((THUMB_SIDE, THUMB_SIDE))
    t.save(thumb, "JPEG", quality=80)
    return Media("image", str(path), str(thumb), "image/jpeg", path.stat().st_size, img.width, img.height, None,
                 hashlib.sha256(data).hexdigest(), dhash(img), gps, taken)


async def _run(*cmd: str, timeout: float = 120) -> bytes:
    p = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(p.communicate(), timeout)
    except TimeoutError:
        p.kill()
        raise MediaError("video took too long to process") from None
    if p.returncode != 0:
        raise MediaError("video could not be read") from RuntimeError(err.decode(errors="replace")[-500:])
    return out


_ISO6709 = re.compile(r"([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)")


async def process_video(data: bytes, out_dir: Path, stem: str) -> Media:
    if len(data) > settings.crowd_max_video_mb * 1024 * 1024:
        raise MediaError(f"video larger than {settings.crowd_max_video_mb} MB")
    if not shutil.which("ffprobe") or not shutil.which("ffmpeg"):
        raise MediaError("videos are not accepted on this server (ffmpeg missing)")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "in"
        src.write_bytes(data)
        info = json.loads(await _run("ffprobe", "-v", "error", "-print_format", "json", "-show_format",
                                     "-show_streams", str(src), timeout=30))
        streams = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
        if not streams:
            raise MediaError("no video track found")
        dur = float(info.get("format", {}).get("duration") or streams[0].get("duration") or 0)
        if dur <= 0 or dur > settings.crowd_max_video_s + 1:
            raise MediaError(f"video must be at most {settings.crowd_max_video_s} seconds")
        tags = {k.lower(): v for k, v in (info.get("format", {}).get("tags") or {}).items()}
        gps = None
        loc = tags.get("location") or tags.get("com.apple.quicktime.location.iso6709")
        if loc and (m := _ISO6709.match(loc)):
            gps = (round(float(m.group(1)), 6), round(float(m.group(2)), 6))
        taken = None
        if ct := tags.get("creation_time"):
            try:
                taken = dt.datetime.fromisoformat(ct.replace("Z", "+00:00"))
            except ValueError:
                taken = None

        path, thumb = out_dir / f"{stem}.mp4", out_dir / f"{stem}_t.jpg"
        try:  # keep the original streams, drop every metadata tag
            await _run("ffmpeg", "-v", "error", "-y", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?",
                       "-map_metadata", "-1", "-map_chapters", "-1", "-c", "copy", "-movflags", "+faststart",
                       str(path))
        except MediaError:  # codecs that do not fit in MP4: re-encode at 720p
            await _run("ffmpeg", "-v", "error", "-y", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?",
                       "-map_metadata", "-1", "-map_chapters", "-1", "-vf", "scale=-2:'min(720,ih)'",
                       "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-c:a", "aac", "-b:a", "96k",
                       "-movflags", "+faststart", str(path), timeout=300)
        await _run("ffmpeg", "-v", "error", "-y", "-ss", str(min(1.0, dur / 2)), "-i", str(path), "-frames:v", "1",
                   "-vf", f"scale={THUMB_SIDE}:-2", str(thumb), timeout=30)
    s = streams[0]
    ph = None
    try:
        with Image.open(thumb) as t:
            ph = dhash(t)
    except OSError:
        pass
    return Media("video", str(path), str(thumb), "video/mp4", path.stat().st_size, s.get("width"), s.get("height"),
                 round(dur, 1), hashlib.sha256(data).hexdigest(), ph, gps, taken)


async def process(data: bytes, content_type: str | None, out_dir: Path, stem: str) -> Media:
    out_dir.mkdir(parents=True, exist_ok=True)
    head = data[:16]
    is_video = (content_type or "").startswith("video/") or head[4:8] == b"ftyp" or head[:4] == b"\x1aE\xdf\xa3"
    if is_video:
        return await process_video(data, out_dir, stem)
    return await asyncio.to_thread(process_image, data, out_dir, stem)


def checks(lat: float, lon: float, observed_at: dt.datetime, media: list[Media]) -> dict:
    """Automatic hints for the moderator. None of them rejects a report on its own."""
    out: dict = {}
    gps = [m.gps for m in media if m.gps]
    if gps:
        out["file_gps_distance_m"] = round(min(haversine_m((lat, lon), g) for g in gps))
    times = [m.taken_at for m in media if m.taken_at]
    if times:
        out["file_time_diff_h"] = round(min(abs((t - observed_at).total_seconds()) for t in times) / 3600, 1)
    out["media"] = len(media)
    return out
