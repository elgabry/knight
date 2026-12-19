import base64

import pytest
from fastapi.testclient import TestClient

from apps.northern_lakes.app import app


def _basic(password: str, user: str = "anyone") -> dict:
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("KNIGHT_PASSWORD", "visitor-pw")
    monkeypatch.setenv("KNIGHT_ADMIN_PASSWORD", "admin-pw")
    return TestClient(app)


def test_page_requires_password(client):
    response = client.get("/")
    assert response.status_code == 401
    assert "Basic" in response.headers["www-authenticate"]


def test_wrong_password_rejected(client):
    assert client.get("/", headers=_basic("nope")).status_code == 401


def test_visitor_password_any_username(client):
    response = client.get("/", headers=_basic("visitor-pw", user="whoever"))
    assert response.status_code == 200
    assert "Egypt Northern Lakes Observatory" in response.text


def test_admin_password_also_opens_site(client):
    assert client.get("/", headers=_basic("admin-pw")).status_code == 200


def test_assets_are_gated_too(client):
    assert client.get("/assets/logos/nriag.png").status_code == 401
    assert client.get("/assets/logos/nriag.png", headers=_basic("visitor-pw")).status_code == 200


def test_health_is_open_and_carries_no_data(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "knight-northern-lakes"}


def test_fails_closed_without_password(monkeypatch):
    monkeypatch.delenv("KNIGHT_PASSWORD", raising=False)
    client = TestClient(app)
    assert client.get("/").status_code == 503
    assert client.get("/", headers=_basic("")).status_code == 503
