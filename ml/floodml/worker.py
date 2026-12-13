"""Monitoring worker: turns user-defined monitoring areas into flood, impact, risk and alerts.

Each loop it, in this order:

1. **Sets up new areas** (``aois.setup_status = 'pending'``, e.g. created on the /monitor page):
   loads WorldPop and Overture buildings / roads / facilities for the bbox.
2. **Back-fills** each ready area once: queues a run for every Sentinel-1 pass between
   ``monitor_start`` and today (or ``monitor_end``), oldest first, at low priority.
3. **Polls** for new passes every ``NRT_POLL_MINUTES`` (every ``NRT_ALERT_POLL_MINUTES`` while the
   area's flood outlook is warning or severe) over every active area whose monitoring window is
   open (GRD fast path + RTC) and queues them at top priority.
4. **Executes** queued runs one at a time, newest-pass first (``flood_runs`` is the job queue:
   SELECT ... FOR UPDATE SKIP LOCKED, so several workers can share it).

Draft alerts for finished runs are written by the API (app/services/autoalerts.py) and still
need an officer's approval. A heartbeat in ``worker_status`` lets the dashboard show whether
a worker is online.

    python -m floodml.worker            # run forever
    python -m floodml.worker poll       # one discovery pass (setups + back-fill + new passes), then exit
    python -m floodml.worker drain      # execute every queued run, then exit
"""

from __future__ import annotations

import atexit
import datetime as dt
import json
import os
import signal
import socket
import sys
import threading
import time

from .config import settings
from .crowd import match_reports
from .pipeline import create_run, db, execute
from .sardata import search_passes

WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"
_state: dict = {"state": "starting", "detail": None, "run": None}


# ----------------------------------------------------------------------------- heartbeat
def set_state(state: str, detail: str | None = None) -> None:
    _state.update(state=state, detail=detail)
    _beat()


def _beat() -> None:
    if not _state.get("registered"):
        _state["registered"] = True
        atexit.register(_goodbye)  # any process that reports in also signs off when it exits
    try:
        with db() as c:
            c.execute(
                """INSERT INTO worker_status (id, state, detail) VALUES (%s, %s, %s)
                   ON CONFLICT (id) DO UPDATE SET state = EXCLUDED.state, detail = EXCLUDED.detail,
                     heartbeat = now()""",
                (WORKER_ID, _state["state"], _state["detail"]),
            )
    except Exception as exc:  # noqa: BLE001 - never let the heartbeat kill the worker
        print(f"[heartbeat] {exc}", flush=True)


def _heartbeat_loop(every: float = 20.0) -> None:
    while True:
        time.sleep(every)
        _beat()


def _shutdown_on_signal() -> None:
    """Wait for SIGTERM / SIGINT in a thread of its own. The main thread can sit in native raster
    I/O for minutes, where Python signal handlers never run, so a handler alone cannot stop it."""
    sig = signal.sigwait({signal.SIGTERM, signal.SIGINT})
    print(f"worker stopping ({signal.Signals(sig).name})", flush=True)
    rid = _state.get("run")
    if rid:
        try:
            with db() as c:
                c.execute(
                    """UPDATE flood_runs SET status = 'queued', progress = 0, started_at = NULL,
                              message = 'requeued: worker stopped' WHERE id = %s AND status = 'running'""",
                    (rid,))
            print(f"requeued run {rid}", flush=True)
        except Exception:  # noqa: BLE001
            pass
    _goodbye()
    os._exit(0)


def _goodbye() -> None:
    try:
        with db() as c:
            c.execute("DELETE FROM worker_status WHERE id = %s", (WORKER_ID,))
    except Exception:  # noqa: BLE001
        pass


