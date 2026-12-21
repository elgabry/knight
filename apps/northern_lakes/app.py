"""KNIGHT · Egypt Northern Lakes Observatory -- web entry point.

Served at https://hapi.africa-admir.org/knight behind Caddy's
``handle_path /knight/*`` (the prefix is stripped before it reaches this app),
so every page uses RELATIVE asset/API paths.

Access: ONE shared site password, no accounts (the HAPI pattern). HTTP Basic
over the whole site; any username, only the password is checked.
``KNIGHT_PASSWORD`` is the visitor password; ``KNIGHT_ADMIN_PASSWORD`` (optional)
is also accepted site-wide and will gate admin pages and uploads. Unlike
HAPI's public site, KNIGHT FAILS CLOSED: with no visitor password configured it
serves nothing but the health check.
"""
from __future__ import annotations

import base64
import hmac
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from apps.northern_lakes.engine import REPO_ROOT, ensure_engine, pinned_commit

STATIC = Path(__file__).resolve().parent / "static"
DB_PATH = Path(os.getenv("KNIGHT_DB") or REPO_ROOT / "data" / "knight_lakes.sqlite")
MAPS_DIR = Path(os.getenv("KNIGHT_MAPS_DIR") or REPO_ROOT / "data" / "maps")
LAKES_YAML = REPO_ROOT / "config" / "northern_lakes.yaml"
ZONES_YAML = REPO_ROOT / "config" / "lake_zones.yaml"

# Series the observatory serves. Each is a real observed/derived monthly
# record in the KNIGHT database; nothing outside this list is exposed.
SERIES = {
    "landsat_open_water_area_km2", "open_water_area_km2", "s1_open_water_area_km2_ascending",
    "aquatic_vegetation_candidate_area_km2", "ndci", "fai", "turbidity_proxy", "wst_mean_c",
    "landsat_turbidity_proxy", "landsat_fai", "landsat_aquatic_vegetation_candidate_area_km2",
}
_AUTH_EXEMPT = frozenset({"/healthz"})
REALM = 'Basic realm="KNIGHT Northern Lakes Observatory"'


def _password(name: str) -> str:
    return os.getenv(name, "").strip()


def _authorized(header: str, accepted: list[str]) -> bool:
    if not header.startswith("Basic "):
        return False
    try:
        _user, _, supplied = base64.b64decode(header[6:]).decode("utf-8", "replace").partition(":")
    except Exception:
        return False
    return any(hmac.compare_digest(supplied, secret) for secret in accepted)


app = FastAPI(title="KNIGHT · Egypt Northern Lakes Observatory", docs_url=None, redoc_url=None,
              openapi_url=None)


app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def _password_gate(request: Request, call_next):
    if request.url.path in _AUTH_EXEMPT:
        return await call_next(request)
    visitor = _password("KNIGHT_PASSWORD")
    if not visitor:
        return Response("KNIGHT access is not configured.", status_code=503)
    accepted = [visitor] + [p for p in [_password("KNIGHT_ADMIN_PASSWORD")] if p]
    if not _authorized(request.headers.get("authorization", ""), accepted):
        return Response("Authentication required.", status_code=401,
                        headers={"WWW-Authenticate": REALM})
    response = await call_next(request)
    if request.url.path.endswith((".html", "/")):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response


@app.get("/healthz")
def healthz() -> dict:
    """Liveness only: carries no observatory data, so it is open."""
    return {"status": "ok", "service": "knight-northern-lakes"}


_service = None


def service():
    """The HAPI engine's LakeService over KNIGHT's own registry and database."""
    global _service
    if _service is None:
        if not DB_PATH.exists():
            raise HTTPException(503, "The KNIGHT database is not available yet.")
        ensure_engine()
        from core.lakes.service import LakeService

        _service = LakeService(DB_PATH, lakes_path=LAKES_YAML, zones_path=ZONES_YAML, root=REPO_ROOT)
    return _service


def _lake(lake_id: str):
    try:
        return service().lake(lake_id)
    except KeyError:
        raise HTTPException(404, f"unknown lake {lake_id!r}") from None


def _series(variable: str) -> str:
    if variable not in SERIES:
        raise HTTPException(404, f"unknown series {variable!r}")
    return variable


@app.get("/api/about")
def about() -> dict:
    return {"service": "knight-northern-lakes", "engine": "HAPI", "engine_commit": pinned_commit(),
            "database": DB_PATH.name, "series": sorted(SERIES)}


@app.get("/api/lakes")
def lakes() -> list[dict]:
    return service().list_lakes()


@app.get("/api/lakes/{lake_id}/summary")
def lake_summary(lake_id: str) -> dict:
    return service().summary(_lake(lake_id).lake_id)


COMPACT_FIELDS = ("observation_time", "value", "unit", "valid_fraction", "quality_state", "period_status",
                  "source_dataset", "processing_version", "native_variable", "is_gap")


@app.get("/api/lakes/{lake_id}/timeseries")
def lake_timeseries(lake_id: str, variable: str = Query(...), zone: str = "WHOLE_LAKE",
                    compact: bool = False) -> dict:
    """``compact=true`` keeps only the fields the dashboard draws (no scene lists)."""
    payload = service().timeseries(_lake(lake_id).lake_id, _series(variable), zone)
    if compact:
        payload["series"] = [{k: row.get(k) for k in COMPACT_FIELDS if k in row} for row in payload["series"]]
    return payload


@app.get("/api/lakes/{lake_id}/comparisons")
def lake_comparisons(lake_id: str, variable: str = Query(...), zone: str = "WHOLE_LAKE") -> dict:
    return service().comparisons(_lake(lake_id).lake_id, _series(variable), zone)


if MAPS_DIR.is_dir():
    app.mount("/maps", StaticFiles(directory=MAPS_DIR), name="maps")
app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
