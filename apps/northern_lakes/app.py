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

from fastapi import FastAPI, Request, Response
from fastapi.staticfiles import StaticFiles

STATIC = Path(__file__).resolve().parent / "static"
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


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
