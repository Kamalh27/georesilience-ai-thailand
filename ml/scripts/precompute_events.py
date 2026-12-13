"""Precompute flood maps for major Thai flood events of the last five years.

Queues one run per Sentinel-1 pass in each event's window (trigger 'event', lowest priority);
the monitoring worker (``just worker`` / ``just dev``) then maps them. Areas that do not exist
yet are created and set up first (Overture buildings, roads, facilities and WorldPop). Event
areas are not polled for new passes afterwards (their window has ended) and never draft alerts,
but they do get a flood outlook, with the worst mapped event as its reference.

    python scripts/precompute_events.py --dry-run     # list passes per event, change nothing
    python scripts/precompute_events.py               # set up areas and queue the runs
    python scripts/precompute_events.py --only ubon   # events whose area or name contains "ubon"

Sentinel-1B failed in Dec 2021, so 2022 to early 2025 has Sentinel-1A only (12-day repeat,
both orbit directions); Sentinel-1C (2025) and 1D (late 2025) shorten the gaps. A pass can
miss the peak of a short flash flood.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from floodml.context import setup_aoi  # noqa: E402
from floodml.pipeline import db  # noqa: E402
from floodml.worker import queue_passes  # noqa: E402

D = dt.date.fromisoformat

# Areas needed by the events that are not among the default AOIs (bbox: lon/lat, < 2,500 km²).
AREAS = {
    "ubon-ratchathani": {
        "name": "Ubon Ratchathani - Mun River",
        "name_th": "อุบลราชธานี - แม่น้ำมูล",
        "description": "Mun River at Mueang and Warin Chamrap, above its confluence with the Mekong; "
                       "slow riverine flooding (Sep-Oct), e.g. October 2022.",
        "bbox": [104.70, 15.10, 105.05, 15.40],
    },
    "narathiwat": {
        "name": "Narathiwat - Sungai Kolok",
        "name_th": "นราธิวาส - สุไหงโก-ลก",
        "description": "Kolok and Bang Nara rivers, Sungai Kolok to Tak Bai and Narathiwat town; "
                       "NE-monsoon flooding (Nov-Jan), e.g. December 2023 and November 2024.",
        "bbox": [101.75, 5.95, 102.10, 6.45],
    },
    "nan": {
        "name": "Nan city - Nan River",
        "name_th": "เมืองน่าน - แม่น้ำน่าน",
        "description": "Nan River through Mueang Nan and Phu Phiang; monsoon river flooding (Aug-Sep), "
                       "e.g. August 2024.",
        "bbox": [100.65, 18.65, 100.90, 18.95],
    },
    "chiang-mai": {
        "name": "Chiang Mai city - Ping River",
        "name_th": "เมืองเชียงใหม่ - แม่น้ำปิง",
        "description": "Ping River through Chiang Mai city and Saraphi; monsoon river flooding "
                       "(Sep-Oct), e.g. October 2024.",
        "bbox": [98.90, 18.65, 99.10, 18.90],
    },
    "bangkok": {
        "name": "Bangkok - inner city and Thonburi",
        "name_th": "กรุงเทพมหานคร",
        "description": "Central Bangkok both sides of the Chao Phraya; rain-driven urban flooding and "
                       "high tides, e.g. September 2026. Radar sees little water between buildings.",
        "bbox": [100.45, 13.65, 100.70, 13.90],
    },
}

# Major events since 2022, windows around the peak (DDPM, AHA Centre ADINet, Copernicus GFM, news).
EVENTS = [
    {"area": "ubon-ratchathani", "name": "Ubon Ratchathani Mun River flood, Oct 2022",
     "start": D("2022-09-26"), "end": D("2022-10-24")},
    {"area": "chao-phraya", "name": "Chao Phraya flood, Oct 2022",
     "start": D("2022-10-01"), "end": D("2022-10-31")},
    {"area": "narathiwat", "name": "Deep South flood, Dec 2023",
     "start": D("2023-12-20"), "end": D("2024-01-06")},
    {"area": "nan", "name": "Nan River flood, Aug 2024",
     "start": D("2024-08-20"), "end": D("2024-09-06")},
    {"area": "mae-sai", "name": "Mae Sai flood (Typhoon Yagi), Sep 2024",
     "start": D("2024-09-08"), "end": D("2024-09-20")},
    {"area": "chiang-mai", "name": "Chiang Mai Ping River flood, Oct 2024",
     "start": D("2024-09-26"), "end": D("2024-10-12")},
    {"area": "chao-phraya", "name": "Chao Phraya flood, Oct 2024",
     "start": D("2024-10-01"), "end": D("2024-10-31")},
    {"area": "narathiwat", "name": "Deep South flood, Nov-Dec 2024",
     "start": D("2024-11-22"), "end": D("2024-12-10")},
    {"area": "chao-phraya", "name": "Chao Phraya flood (Storm Bualoi), Oct 2025",
     "start": D("2025-10-05"), "end": D("2025-10-31")},
    {"area": "hat-yai", "name": "Hat Yai flood, Nov 2025",
     "start": D("2025-11-20"), "end": D("2025-12-05")},
    {"area": "chao-phraya", "name": "Central Thailand flood, Sep-Oct 2026",
     "start": D("2026-09-20"), "end": D("2026-10-20")},
    {"area": "bangkok", "name": "Bangkok flood, Sep 2026",
     "start": D("2026-09-22"), "end": D("2026-10-10")},
]


def bbox_of(slug: str) -> list[float] | None:
    with db() as c:
        row = c.execute(
            "SELECT ARRAY[ST_XMin(geom), ST_YMin(geom), ST_XMax(geom), ST_YMax(geom)], setup_status "
            "FROM aois WHERE slug = %s", (slug,)).fetchone()
    if row is None:
        return None
    if row[1] != "ready":
        raise SystemExit(f"area {slug} is {row[1]}; wait for its setup or fix it first")
    return list(row[0])


def create_area(slug: str, events: list[dict]) -> list[float]:
    """Insert an event area (window = its events, already back-filled) and load its exposure layers."""
    a = AREAS[slug]
    x0, y0, x1, y1 = a["bbox"]
    start = min(e["start"] for e in events)
    end = max(e["end"] for e in events)
    with db() as c:
        c.execute(
            """INSERT INTO aois (slug, name, name_th, description, geom, active, monitor_start, monitor_end,
                                 auto_alerts, setup_status, setup_progress, setup_message, user_defined,
                                 backfilled_at, last_polled_at)
               VALUES (%s, %s, %s, %s, ST_MakeEnvelope(%s, %s, %s, %s, 4326), true, %s, %s, false,
                       'loading', 0, 'precomputing past events', false, now(), now())""",
            (slug, a["name"], a["name_th"], a["description"], x0, y0, x1, y1, start, end),
        )

    def report(p: float, msg: str) -> None:
        print(f"  [{slug}] {p:4.0%} {msg}", flush=True)
        with db() as c:
            c.execute("UPDATE aois SET setup_progress = %s, setup_message = %s WHERE slug = %s", (p, msg, slug))

    try:
        counts = setup_aoi(slug, a["bbox"], report)
    except Exception as exc:
        with db() as c:
            c.execute("UPDATE aois SET setup_status = 'failed', setup_message = %s WHERE slug = %s",
                      (str(exc).splitlines()[0][:240], slug))
        raise
    msg = ", ".join(f"{v:,} {k.replace('_', ' ')}" for k, v in counts.items())
    with db() as c:
        c.execute("UPDATE aois SET setup_status = 'ready', setup_progress = 1, setup_message = %s WHERE slug = %s",
                  (f"exposure loaded: {msg}", slug))
    print(f"  [{slug}] ready ({msg})", flush=True)
    return a["bbox"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="list the passes per event and change nothing")
    ap.add_argument("--only", help="only events whose area slug or name contains this text")
    args = ap.parse_args()

    events = [e for e in EVENTS
              if not args.only or args.only.lower() in (e["area"] + " " + e["name"]).lower()]
    total = 0
    for slug in dict.fromkeys(e["area"] for e in events):
        mine = [e for e in events if e["area"] == slug]
        bbox = bbox_of(slug)
        if bbox is None:
            if args.dry_run:
                bbox = AREAS[slug]["bbox"]
                print(f"{slug}: new area (would be created and set up)")
            else:
                print(f"{slug}: creating area and loading exposure layers", flush=True)
                bbox = create_area(slug, mine)
        for e in mine:
            found = queue_passes(slug, bbox, e["start"], e["end"], "event", event=e["name"], dry_run=args.dry_run)
            if args.dry_run:
                days = ", ".join(f"{g.acquired:%m-%d} {g.platform[-2:]}" for g in found)
                print(f"  {e['name']}: {len(found)} passes  [{days}]")
            else:
                print(f"  {e['name']}: queued {len(found)} new runs", flush=True)
            total += len(found)
    print(f"{'passes found' if args.dry_run else 'runs queued'}: {total}")


if __name__ == "__main__":
    main()