# ----------------------------------------------------------------------------- queueing
def queue_passes(slug: str, bbox: list[float], start: dt.date, end: dt.date, trigger: str,
                 event: str | None = None, dry_run: bool = False) -> list:
    """Record every Sentinel-1 pass over the AOI in [start, end] and queue one run per pass
    (date + relative orbit) that has none yet. RTC is preferred when both products exist.
    ``event`` names the runs after a past flood event; ``dry_run`` only lists the passes."""
    groups = []
    for coll in ("sentinel-1-rtc", "sentinel-1-grd"):
        try:
            groups += search_passes(bbox, start, end + dt.timedelta(days=1), coll, min_coverage=0.5)
        except Exception as exc:  # noqa: BLE001
            print(f"[{trigger}] {slug} {coll}: {exc}", flush=True)
    groups.sort(key=lambda g: (g.acquired, g.collection != "sentinel-1-rtc"))
    if dry_run:  # one entry per pass (date + relative orbit), as the runs would be queued
        return list({(g.acquired.date(), g.relative_orbit): g for g in reversed(groups)}.values())[::-1]
    queued = []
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
            # one run per AOI per pass, whichever collection arrives first; a pending manual run
            # for the same date (no scene chosen yet) also counts
            exists = c.execute(
                """SELECT 1 FROM flood_runs r JOIN aois a ON a.id = r.aoi_id
                   LEFT JOIN scenes s ON s.id = r.post_scene_id
                   WHERE a.slug = %s AND (
                       ((s.acquired_at AT TIME ZONE 'UTC')::date = %s AND s.relative_orbit = %s)
                       OR (r.post_scene_id IS NULL AND r.status IN ('queued', 'running') AND r.post_date = %s))""",
                (slug, g.acquired.date(), g.relative_orbit, g.acquired.date()),
            ).fetchone()
        if exists:
            continue
        if event:  # the pass date and satellite are stored on the run and its scene
            name = event
        else:
            name = f"{'NRT' if trigger == 'nrt' else 'Back-fill'} {g.acquired:%Y-%m-%d} {g.platform}"
        rid = create_run(slug, g.acquired.date(), name, trigger, g.ids[0])
        queued.append(rid)
        print(f"[{trigger}] queued run {rid} for {slug} pass {g.acquired:%Y-%m-%d %H:%M} ({g.collection})", flush=True)
    return queued


def _bbox(c, slug: str) -> list[float]:
    return list(c.execute(
        "SELECT ARRAY[ST_XMin(geom), ST_YMin(geom), ST_XMax(geom), ST_YMax(geom)] FROM aois WHERE slug = %s",
        (slug,)).fetchone()[0])


# ----------------------------------------------------------------------------- setup + back-fill
def setup_pending() -> bool:
    """Prepare one area waiting for its exposure layers. Returns True if one was handled."""
    from .context import setup_aoi  # duckdb / rasterio only needed here

    with db() as c:
        row = c.execute(
            """UPDATE aois SET setup_status = 'loading', setup_progress = 0, setup_message = 'starting'
               WHERE id = (SELECT id FROM aois WHERE setup_status = 'pending'
                           ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1)
               RETURNING slug, ARRAY[ST_XMin(geom), ST_YMin(geom), ST_XMax(geom), ST_YMax(geom)]"""
        ).fetchone()
    if not row:
        return False
    slug, bbox = row
    set_state("setup", f"{slug}: loading exposure layers")

    def report(p: float, msg: str) -> None:
        print(f"[setup {slug}] {p:4.0%} {msg}", flush=True)
        with db() as c:
            c.execute("UPDATE aois SET setup_progress = %s, setup_message = %s WHERE slug = %s", (p, msg, slug))
        set_state("setup", f"{slug}: {msg}")

    try:
        counts = setup_aoi(slug, list(bbox), report)
    except Exception as exc:  # noqa: BLE001
        print(f"[setup {slug}] failed: {exc}", flush=True)
        first = (str(exc).strip().splitlines() or [type(exc).__name__])[0]
        with db() as c:
            c.execute("UPDATE aois SET setup_status = 'failed', setup_message = %s WHERE slug = %s",
                      (first[:240], slug))
        return True
    msg = ", ".join(f"{v:,} {k.replace('_', ' ')}" for k, v in counts.items())
    with db() as c:
        c.execute("UPDATE aois SET setup_status = 'ready', setup_progress = 1, setup_message = %s WHERE slug = %s",
                  (f"exposure loaded: {msg}", slug))
    print(f"[setup {slug}] ready ({msg})", flush=True)
    return True


def backfill_pending() -> list[int]:
    """Queue the past passes of every ready area that has not been back-filled yet."""
    today = dt.date.today()
    with db() as c:
        rows = c.execute(
            """SELECT slug, monitor_start, monitor_end FROM aois
               WHERE setup_status = 'ready' AND backfilled_at IS NULL AND active"""
        ).fetchall()
    queued = []
    for slug, start, end in rows:
        stop = min(end or today, today)
        if start and start <= stop:
            set_state("polling", f"{slug}: back-filling {start} to {stop}")
            with db() as c:
                bbox = _bbox(c, slug)
            queued += queue_passes(slug, bbox, start, stop, "backfill")
        with db() as c:
            c.execute("UPDATE aois SET backfilled_at = now(), last_polled_at = now() WHERE slug = %s", (slug,))
    return queued


