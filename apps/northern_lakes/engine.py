"""Locate the pinned HAPI engine and make ``core.*`` importable.

KNIGHT uses the HAPI engine as a shared library, never a vendored copy. The
checkout lives in ``engine/hapi`` (see ``scripts/fetch_engine.sh``) or wherever
``HAPI_ENGINE_ROOT`` points.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
LOCK_FILE = REPO_ROOT / "engine.lock"


def pinned_commit() -> str | None:
    for line in LOCK_FILE.read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "commit":
            return value.strip()
    return None


def engine_root() -> Path:
    return Path(os.getenv("HAPI_ENGINE_ROOT") or REPO_ROOT / "engine" / "hapi").resolve()


def ensure_engine() -> Path:
    root = engine_root()
    if not (root / "core" / "lakes" / "service.py").exists():
        raise RuntimeError(
            f"HAPI engine not found at {root}; run scripts/fetch_engine.sh or set HAPI_ENGINE_ROOT")
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    return root
