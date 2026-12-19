"""Lake API over KNIGHT's own database (skipped until the DB and engine exist)."""
import base64

import pytest
from fastapi.testclient import TestClient

from apps.northern_lakes import app as knight
from apps.northern_lakes.engine import engine_root

pytestmark = pytest.mark.skipif(
    not knight.DB_PATH.exists() or not (engine_root() / "core" / "lakes").exists(),
    reason="KNIGHT database or pinned HAPI engine not present")

AUTH = {"Authorization": "Basic " + base64.b64encode(b"x:pw").decode()}


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("KNIGHT_PASSWORD", "pw")
    return TestClient(knight.app)


def test_api_requires_password(client):
    assert client.get("/api/lakes").status_code == 401


def test_summary_and_series(client):
    summary = client.get("/api/lakes/manzala/summary", headers=AUTH).json()
    assert summary["lake_id"] == "manzala" and summary["data_status"] == "AVAILABLE"
    payload = client.get("/api/lakes/manzala/timeseries?variable=landsat_open_water_area_km2", headers=AUTH).json()
    assert payload["coverage"]["gap_policy"] == "EXPLICIT_NULL_NO_INTERPOLATION"
    assert payload["coverage"]["start_month"] <= "1985-01"
    gaps = [row for row in payload["series"] if row["is_gap"]]
    assert all(row["value"] is None for row in gaps)


def test_unknown_lake_and_series_are_404(client):
    assert client.get("/api/lakes/nowhere/summary", headers=AUTH).status_code == 404
    assert client.get("/api/lakes/manzala/timeseries?variable=evil", headers=AUTH).status_code == 404


def test_about_names_pinned_engine(client):
    about = client.get("/api/about", headers=AUTH).json()
    assert about["engine"] == "HAPI" and len(about["engine_commit"]) == 40


def test_compact_series_drops_scene_lists(client):
    full = client.get("/api/lakes/manzala/timeseries?variable=ndci", headers=AUTH).json()
    compact = client.get("/api/lakes/manzala/timeseries?variable=ndci&compact=true", headers=AUTH).json()
    assert len(compact["series"]) == len(full["series"])
    assert "source_scene_ids_json" not in compact["series"][-1]
    assert compact["series"][-1]["value"] == full["series"][-1]["value"]
