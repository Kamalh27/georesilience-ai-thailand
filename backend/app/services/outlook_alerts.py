"""Bilingual (Thai / English) forecast alert drafts from a flood outlook.

Template-based like the impact alerts (services/alerts.py): every number comes from the
outlook, nothing is invented. Each message says it is a model forecast, compares with the
area's own past flood in plain words, and points to the next satellite radar check. Drafts are
never sent automatically; an officer approves, edits or rejects each one.
"""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

ICT = ZoneInfo("Asia/Bangkok")

LEVEL_EN = {"watch": "Flood outlook: WATCH", "warning": "Flood outlook: WARNING", "severe": "Flood outlook: SEVERE"}
LEVEL_TH = {"watch": "เฝ้าระวังน้ำท่วม", "warning": "เตือนภัยน้ำท่วม", "severe": "เตือนภัยน้ำท่วมรุนแรง"}
MONTH_TH = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]


def _en(d: str | dt.date | None) -> str:
    if not d:
        return "-"
    d = dt.date.fromisoformat(d) if isinstance(d, str) else d
    return f"{d.day} {d.strftime('%b %Y')}"


def _th(d: str | dt.date | None) -> str:
    if not d:
        return "-"
    d = dt.date.fromisoformat(d) if isinstance(d, str) else d
    return f"{d.day} {MONTH_TH[d.month - 1]} {d.year + 543}"


def _range_en(a: str | None, b: str | None) -> str:
    return _en(b) if not a or a == b else f"{_en(a)} to {_en(b)}"


def _range_th(a: str | None, b: str | None) -> str:
    return _th(b) if not a or a == b else f"{_th(a)} ถึง {_th(b)}"


def _n(x) -> str:
    x = float(x or 0)
    return f"{round(x, -1):,.0f}" if x >= 100 else f"{x:,.0f}"


