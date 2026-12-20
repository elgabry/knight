#!/usr/bin/env python
"""Backfill a lake's monthly record and maps, 1984 -> today, into KNIGHT's database.

Runs the pinned HAPI engine's governed processor (``process_month``) month by
month against KNIGHT's OWN database and Earth Engine project, with raster
materialisation ON, so every month gets its maps as well as its lake-wide
values. Rasters land beside the database (``data/rasters/lakes/<lake>/...``).

* Landsat 5/7/8/9 Collection 2 L2 (1984 ->): open water + water-surface
  temperature, series and maps.
* Landsat condition (1984 ->, ``--dataset landsat_condition``): turbidity,
  floating algae (FAI) and vegetation proxies, series and maps; a separate
  record from Sentinel-2 (not cross-sensor harmonized; no NDCI).
* Sentinel-2 (2015-06 ->): NDCI, FAI, turbidity, vegetation, water, series and
  maps (true colour exceeds the synchronous download size and needs the engine's
  Drive export path; see --no-sentinel2-rasters).

Resumable: the engine skips a month whose inputs and outputs are unchanged, and
every month is its own atomic transaction, so an interrupted run just continues.
A failed month is logged and retried on the next run; it is never filled in.

Usage:
  python scripts/backfill_history.py --dry-run
  python scripts/backfill_history.py --dataset landsat --from 1984-03 --to 1990-12
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from apps.northern_lakes.engine import ensure_engine  # noqa: E402

DB = ROOT / "data" / "knight_lakes.sqlite"
LOG = ROOT / "data" / "backfill_log.jsonl"
STARTS = {"landsat": "1984-03", "landsat_condition": "1984-03", "sentinel2": "2015-06"}


def months(start: str, end: str) -> list[str]:
    year, month = map(int, start.split("-"))
    stop = tuple(map(int, end.split("-")))
    out = []
    while (year, month) <= stop:
        out.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake", default="manzala")
    parser.add_argument("--dataset", action="append", choices=sorted(STARTS),
                        help="repeatable; default landsat and sentinel2")
    parser.add_argument("--from", dest="start", help="first month YYYY-MM (default: dataset start)")
    parser.add_argument("--to", dest="end", default=datetime.now(timezone.utc).strftime("%Y-%m"))
    parser.add_argument("--newest-first", action="store_true", help="process recent months first")
    parser.add_argument("--no-sentinel2-rasters", action="store_true")
    parser.add_argument("--max-months", type=int, help="stop after N months (pilot runs)")
    parser.add_argument("--dry-run", action="store_true", help="print the plan; no Earth Engine calls")
    args = parser.parse_args()

    datasets = args.dataset or ["landsat", "sentinel2"]
    plan = {d: months(max(args.start or STARTS[d], STARTS[d]), args.end) for d in datasets}
    if args.newest_first:
        plan = {d: list(reversed(m)) for d, m in plan.items()}
    os.environ.setdefault("GEE_PROJECT_ID", os.getenv("KNIGHT_GEE_PROJECT", "knight-484710"))
    print(json.dumps({"lake": args.lake, "database": str(DB), "gee_project": os.environ["GEE_PROJECT_ID"],
                      **{d: f"{m[0]}..{m[-1]} ({len(m)} months)" for d, m in plan.items() if m}}, indent=2))
    if args.dry_run:
        return 0

    ensure_engine()
    from core.analytics.lakes.processor import prepare_processing_context, process_month
    from core.lakes.config import load_lakes

    lakes = {lake.lake_id: lake for lake in load_lakes(ROOT / "config" / "northern_lakes.yaml", root=ROOT)}
    lake = lakes[args.lake]
    context = prepare_processing_context(lake)
    done = failed = 0
    with LOG.open("a", encoding="utf-8") as log:
        for dataset, todo in plan.items():
            rasters = not (dataset == "sentinel2" and args.no_sentinel2_rasters)
            for month in todo:
                if args.max_months and done + failed >= args.max_months:
                    break
                started = time.time()
                record = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                          "lake": lake.lake_id, "dataset": dataset, "month": month}
                try:
                    result = process_month(lake, dataset=dataset, month=month, database=DB, daily_run_id=None,
                                           materialize_rasters=rasters, processing_context=context)
                    record.update(status=result.get("status"), rasters=result.get("rasters"),
                                  inserted=result.get("inserted"), revised=result.get("revised"))
                    done += 1
                except Exception as exc:  # one bad month must not stop the archive
                    record.update(status="FAILED", error=f"{type(exc).__name__}: {exc}"[:500])
                    failed += 1
                record["seconds"] = round(time.time() - started, 1)
                log.write(json.dumps(record) + "\n")
                log.flush()
                print(f"{dataset:9s} {month}  {record['status']:24s} {record['seconds']:6.1f}s"
                      + (f"  {record.get('error', '')[:120]}" if record["status"] == "FAILED" else ""))
    print(json.dumps({"processed": done, "failed": failed, "log": str(LOG)}))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
