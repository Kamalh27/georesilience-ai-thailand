import datetime as dt

from app.services.alerts import alert_level, build_messages

BASE = {"name": "Hat Yai", "name_th": "หาดใหญ่", "unit_prefix_th": "อำเภอ", "flooded_km2": 12.34,
        "population_affected": 8123.0, "buildings_affected": 2100, "roads_flooded_km": 41.2,
        "health_affected": 2, "risk_class": "high"}


def test_levels():
    assert alert_level(BASE) == "emergency"                        # > 5000 people
    assert alert_level({**BASE, "population_affected": 800}) == "warning"
    assert alert_level({**BASE, "population_affected": 60, "risk_class": "low", "health_affected": 0}) == "watch"
    assert alert_level({"name": "x", "flooded_km2": 0.01, "population_affected": 3, "risk_class": "very_low"}) is None


def test_messages_bilingual_and_traceable():
    acq = dt.datetime(2025, 11, 23, 23, 3, tzinfo=dt.timezone.utc)
    th, en = build_messages(BASE, acq)
    assert th["lang"] == "th" and en["lang"] == "en"
    # time is rendered in ICT and Buddhist Era for Thai
    assert "24/11/2568" in th["body"] and "06:03" in th["body"]
    assert "24 Nov 2025, 06:03 ICT" in en["body"]
    # every number comes from the input, rounded for people
    assert "12.3" in en["body"] and "8,120" in en["body"] and "2,100" in en["body"]
    assert "อำเภอหาดใหญ่" in th["title"]
    assert "pending official verification" in en["body"] and "1784" in th["body"]


def test_bangkok_prefix_and_missing_thai_name():
    th, _ = build_messages({**BASE, "name": "Don Mueang", "name_th": "ดอนเมือง", "unit_prefix_th": "เขต"}, None)
    assert "เขตดอนเมือง" in th["title"]
    th, _ = build_messages({**BASE, "name": "Bang Sai", "name_th": None, "unit_prefix_th": None}, None)
    assert "อำเภอBang Sai" in th["title"]
