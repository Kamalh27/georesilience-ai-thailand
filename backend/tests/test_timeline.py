import datetime as dt

from app.routers.runs import same_event


def run(id, day, name):
    return {"id": id, "acquired_at": dt.datetime.fromisoformat(day + "T23:00:00+00:00"), "event_name": name}


ROWS = [
    run(48, "2023-12-23", "Deep South flood, Dec 2023"),
    run(49, "2023-12-29", "Deep South flood, Dec 2023"),
    run(50, "2024-11-23", "Deep South flood, Nov-Dec 2024"),
    run(51, "2024-11-29", "Deep South flood, Nov-Dec 2024"),
    run(3, "2024-12-01", "Deep South flood, Nov-Dec 2024"),   # manual re-run kept the event name
    run(5, "2025-11-25", "NRT 2025-11-25 sentinel-1d"),
    run(4, "2025-12-01", "NRT 2025-12-01 sentinel-1d"),
    run(20, "2025-12-07", "Manual check 2025-12-13"),
    run(8, "2026-11-24", "NRT 2026-11-24 sentinel-1c"),
    run(21, "2026-11-30", "Back-fill 2026-11-30 sentinel-1d"),
]


def ids(run_id):
    return [r["id"] for r in same_event(ROWS, run_id)]


def test_named_event_keeps_only_its_own_passes():
    assert ids(49) == [48, 49]
    assert ids(50) == [50, 51, 3]


def test_monitoring_passes_split_by_gap():
    assert ids(4) == [5, 4, 20]
    assert ids(21) == [8, 21]


def test_unknown_run_is_empty():
    assert ids(999) == []
