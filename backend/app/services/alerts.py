"""Bilingual (Thai / English) alert drafts from PostGIS impact + risk results.

Deliberately template-based rather than free LLM generation: every number in a message is
traceable to a database field, nothing is invented, and wording stays consistent across
districts. Drafts are never published automatically; an officer must approve each one
(human-in-the-loop), and every message states that it is a satellite estimate.
"""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

ICT = ZoneInfo("Asia/Bangkok")

LEVEL_TH = {"watch": "เฝ้าระวัง", "warning": "เตือนภัย", "emergency": "ภาวะฉุกเฉิน"}
LEVEL_EN = {"watch": "Flood WATCH", "warning": "Flood WARNING", "emergency": "Flood EMERGENCY"}


def alert_level(d: dict) -> str | None:
    pop = d.get("population_affected") or 0
    km2 = d.get("flooded_km2") or 0
    risk = d.get("risk_class") or "very_low"
    if risk == "very_high" or pop >= 5000:
        return "emergency"
    if risk == "high" or pop >= 500 or (d.get("health_affected") or 0) > 0:
        return "warning"
    if km2 >= 0.1 or pop >= 50:
        return "watch"
    return None


def _n(x: float | int | None) -> str:
    x = float(x or 0)
    if x >= 100:
        return f"{round(x, -1):,.0f}"
    return f"{x:,.0f}"


def _km(x: float | None) -> str:
    return f"{float(x or 0):,.1f}"


def build_messages(d: dict, acquired: dt.datetime | None) -> list[dict]:
    level = alert_level(d)
    if level is None:
        return []
    t = (acquired or dt.datetime.now(dt.timezone.utc)).astimezone(ICT)
    date_en, time_s = t.strftime("%d %b %Y"), t.strftime("%H:%M")
    date_th = f"{t.day}/{t.month}/{t.year + 543}"  # Buddhist Era
    name_en = d["name"]
    name_th = f"{d.get('unit_prefix_th') or 'อำเภอ'}{d.get('name_th') or d['name']}"

    health_en = (f" {d['health_affected']} health facilit{'y' if d['health_affected'] == 1 else 'ies'} "
                 "may be affected.") if d.get("health_affected") else ""
    health_th = f" สถานพยาบาลอาจได้รับผลกระทบ {d['health_affected']} แห่ง" if d.get("health_affected") else ""

    en = {
        "lang": "en",
        "level": level,
        "title": f"{LEVEL_EN[level]} - {name_en}",
        "body": (
            f"Sentinel-1 satellite radar ({date_en}, {time_s} ICT) shows about {_km(d.get('flooded_km2'))} km² of "
            f"new flood water in {name_en}. An estimated {_n(d.get('population_affected'))} people and "
            f"{_n(d.get('buildings_affected'))} buildings are inside the flooded area, and about "
            f"{_km(d.get('roads_flooded_km'))} km of roads may be cut.{health_en} "
            "Avoid flooded roads, move valuables and vulnerable people (older people, children, patients, "
            "people with disabilities) to higher ground, and follow DDPM and local authority instructions. "
            "DDPM hotline 1784. This is a satellite-based estimate pending official verification."
        ),
    }
    th = {
        "lang": "th",
        "level": level,
        "title": f"{LEVEL_TH[level]}น้ำท่วม - {name_th}",
        "body": (
            f"ภาพเรดาร์ดาวเทียม Sentinel-1 วันที่ {date_th} เวลา {time_s} น. พบพื้นที่น้ำท่วมใหม่ประมาณ "
            f"{_km(d.get('flooded_km2'))} ตร.กม. ใน{name_th} คาดว่ามีประชาชนประมาณ {_n(d.get('population_affected'))} คน "
            f"และอาคาร {_n(d.get('buildings_affected'))} หลังอยู่ในพื้นที่น้ำท่วม ถนนอาจถูกตัดขาดประมาณ "
            f"{_km(d.get('roads_flooded_km'))} กม.{health_th} "
            "โปรดหลีกเลี่ยงเส้นทางที่มีน้ำท่วม ขนย้ายทรัพย์สิน และพาผู้สูงอายุ เด็ก ผู้ป่วย และผู้พิการไปยังที่สูง "
            "ปฏิบัติตามคำแนะนำของ ปภ. และหน่วยงานท้องถิ่น สายด่วน ปภ. 1784 "
            "ข้อมูลนี้เป็นการประเมินจากดาวเทียม อยู่ระหว่างการตรวจสอบโดยเจ้าหน้าที่"
        ),
    }
    return [th, en]
