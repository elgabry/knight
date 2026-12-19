#!/usr/bin/env python
"""Build KNIGHT's own lake database from the HAPI observatory database.

KNIGHT keeps a SEPARATE database (``data/knight_lakes.sqlite``). Until KNIGHT
runs its own pipelines, its Manzala records come from the governed HAPI
production run: this script copies, READ-ONLY from the source,

* the schema of every ``lake*`` table plus ``daily_update_run`` (the run ledger
  those tables reference), exactly as the source defines it;
* the rows for the selected lakes, and only the ``daily_update_run`` rows they
  reference, so foreign keys stay intact;
* the approved boundary files the registry points to, into ``data/lakes/``.

Nothing is computed or infilled. The new database is written to a temporary
file and swapped in only after an integrity and foreign-key check.

Usage:
  python scripts/build_knight_db.py --source /path/to/inwo_observatory.sqlite
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "data" / "knight_lakes.sqlite"
REGISTRY = ROOT / "config" / "northern_lakes.yaml"
RUN_TABLE = "daily_update_run"
# Processing ledgers: schema kept, rows left in the governed source (HAPI). The
# web observatory never reads them and their run-output JSON runs to gigabytes
# (same policy as HAPI's slim public publish). --full-ledger copies them too.
LEDGER_TABLES = {"lake_processing_run"}


def lake_tables(src: sqlite3.Connection) -> list[str]:
    rows = src.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'lake%' ORDER BY name")
    return [name for (name,) in rows]


def copy_schema(src: sqlite3.Connection, dst: sqlite3.Connection, tables: list[str]) -> None:
    wanted = set(tables) | {RUN_TABLE}
    objects = src.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE sql IS NOT NULL "
        "ORDER BY CASE type WHEN 'table' THEN 0 WHEN 'index' THEN 1 ELSE 2 END, name").fetchall()
    for kind, name, table, sql in objects:
        if table in wanted and not name.startswith("sqlite_"):
            dst.execute(sql)


def columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


def copy_rows(src, dst, table: str, where: str, params: tuple) -> int:
    cols = columns(src, table)
    names = ",".join(f'"{c}"' for c in cols)
    rows = src.execute(f'SELECT {names} FROM "{table}" WHERE {where}', params).fetchall()
    dst.executemany(f'INSERT INTO "{table}" ({names}) VALUES ({",".join("?" * len(cols))})', rows)
    return len(rows)


def referenced_runs(src, tables: list[str], lakes: list[str]) -> set[str]:
    runs: set[str] = set()
    marks = ",".join("?" * len(lakes))
    for table in tables:
        for _, _, parent, child, *_ in src.execute(f"PRAGMA foreign_key_list({table})"):
            if parent != RUN_TABLE or "lake_id" not in columns(src, table):
                continue
            query = f'SELECT DISTINCT "{child}" FROM "{table}" WHERE lake_id IN ({marks}) AND "{child}" IS NOT NULL'
            runs.update(value for (value,) in src.execute(query, lakes))
    return runs


def copy_boundaries(source_root: Path, lakes: list[str]) -> list[str]:
    registry = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))
    copied = []
    for lake in registry.get("lakes", []):
        if lake.get("id") not in lakes:
            continue
        geometry = (lake.get("geometry") or {}).get("provisional_monitoring_boundary") or {}
        for key in ("boundary_path", "metadata_path", "uncertainty_path"):
            relative = geometry.get(key)
            if not relative:
                continue
            target = ROOT / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_root / relative, target)
            copied.append(relative)
    return copied


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, required=True, help="HAPI observatory SQLite (read-only)")
    parser.add_argument("--source-root", type=Path, help="HAPI repository root (boundary files); "
                        "default: the source database's grandparent")
    parser.add_argument("--lake", action="append", default=None, help="lake id (repeatable); default manzala")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--force", action="store_true",
                        help="replace an existing KNIGHT database (destroys KNIGHT's own processed records)")
    parser.add_argument("--full-ledger", action="store_true", help="also copy processing-ledger rows")
    args = parser.parse_args()
    lakes = args.lake or ["manzala"]
    if args.out.exists() and not args.force:
        print(f"{args.out} exists; it may hold KNIGHT's own backfilled records. Use --force to replace it.",
              file=sys.stderr)
        return 2
    source_root = (args.source_root or args.source.resolve().parents[1]).resolve()

    src = sqlite3.connect(f"file:{args.source.resolve()}?mode=ro", uri=True)
    tables = lake_tables(src)
    if "lake" not in tables:
        print("source has no lake tables", file=sys.stderr)
        return 2

    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_suffix(".sqlite.tmp")
    tmp.unlink(missing_ok=True)
    dst = sqlite3.connect(tmp)
    dst.execute("PRAGMA foreign_keys=OFF")
    copy_schema(src, dst, tables)

    counts: dict[str, int] = {}
    ledger_skipped = set() if args.full_ledger else LEDGER_TABLES & set(tables)
    data_tables = [table for table in tables if table not in ledger_skipped]
    runs = sorted(referenced_runs(src, data_tables, lakes))
    if runs:
        counts[RUN_TABLE] = copy_rows(src, dst, RUN_TABLE, f"daily_run_id IN ({','.join('?' * len(runs))})",
                                      tuple(runs))
    marks = ",".join("?" * len(lakes))
    for table in data_tables:
        if "lake_id" in columns(src, table):
            counts[table] = copy_rows(src, dst, table, f"lake_id IN ({marks})", tuple(lakes))
    dst.commit()

    fk = dst.execute("PRAGMA foreign_key_check").fetchall()
    integrity = dst.execute("PRAGMA integrity_check").fetchone()[0]
    dst.close()
    if fk or integrity != "ok":
        print(json.dumps({"status": "FAILED", "integrity": integrity, "foreign_key_errors": fk[:20]}))
        tmp.unlink(missing_ok=True)
        return 1
    tmp.replace(args.out)
    boundaries = copy_boundaries(source_root, lakes)
    manifest = {
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_database": str(args.source.resolve()),
        "lakes": lakes,
        "row_counts": counts,
        "boundary_files": boundaries,
        "schema_only_tables": sorted(ledger_skipped),
        "method": "verbatim copy of governed HAPI lake records; no computation or infill",
    }
    args.out.with_suffix(".manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "OK", "out": str(args.out), **manifest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
