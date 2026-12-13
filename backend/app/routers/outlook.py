"""Flood outlook per area (forecast rain and river discharge vs the area's past flood) and the
forecast alerts drafted from it."""

from __future__ import annotations

from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..db import fetch_all, fetch_one
from ..services import outlook

router = APIRouter(tags=["outlook"])

FA_COLS = "id, aoi_id, outlook_id, level, lang, title, body, status, reviewed_by, reviewed_at, created_at"


@router.get("/aois/{slug}/outlook")
async def get_outlook(slug: str):
    """Latest outlook for the area (null until the first one is computed) and its forecast alerts."""
    aoi = await fetch_one("SELECT id FROM aois WHERE slug = %s", (slug,))
    if not aoi:
        raise HTTPException(404, "area not found")
    row = await fetch_one(
        """SELECT id, issued_at, level, summary, daily, discharge, reference FROM rain_outlooks
           WHERE aoi_id = %s ORDER BY issued_at DESC LIMIT 1""",
        (aoi["id"],),
    )
    alerts = await fetch_all(
        f"""SELECT {FA_COLS} FROM forecast_alerts
            WHERE aoi_id = %s AND status <> 'superseded' AND created_at > now() - interval '14 days'
            ORDER BY created_at DESC, lang DESC""",
        (aoi["id"],),
    )
    return {"outlook": row, "alerts": alerts}


@router.post("/aois/{slug}/outlook/refresh")
async def refresh_outlook(slug: str):
    """Compute the outlook now instead of waiting for the next scheduled refresh."""
    aoi = await fetch_one(outlook.AOI_SQL + " WHERE a.slug = %s", (slug,))
    if not aoi:
        raise HTTPException(404, "area not found")
    try:
        await outlook.compute(aoi)
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"weather / river forecast service unavailable: {exc}") from exc
    return await get_outlook(slug)


class Review(BaseModel):
    status: Literal["approved", "rejected", "draft"]
    reviewed_by: str | None = None
    body: str | None = None


@router.patch("/forecast-alerts/{alert_id}")
async def review_forecast_alert(alert_id: int, review: Review):
    row = await fetch_one(
        f"""UPDATE forecast_alerts SET status = %s, reviewed_by = %s, body = COALESCE(%s, body),
                   reviewed_at = CASE WHEN %s = 'draft' THEN NULL ELSE now() END
            WHERE id = %s RETURNING {FA_COLS}""",
        (review.status, review.reviewed_by, review.body, review.status, alert_id),
    )
    if not row:
        raise HTTPException(404, "alert not found")
    return row
