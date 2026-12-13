import datetime as dt

import pytest
from pydantic import ValidationError

from app.routers.monitor import AreaRequest, Window, _minutes_per_run, _slugify

TODAY = dt.date.today()
HAT_YAI = (100.45, 7.0, 100.55, 7.1)


def test_window_accepts_open_ended_and_future_start():
    Window(bbox=HAT_YAI, monitor_start=TODAY - dt.timedelta(days=30))
    Window(bbox=HAT_YAI, monitor_start=TODAY + dt.timedelta(days=10), monitor_end=TODAY + dt.timedelta(days=40))


@pytest.mark.parametrize(
    "kw, msg",
    [
        ({"bbox": (100.55, 7.0, 100.45, 7.1)}, "min_lon"),                     # swapped corners
        ({"bbox": (110.0, 7.0, 110.2, 7.1)}, "within Thailand"),               # Viet Nam
        ({"monitor_end": TODAY - dt.timedelta(days=60)}, "before the start"),
        ({"monitor_start": TODAY - dt.timedelta(days=400)}, "limited to 365 days"),
    ],
)
def test_window_rejects(kw, msg):
    args = {"bbox": HAT_YAI, "monitor_start": TODAY - dt.timedelta(days=30), **kw}
    with pytest.raises(ValidationError, match=msg):
        Window(**args)


def test_area_request_defaults():
    a = AreaRequest(name="Hat Yai city", bbox=HAT_YAI, monitor_start=TODAY)
    assert a.auto_alerts and a.monitor_end is None


def test_slugify():
    assert _slugify("Nakhon Si Thammarat – city") == "nakhon-si-thammarat-city"
    assert _slugify("หาดใหญ่") == "area"  # Thai only: falls back, a suffix keeps it unique


def test_minutes_per_run_scales_with_area():
    assert _minutes_per_run(100) < _minutes_per_run(1500) <= 9
