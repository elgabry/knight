#!/usr/bin/env python
"""Decade water-occurrence and water-change maps from the monthly Landsat water masks.

Input: every current ``landsat_water_extent`` raster in KNIGHT's database (one
per month; 1 water, 0 not water, 255 no valid observation). Per pixel and
decade, occurrence = water months / valid months, counted only where the pixel
was actually observed, and only reported where it was observed in at least
``--min-valid`` months (otherwise nodata). Nothing is interpolated.

Change map (first vs last decade, each pixel needs both): 1 permanent water,
2 water lost (>= 50% then < 50% now), 3 water gained, 4 never water (< 50% both).
Outputs: data/derived/<lake>/water_occurrence_<decade>.tif and
water_change_<first>_<last>.tif (+ a JSON summary with areas).
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

import numpy as np
import rasterio

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "knight_lakes.sqlite"
DECADES = [("1984-1989", 1984, 1989), ("1990s", 1990, 1999), ("2000s", 2000, 2009),
           ("2010s", 2010, 2019), ("2020s", 2020, 2099)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake", default="manzala")
    parser.add_argument("--min-valid", type=int, default=12, help="valid months a pixel needs per decade")
    args = parser.parse_args()
    out_dir = ROOT / "data" / "derived" / args.lake
    out_dir.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = conn.execute(
        """SELECT period_start, asset_uri FROM lake_raster_asset
           WHERE lake_id=? AND layer_id='landsat_water_extent' AND is_current=1
           ORDER BY period_start, created_at""", (args.lake,)).fetchall()
    by_month = {str(p)[:7]: uri for p, uri in rows}  # latest processing per month wins
    if not by_month:
        print("no landsat_water_extent rasters yet")
        return 1

    profile, summary = None, {"lake_id": args.lake, "min_valid_months": args.min_valid, "decades": {}}
    occurrence = {}
    for label, y0, y1 in DECADES:
        months = [m for m in by_month if y0 <= int(m[:4]) <= y1]
        if not months:
            continue
        water = valid = None
        for month in months:
            with rasterio.open(by_month[month]) as src:
                band = src.read(1)
                if profile is None:
                    profile, pixel_km2 = src.profile, abs(src.transform.a * src.transform.e) / 1e6
                    shape = band.shape
                if band.shape != shape:
                    raise ValueError(f"{month}: grid {band.shape} differs from {shape}")
            observed = band != 255
            water = (band == 1).astype(np.uint16) if water is None else water + (band == 1)
            valid = observed.astype(np.uint16) if valid is None else valid + observed
        frac = np.where(valid >= args.min_valid, water / np.maximum(valid, 1), np.nan).astype("float32")
        occurrence[label] = frac
        target = out_dir / f"water_occurrence_{label}.tif"
        with rasterio.open(target, "w", **{**profile, "dtype": "float32", "nodata": np.nan, "count": 1,
                                           "compress": "deflate"}) as dst:
            dst.write(frac, 1)
        summary["decades"][label] = {
            "months_with_raster": len(months), "file": target.name,
            "water_area_km2_ge50pct": round(float(np.nansum(frac >= 0.5) * pixel_km2), 1),
            "observed_area_km2": round(float(np.sum(np.isfinite(frac)) * pixel_km2), 1),
        }
        print(f"{label:10s} {len(months):3d} months  water>=50%: {summary['decades'][label]['water_area_km2_ge50pct']} km2")

    labels = list(occurrence)
    if len(labels) >= 2:
        first, last = occurrence[labels[0]], occurrence[labels[-1]]
        both = np.isfinite(first) & np.isfinite(last)
        before, now = first >= 0.5, last >= 0.5
        change = np.full(first.shape, 255, dtype="uint8")
        change[both & before & now] = 1
        change[both & before & ~now] = 2
        change[both & ~before & now] = 3
        change[both & ~before & ~now] = 4
        target = out_dir / f"water_change_{labels[0]}_{labels[-1]}.tif"
        with rasterio.open(target, "w", **{**profile, "dtype": "uint8", "nodata": 255, "count": 1,
                                           "compress": "deflate"}) as dst:
            dst.write(change, 1)
        summary["change"] = {"file": target.name, "from": labels[0], "to": labels[-1], **{
            name: round(float(np.sum(change == code) * pixel_km2), 1)
            for code, name in ((1, "permanent_water_km2"), (2, "water_lost_km2"), (3, "water_gained_km2"))}}
        print(json.dumps(summary["change"]))
    (out_dir / "change_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
