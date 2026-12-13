"""Officer key gate: writes need X-Moderation-Key when MODERATION_KEY is set, except the public form."""

import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import settings
from app.security import officer_ok


@pytest.fixture
def keyed(monkeypatch):
    monkeypatch.setattr(settings, "moderation_key", "s3cret")
    return TestClient(main.app)  # no lifespan: the gate answers before any database access


def test_officer_ok(monkeypatch):
    monkeypatch.setattr(settings, "moderation_key", None)
    assert officer_ok(None)
    monkeypatch.setattr(settings, "moderation_key", "s3cret")
    assert officer_ok("s3cret")
    assert not officer_ok("wrong")
    assert not officer_ok(None)


@pytest.mark.parametrize("method,path", [
    ("POST", "/api/aois"),
    ("PATCH", "/api/aois/hat-yai"),
    ("DELETE", "/api/aois/hat-yai"),
    ("PATCH", "/api/alerts/1"),
    ("POST", "/api/runs"),
    ("PATCH", "/api/reports/1"),
    ("POST", "/api/aois/hat-yai/outlook/refresh"),
])
def test_writes_need_key(keyed, method, path):
    assert keyed.request(method, path).status_code == 401
    assert keyed.request(method, path, headers={"X-Moderation-Key": "wrong"}).status_code == 401


def test_public_report_form_is_open(keyed):
    # reaches the endpoint (form validation fails without fields) instead of the 401 gate
    assert keyed.post("/api/reports").status_code == 422
