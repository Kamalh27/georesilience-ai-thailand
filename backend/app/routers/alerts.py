from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..db import fetch_all, fetch_one, pool
from ..services.alerts import build_messages

router = APIRouter(tags=["alerts"])

ALERT_COLS = """al.id, al.run_id, al.admin_id, al.level, al.lang, al.title, al.body, al.status,
                al.reviewed_by, al.reviewed_at, al.created_at, u.name AS district, u.name_th AS district_th"""


@router.get("/runs/{run_id}/alerts")
async def list_alerts(run_id: int):
    return await fetch_all(
        f"""SELECT {ALERT_COLS} FROM alerts al LEFT JOIN admin_units u ON u.id = al.admin_id
            WHERE al.run_id = %s
            ORDER BY CASE al.level WHEN 'emergency' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END, u.name, al.lang DESC""",
        (run_id,),
    )


@router.post("/runs/{run_id}/alerts/generate")
async def generate_alerts(run_id: int):
    """(Re)generate draft alerts for every district with flood impact. Approved alerts are kept."""
    run = await fetch_one("SELECT acquired_at, status FROM flood_runs WHERE id = %s", (run_id,))
    if not run:
        raise HTTPException(404, "run not found")
    if run["status"] != "succeeded":
        raise HTTPException(409, "run has not finished")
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
                for m in build_messages(d, run["acquired_at"]):
                    await c.execute(
                        """INSERT INTO alerts (run_id, admin_id, level, lang, title, body)
                           VALUES (%s, %s, %s, %s, %s, %s)""",
                        (run_id, d["admin_id"], m["level"], m["lang"], m["title"], m["body"]),
                    )
                    created += 1
    return {"created": created}


class Review(BaseModel):
    status: Literal["approved", "rejected", "draft"]
    reviewed_by: str | None = None
    body: str | None = None


@router.patch("/alerts/{alert_id}")
async def review_alert(alert_id: int, review: Review):
    """Human-in-the-loop review: an officer approves, edits or rejects each draft."""
    row = await fetch_one(
        """UPDATE alerts SET status = %s, reviewed_by = %s, body = COALESCE(%s, body),
                  reviewed_at = CASE WHEN %s = 'draft' THEN NULL ELSE now() END
           WHERE id = %s RETURNING id, status, reviewed_by, reviewed_at""",
        (review.status, review.reviewed_by, review.body, review.status, alert_id),
    )
    if not row:
        raise HTTPException(404, "alert not found")
    return row
