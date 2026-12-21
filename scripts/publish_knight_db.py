#!/usr/bin/env python
"""Make the slim database snapshot the web server reads (runs on-prem).

The working database keeps every processing run's full JSON ledger
(``lake_processing_run``, hundreds of MB). The website never reads it, so the
published copy keeps that table's schema and drops its rows; every observation,
raster-asset record, geometry and gap row is copied unchanged. The copy is taken
with SQLite's online backup, so it is consistent even while a backfill writes.

Usage:  python scripts/publish_knight_db.py [--out data/publish/knight_lakes.sqlite]
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "knight_lakes.sqlite"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "publish" / "knight_lakes.sqlite")
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)

    src = sqlite3.connect(f"file:{SOURCE}?mode=ro", uri=True, timeout=60)
    dst = sqlite3.connect(tmp)
    src.backup(dst)
    src.close()
    dst.execute("DELETE FROM lake_processing_run")
    dst.commit()
    problems = dst.execute("PRAGMA foreign_key_check").fetchall()
    if problems:
        dst.close()
        tmp.unlink()
        raise SystemExit(f"foreign-key check failed after dropping the ledger: {problems[:5]}")
    dst.execute("VACUUM")
    counts = {t: dst.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("lake_observation", "lake_raster_asset", "lake_geometry")}
    dst.close()
    tmp.replace(args.out)
    print(f"{args.out}  {args.out.stat().st_size / 1e6:.1f} MB  {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
