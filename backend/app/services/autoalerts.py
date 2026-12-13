"""Draft alerts for finished runs: on demand, and automatically for monitoring areas.

Automatic drafting never sends anything: drafts wait in the Alerts tab for an officer to
approve, edit or reject them (human-in-the-loop, as in the plan).
"""

from __future__ import annotations

import asyncio
import logging

from ..db import fetch_all, pool
from .alerts import build_messages

log = logging.getLogger("autoalerts")


async def generate_for_run(run_id: int, acquired_at) -> int:
    """(Re)generate draft alerts for every district with flood impact. Approved alerts are kept."""
    districts = await fetch_all(
        """SELECT u.id AS admin_id, u.name, u.name_th, u.unit_prefix_th, i.flooded_km2, i.population_affected,
                  i.buildings_affected, i.roads_flooded_km, i.health_affected, ra.risk_class
           FROM impact_admin i JOIN admin_units u ON u.id = i.admin_id
           LEFT JOIN risk_admin ra ON ra.run_id = i.run_id AND ra.admin_id = i.admin_id
           WHERE i.run_id = %s""",
        (run_id,),
    )
    created = 0
    async with pool.connection() as c:
        async with c.transaction():
            await c.execute("DELETE FROM alerts WHERE run_id = %s AND status = 'draft'", (run_id,))
            for d in districts:
                approved = await (await c.execute(
                    "SELECT 1 FROM alerts WHERE run_id = %s AND admin_id = %s AND status = 'approved'",
                    (run_id, d["admin_id"]))).fetchone()
                if approved:
                    continue
                for m in build_messages(d, acquired_at):
                    await c.execute(
                        """INSERT INTO alerts (run_id, admin_id, level, lang, title, body)
                           VALUES (%s, %s, %s, %s, %s, %s)""",
                        (run_id, d["admin_id"], m["level"], m["lang"], m["title"], m["body"]),
                    )
                    created += 1
            await c.execute("UPDATE flood_runs SET alerts_generated_at = now() WHERE id = %s", (run_id,))
    return created


async def draft_pending() -> int:
    """Draft alerts for succeeded runs of areas with auto_alerts on that have none yet.
    Past-event runs (trigger 'event', precomputed for reference) never draft alerts."""
    runs = await fetch_all(
        """SELECT r.id, r.acquired_at FROM flood_runs r JOIN aois a ON a.id = r.aoi_id
           WHERE r.status = 'succeeded' AND r.alerts_generated_at IS NULL AND a.auto_alerts
             AND r.trigger <> 'event'
           ORDER BY r.acquired_at"""
    )
    total = 0
    for r in runs:
        n = await generate_for_run(r["id"], r["acquired_at"])
        log.info("auto-drafted %d alerts for run %d", n, r["id"])
        total += n
    return total


async def loop(every: float = 30.0) -> None:
    while True:
        try:
            await draft_pending()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - keep the loop alive, try again next tick
            log.exception("auto-alert drafting failed")
        await asyncio.sleep(every)
