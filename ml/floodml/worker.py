"""Near-real-time worker.

* Polls the STAC catalogue every ``NRT_POLL_MINUTES`` for new Sentinel-1 passes over every
  active AOI (GRD fast path + RTC), records them in ``scenes`` and queues an ``nrt`` run for
  each pass that has not been processed yet.
* Executes queued runs (from the poller, the API or the CLI) one at a time, using
  ``flood_runs`` as a job queue (SELECT ... FOR UPDATE SKIP LOCKED, safe with several workers).

    python -m floodml.worker            # run forever
    python -m floodml.worker poll       # one discovery pass, then exit
    python -m floodml.worker drain      # execute every queued run, then exit
"""

from __future__ import annotations

import datetime as dt
import json
import sys
import time

from .config import settings
from .pipeline import create_run, db, execute
from .sardata import search_passes


def poll_new_passes() -> list[int]:
    queued = []
    today = dt.date.today()
    start = today - dt.timedelta(days=settings.nrt_lookback_days)
    with db() as c:
        aois = c.execute(
            "SELECT slug, ARRAY[ST_XMin(geom), ST_YMin(geom), ST_XMax(geom), ST_YMax(geom)] FROM aois WHERE active"
        ).fetchall()
    for slug, bbox in aois:
        groups = []
        for coll in ("sentinel-1-grd", "sentinel-1-rtc"):
            try:
                groups += search_passes(bbox, start, today + dt.timedelta(days=1), coll, min_coverage=0.5)
            except Exception as exc:  # noqa: BLE001
                print(f"[poll] {slug} {coll}: {exc}", flush=True)
        for g in groups:
            with db() as c:
                for it in g.items:
                    c.execute(
                        """INSERT INTO scenes (id, collection, platform, orbit_state, relative_orbit, acquired_at, footprint)
                           VALUES (%s, %s, %s, %s, %s, %s, ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326))
                           ON CONFLICT (id) DO NOTHING""",
                        (it.id, g.collection, g.platform, g.orbit_state, g.relative_orbit, it.datetime,
                         json.dumps(it.geometry)),
                    )
                # one run per AOI per pass (date + relative orbit), whichever collection arrives first
                exists = c.execute(
                    """SELECT 1 FROM flood_runs r JOIN aois a ON a.id = r.aoi_id
                       LEFT JOIN scenes s ON s.id = r.post_scene_id
                       WHERE a.slug = %s AND (
                           (s.acquired_at::date = %s AND s.relative_orbit = %s)
                           OR (r.status IN ('queued', 'running') AND r.post_date = %s))""",
                    (slug, g.acquired.date(), g.relative_orbit, g.acquired.date()),
                ).fetchone()
            if not exists:
                rid = create_run(slug, g.acquired.date(), f"NRT {g.acquired:%Y-%m-%d} {g.platform}", "nrt", g.ids[0])
                queued.append(rid)
                print(f"[poll] queued run {rid} for {slug} pass {g.acquired:%Y-%m-%d %H:%M} ({g.collection})", flush=True)
    return queued


def claim_next() -> int | None:
    with db() as c:
        row = c.execute(
            """UPDATE flood_runs SET status = 'running', started_at = now()
               WHERE id = (SELECT id FROM flood_runs WHERE status = 'queued'
                           ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1)
               RETURNING id"""
        ).fetchone()
    return row[0] if row else None


def drain() -> None:
    while (rid := claim_next()) is not None:
        try:
            execute(rid)
        except Exception:  # noqa: BLE001 - failure already recorded on the run
            pass


def forever() -> None:
    last_poll = 0.0
    print(f"worker started; polling every {settings.nrt_poll_minutes} min", flush=True)
    while True:
        if time.time() - last_poll > settings.nrt_poll_minutes * 60:
            try:
                poll_new_passes()
            except Exception as exc:  # noqa: BLE001
                print(f"[poll] failed: {exc}", flush=True)
            last_poll = time.time()
        rid = claim_next()
        if rid is None:
            time.sleep(10)
            continue
        try:
            execute(rid)
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "forever"
    {"poll": poll_new_passes, "drain": drain, "forever": forever}[cmd]()
