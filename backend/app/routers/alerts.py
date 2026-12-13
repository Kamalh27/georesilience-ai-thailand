from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..db import fetch_all, fetch_one
from ..services.autoalerts import generate_for_run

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
    created = await generate_for_run(run_id, run["acquired_at"])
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