def poll_new_passes(force: bool = False) -> list[int]:
    """Queue new passes for every active, ready area whose monitoring window is open and whose
    last check is due: every NRT_POLL_MINUTES, or every NRT_ALERT_POLL_MINUTES while the area's
    flood outlook (forecast rain / river) is at warning or above. ``force`` checks all areas."""
    today = dt.date.today()
    lookback = today - dt.timedelta(days=settings.nrt_lookback_days)
    with db() as c:
        rows = c.execute(
            """SELECT slug, monitor_start, monitor_end FROM aois
               WHERE active AND setup_status = 'ready' AND backfilled_at IS NOT NULL
                 AND (monitor_start IS NULL OR monitor_start <= %s)
                 AND (monitor_end IS NULL OR monitor_end >= %s)
                 AND (%s OR last_polled_at IS NULL OR last_polled_at < now() - make_interval(mins =>
                      CASE WHEN outlook_level IN ('warning', 'severe') THEN %s ELSE %s END))""",
            (today, lookback, force, settings.nrt_alert_poll_minutes, settings.nrt_poll_minutes),
        ).fetchall()
    queued = []
    for slug, start, end in rows:
        set_state("polling", f"{slug}: checking for new Sentinel-1 passes")
        with db() as c:
            bbox = _bbox(c, slug)
        queued += queue_passes(slug, bbox, max(lookback, start or lookback), min(end or today, today), "nrt")
        with db() as c:
            c.execute("UPDATE aois SET last_polled_at = now() WHERE slug = %s", (slug,))
    return queued


def discover() -> list[int]:
    """Setups, back-fill and new passes: everything that queues work."""
    while setup_pending():
        pass
    return backfill_pending() + poll_new_passes(force=True)


# ----------------------------------------------------------------------------- execution
def claim_next() -> int | None:
    with db() as c:
        row = c.execute(
            """UPDATE flood_runs SET status = 'running', started_at = now(), worker_id = %s
               WHERE id = (SELECT r.id FROM flood_runs r JOIN aois a ON a.id = r.aoi_id
                           WHERE r.status = 'queued' AND a.setup_status = 'ready'
                           ORDER BY r.priority, CASE WHEN r.priority = 2 THEN r.post_date END,
                                    r.created_at
                           FOR UPDATE OF r SKIP LOCKED LIMIT 1)
               RETURNING id""",
            (WORKER_ID,),
        ).fetchone()
    return row[0] if row else None


def _run(rid: int) -> None:
    _state["run"] = rid
    set_state("running", f"run {rid}")
    try:
        execute(rid)
    except Exception:  # noqa: BLE001 - failure already recorded on the run
        pass
    finally:
        _state["run"] = None


def drain() -> None:
    _beat()
    while (rid := claim_next()) is not None:
        _run(rid)
    _goodbye()


def poll() -> None:
    _beat()
    discover()
    _goodbye()


def recover_orphans() -> int:
    """Requeue runs whose worker stopped heartbeating (killed, crashed, laptop asleep for long).
    Runs started from the CLI (just map / rerun) have no worker_id and are left alone."""
    with db() as c:
        n = c.execute(
            """UPDATE flood_runs SET status = 'queued', progress = 0, started_at = NULL, worker_id = NULL,
                      message = 'requeued: its worker stopped'
               WHERE status = 'running' AND worker_id IS NOT NULL
                 AND worker_id NOT IN (SELECT id FROM worker_status
                                       WHERE heartbeat > now() - interval '90 seconds')""").rowcount
        c.execute("DELETE FROM worker_status WHERE heartbeat < now() - interval '1 hour'")
    if n:
        print(f"requeued {n} interrupted run(s)", flush=True)
    return n


def forever() -> None:
    last_poll = 0.0
    # block the stop signals in every thread (inherited by threads started later) and handle them in one
    signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})
    threading.Thread(target=_shutdown_on_signal, daemon=True).start()
    print(f"worker {WORKER_ID} started; polling every {settings.nrt_poll_minutes} min "
          f"({settings.nrt_alert_poll_minutes} min for areas with a flood-outlook warning)", flush=True)
    recover_orphans()
    set_state("idle")
    threading.Thread(target=_heartbeat_loop, daemon=True).start()
    try:
        while True:
            recover_orphans()
            try:
                # new areas and their back-fill are picked up within seconds, not at the next poll
                while setup_pending():
                    pass
                backfill_pending()
                if time.time() - last_poll > 60:  # each area has its own due time (see poll_new_passes)
                    poll_new_passes()
                    last_poll = time.time()
                match_reports()  # ground reports vs flood maps (new reports, new or re-run maps)
            except Exception as exc:  # noqa: BLE001
                print(f"[discover] failed: {exc}", flush=True)
            rid = claim_next()
            if rid is None:
                set_state("idle")
                time.sleep(10)
                continue
            _run(rid)
    finally:
        _goodbye()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "forever"
    {"poll": poll, "drain": drain, "forever": forever}[cmd]()
