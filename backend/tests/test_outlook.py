import datetime as dt

from app.services import outlook_core as core
from app.services.outlook_alerts import build_forecast_messages

UTC = dt.timezone.utc


def test_grid_points_cover_bbox_and_respect_cap():
    pts = core.grid_points([100.30, 6.85, 100.65, 7.20], 0.1, 16)
    assert 1 <= len(pts) <= 16
    assert all(6.85 < lat < 7.20 and 100.30 < lon < 100.65 for lat, lon in pts)
    assert len(core.grid_points([100.0, 7.0, 100.02, 7.02], 0.1, 16)) == 1   # tiny area: one point


def test_rolling_max_only_counts_windows_ending_in_range():
    mm = [0, 100, 0, 0, 10, 20, 30]
    assert core.rolling_max(mm, 3, 4, 6) == (60, 6)          # 10+20+30
    assert core.rolling_max(mm, 3, 2, 3) == (100, 2)         # window [1..3] includes the 100 mm day
    assert core.rolling_max([None, 5, None], 2, 1, 2) == (5, 1)


def test_area_mean_ignores_missing_points():
    assert core.area_mean([[1, None, 4], [3, None, None]]) == [2, None, 4]


def _rain(ratio3=None, p=None, max_day=0):
    return {"windows": {3: {"ratio": ratio3, "p_exceed": p}}, "max_day_mm": max_day}


def test_classify_levels():
    assert core.classify(_rain(0.3), None)[0] == "normal"
    assert core.classify(_rain(0.55), None)[0] == "watch"
    assert core.classify(_rain(0.8), None)[0] == "warning"
    assert core.classify(_rain(1.05), None)[0] == "severe"
    assert core.classify(_rain(0.3, p=0.25), None)[0] == "warning"          # ensemble raises it
    assert core.classify(_rain(None, max_day=95), None)[0] == "watch"       # TMD very heavy rain, no past event
    lvl, why = core.classify(_rain(0.3), {"ratio": 0.95, "reference_kind": "past flood"})
    assert lvl == "warning" and "river discharge" in why[0]


def test_hold_keeps_raised_level_for_24h():
    now = dt.datetime(2025, 11, 20, 0, tzinfo=UTC)
    recent = [("watch", now - dt.timedelta(hours=23))]
    assert core.hold("normal", recent, now)[0] == "watch"
    assert core.hold("warning", recent, now) == ("warning", None)           # going up is immediate
    assert core.hold("normal", [("watch", now - dt.timedelta(hours=25))], now) == ("normal", None)


def test_next_pass_uses_orbit_repeat():
    t0 = dt.datetime(2026, 11, 25, 23, 2, tzinfo=UTC)
    acq = [(164, t0 - dt.timedelta(days=12)), (164, t0), (70, t0 - dt.timedelta(days=6))]
    nxt = core.next_pass(acq, t0 + dt.timedelta(days=3))
    assert nxt == t0 - dt.timedelta(days=6) + dt.timedelta(days=12)        # orbit 70, 12-day repeat


def _summary(level="warning"):
    return {
        "level": level, "issued_at": "2025-11-20T00:00:00+00:00", "next_pass": "2025-11-23T23:02:00+00:00",
        "governing": {"kind": "rain", "window": 3, "ratio": 0.77},
        "rain": {"windows": {"3": {"forecast": 269.0, "forecast_start": "2025-11-20", "forecast_end": "2025-11-22",
                                   "reference": 350.0, "reference_end": "2025-11-22", "ratio": 0.77,
                                   "p_exceed": 0.2, "members": 51}},
                 "max_day_mm": 95.0, "max_day_date": "2025-11-20"},
        "flow": None,
    }


REF = {"date": "2025-11-24", "population_affected": 2178, "buildings_affected": 410,
       "districts": ["Hat Yai", "Khlong Hoi Khong"], "districts_th": ["อำเภอหาดใหญ่"]}


def test_forecast_messages_are_bilingual_and_traceable():
    th, en = build_forecast_messages({"name": "Hat Yai - Songkhla", "name_th": "หาดใหญ่ - สงขลา"}, _summary(), REF)
    assert en["title"] == "Flood outlook: WARNING - Hat Yai - Songkhla"
    for s in ("269 mm", "77%", "350 mm", "24 Nov 2025", "2,180 people", "20% of the 51", "very heavy", "1784",
              "not an observation", "expected around 24 Nov 2025"):  # 23:02 UTC = 24 Nov ICT
        assert s in en["body"], s
    assert th["title"].startswith("เตือนภัยน้ำท่วม") and "269 มม." in th["body"] and "2568" in th["body"]   # BE year


def test_no_messages_when_normal():
    assert build_forecast_messages({"name": "x"}, _summary("normal"), REF) == []