def build_forecast_messages(aoi: dict, s: dict, ref: dict | None) -> list[dict]:
    level = s["level"]
    if level == "normal":
        return []
    issued = dt.datetime.fromisoformat(s["issued_at"]).astimezone(ICT)
    name_en, name_th = aoi["name"], aoi.get("name_th") or aoi["name"]
    gov = s.get("governing") or {}
    rain, flow = s["rain"], s.get("flow")
    w = str(gov.get("window") or 1) if gov.get("kind") != "flow" else max(
        rain["windows"], key=lambda k: rain["windows"][k]["ratio"] or 0)
    rw = rain["windows"][w]

    # --- rainfall sentence
    en_rain = th_rain = ""
    if rw.get("ratio") is not None and ref:
        en_rain = (
            f"The ECMWF weather forecast (issued {_en(issued.date())}, {issued:%H:%M} ICT) gives up to "
            f"{rw['forecast']:.0f} mm of rain over the area in {w} day{'s' if w != '1' else ''} "
            f"({_range_en(rw['forecast_start'], rw['forecast_end'])}). That is {rw['ratio']:.0%} of the "
            f"{rw['reference']:.0f} mm the same model gave before the flood mapped on {_en(ref['date'])}"
        )
        th_rain = (
            f"พยากรณ์อากาศ ECMWF (ออกเมื่อ {_th(issued.date())} เวลา {issued:%H:%M} น.) คาดว่าจะมีฝนสะสมสูงสุด "
            f"{rw['forecast']:.0f} มม. ใน {w} วัน ({_range_th(rw['forecast_start'], rw['forecast_end'])}) "
            f"คิดเป็น {rw['ratio']:.0%} ของปริมาณฝน {rw['reference']:.0f} มม. จากแบบจำลองเดียวกันก่อนเหตุน้ำท่วมวันที่ "
            f"{_th(ref['date'])}"
        )
        if ref.get("population_affected"):
            dist_en = ", ".join(ref.get("districts") or [])
            dist_th = " ".join(ref.get("districts_th") or [])
            en_rain += (f", when an estimated {_n(ref['population_affected'])} people and "
                        f"{_n(ref['buildings_affected'])} buildings were in flooded areas"
                        f"{f' (mostly {dist_en})' if dist_en else ''}")
            th_rain += (f" ซึ่งครั้งนั้นมีประชาชนประมาณ {_n(ref['population_affected'])} คน และอาคาร "
                        f"{_n(ref['buildings_affected'])} หลังอยู่ในพื้นที่น้ำท่วม"
                        f"{f' (ส่วนใหญ่ใน{dist_th})' if dist_th else ''}")
        en_rain += "."
        if rw.get("p_exceed"):
            en_rain += (f" {rw['p_exceed']:.0%} of the {rw['members']} ensemble forecasts reach or exceed that "
                        "amount.")
            th_rain += f" และ {rw['p_exceed']:.0%} ของผลพยากรณ์ชุด {rw['members']} ชุดมีฝนเท่ากับหรือมากกว่าครั้งนั้น"
        if rain.get("max_day_mm", 0) >= 90.1:
            en_rain += (f" Up to {rain['max_day_mm']:.0f} mm is forecast on {_en(rain['max_day_date'])}, very heavy "
                        "rain (TMD: more than 90 mm in a day).")
            th_rain += (f" โดยวันที่ {_th(rain['max_day_date'])} คาดว่าจะมีฝน {rain['max_day_mm']:.0f} มม. "
                        "ซึ่งเป็นฝนตกหนักมาก (มากกว่า 90 มม. ต่อวัน)")
    elif rain.get("max_day_mm", 0) >= 90.1:
        en_rain = (f"The ECMWF weather forecast (issued {_en(issued.date())}, {issued:%H:%M} ICT) gives up to "
                   f"{rain['max_day_mm']:.0f} mm of rain over the area on {_en(rain['max_day_date'])}, which is "
                   "very heavy rain (TMD: more than 90 mm in a day).")
        th_rain = (f"พยากรณ์อากาศ ECMWF (ออกเมื่อ {_th(issued.date())} เวลา {issued:%H:%M} น.) คาดว่าจะมีฝน "
                   f"{rain['max_day_mm']:.0f} มม. ในวันที่ {_th(rain['max_day_date'])} ซึ่งเป็นฝนตกหนักมาก "
                   "(เกณฑ์กรมอุตุนิยมวิทยา: มากกว่า 90 มม. ต่อวัน)")

    # --- river sentence (only when the river is part of the reason)
    en_flow = th_flow = ""
    if flow and flow.get("ratio") is not None and flow["ratio"] >= 0.75:
        ref_en = "the peak of the past flood" if flow["reference_kind"] == "past flood" else "the highest flow of the past 5 years"
        ref_th = "ระดับสูงสุดของเหตุน้ำท่วมครั้งก่อน" if flow["reference_kind"] == "past flood" else "ระดับสูงสุดในรอบ 5 ปี"
        en_flow = (f" The main river is forecast (GloFAS) to peak at about {_n(flow['peak'])} m³/s on "
                   f"{_en(flow['peak_date'])}, {flow['ratio']:.0%} of {ref_en} ({_n(flow['reference'])} m³/s, "
                   f"{_en(flow['reference_date'])}).")
        th_flow = (f" แม่น้ำสายหลักคาดว่าจะมีปริมาณน้ำสูงสุดประมาณ {_n(flow['peak'])} ลบ.ม./วินาที ในวันที่ "
                   f"{_th(flow['peak_date'])} คิดเป็น {flow['ratio']:.0%} ของ{ref_th} ({_n(flow['reference'])} ลบ.ม./วินาที "
                   f"วันที่ {_th(flow['reference_date'])}) (GloFAS)")

    nxt = s.get("next_pass")
    nxt_d = dt.datetime.fromisoformat(nxt).astimezone(ICT).date() if nxt else None
    en_next = (f" The next Sentinel-1 radar pass, expected around {_en(nxt_d)}, will show whether flooding has "
               "started." if nxt_d else "")
    th_next = (f" ดาวเทียมเรดาร์ Sentinel-1 จะบันทึกภาพครั้งถัดไปประมาณวันที่ {_th(nxt_d)} เพื่อตรวจสอบว่าเกิดน้ำท่วมแล้วหรือไม่"
               if nxt_d else "")

    en = {
        "lang": "en", "level": level,
        "title": f"{LEVEL_EN[level]} - {name_en}",
        "body": (
            f"{en_rain}{en_flow}{en_next} "
            "Clear drains, prepare to move valuables, vehicles and vulnerable people (older people, children, "
            "patients, people with disabilities) to higher ground, and check evacuation routes. Follow TMD and DDPM "
            "advisories; DDPM hotline 1784. This is a model forecast, not an observation, and can change."
        ).strip(),
    }
    th = {
        "lang": "th", "level": level,
        "title": f"{LEVEL_TH[level]} - {name_th}",
        "body": (
            f"{th_rain}{th_flow}{th_next} "
            "โปรดลอกท่อระบายน้ำ เตรียมขนย้ายทรัพย์สิน ยานพาหนะ และพาผู้สูงอายุ เด็ก ผู้ป่วย และผู้พิการไปยังที่สูง "
            "ตรวจสอบเส้นทางอพยพ ติดตามประกาศของกรมอุตุนิยมวิทยาและ ปภ. สายด่วน ปภ. 1784 "
            "ข้อมูลนี้เป็นผลพยากรณ์จากแบบจำลอง ไม่ใช่การตรวจวัดจริง และอาจเปลี่ยนแปลงได้"
        ).strip(),
    }
    return [th, en]
