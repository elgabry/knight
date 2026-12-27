#!/usr/bin/env python
"""Make the slim database snapshot the web server reads (runs on-prem).

The working database keeps every processing run's full JSON ledger
(``lake_processing_run``, hundreds of MB). The website never reads it, so the
published copy keeps that table's schema and drops its rows; every observation,
raster-asset record, geometry and gap row is copied unchanged. The copy is taken
in one read transaction, so it is consistent even while a backfill writes,
and never needs disk space for a full copy of the working database.

Usage:  python scripts/publish_knight_db.py [--out data/publish/knight_lakes.sqlite]
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "knight_lakes.sqlite"
SCHEMA_ONLY = {"lake_processing_run"}  # copied as an empty table: the website never reads it


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "publish" / "knight_lakes.sqlite")
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)

    # Build the slim copy table by table inside one read transaction on the
    # source (a consistent snapshot even while a backfill writes). Copying
    # everything first and deleting the ledger afterwards needed free disk for
    # the whole working DB plus a VACUUM, which failed once the ledger reached GBs.
    dst = sqlite3.connect(tmp)
    dst.execute("ATTACH DATABASE ? AS src", (f"file:{SOURCE}?mode=ro",))
    dst.execute("BEGIN")
    objects = dst.execute(
        "SELECT type, name, sql FROM src.sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    for kind, name, sql in objects:
        if kind == "table":
            dst.execute(sql)
            if name not in SCHEMA_ONLY:
                dst.execute(f'INSERT INTO main."{name}" SELECT * FROM src."{name}"')
    for kind, _name, sql in objects:
        if kind in ("index", "view", "trigger"):
            dst.execute(sql)
    dst.commit()
    dst.execute("DETACH DATABASE src")
    problems = dst.execute("PRAGMA foreign_key_check").fetchall()
    if problems:
        dst.close()
        tmp.unlink()
        raise SystemExit(f"foreign-key check failed after dropping the ledger: {problems[:5]}")
    counts = {t: dst.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("lake_observation", "lake_raster_asset", "lake_geometry")}
    dst.close()
    tmp.replace(args.out)
    print(f"{args.out}  {args.out.stat().st_size / 1e6:.1f} MB  {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
