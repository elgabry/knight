#!/usr/bin/env python
"""Pre-render KNIGHT's map layers as web-ready PNG overlays (runs on-prem).

The web server never touches GeoTIFFs or Earth Engine: this script reads every
CURRENT raster asset recorded in the KNIGHT database, reprojects it to Web
Mercator, colours it on a FIXED per-layer scale (so months are comparable) and
writes ``data/maps/<lake>/<layer>/<YYYY-MM>.png`` plus a ``manifest.json`` with
the image corners, scale, legend, source, product and processing versions.
Nodata stays transparent; nothing is interpolated or filled.

Usage:  python scripts/render_knight_maps.py [--lake manzala] [--max-width 1600]
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.warp import Resampling, calculate_default_transform, reproject, transform_bounds

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "knight_lakes.sqlite"
OUT = ROOT / "data" / "maps"

CHLORO = ["#eef6f1", "#b6dcc4", "#6fb38f", "#2f7d63", "#0b4a3e"]
SEDIMENT = ["#f7f4e9", "#e3c98f", "#c08a3e", "#8a5a1f", "#4d3210"]
ALGAE = ["#f2f7e8", "#b9d98a", "#6fb045", "#2f7a2a", "#0f4417"]
THERMAL = ["#fff1d6", "#fcc98a", "#f08f4f", "#c8502d", "#7f1d1d"]
WATER = ["#eef4fa", "#b5d0e8", "#6ea3cf", "#2f6fa8", "#0d3d6e"]

# Single-hue light->dark ramps (magnitude). Fixed scales, chosen from the observed Manzala value ranges (2026 percentiles).
LAYERS = {
    "sentinel2_true_colour": {"kind": "rgb", "vmin": 0.0, "vmax": 0.12, "gamma": 0.8,
                              "label": "true_colour", "unit": "surface reflectance"},
    "sentinel2_ndci_proxy": {"kind": "continuous", "vmin": 0.0, "vmax": 0.7, "palette": CHLORO,
                             "label": "ndci", "unit": "index (relative chl-a indicator)"},
    "sentinel2_turbidity_proxy": {"kind": "continuous", "vmin": 0.0, "vmax": 0.06, "palette": SEDIMENT,
                                  "label": "turbidity", "unit": "red reflectance (relative turbidity)"},
    "sentinel2_fai_proxy": {"kind": "continuous", "vmin": -0.01, "vmax": 0.03, "palette": ALGAE,
                            "label": "fai", "unit": "index (floating algae / vegetation)"},
    "landsat_wst": {"kind": "continuous", "vmin": 14.0, "vmax": 34.0, "palette": THERMAL,
                    "label": "wst", "unit": "°C"},
    "sentinel2_water_mndwi": {"kind": "mask", "colour": "#1f6fb5", "label": "water", "unit": "class"},
    "sentinel2_aquatic_vegetation_candidate": {"kind": "mask", "colour": "#3f8f2f",
                                               "label": "vegetation", "unit": "class"},
    # Landsat 5/7/8/9 record (1984 onwards). Scales from the 1984-2026 Manzala percentiles (p1-p99).
    "landsat_water_extent": {"kind": "mask", "colour": "#1f6fb5", "label": "water", "unit": "class"},
    "landsat_turbidity_proxy": {"kind": "continuous", "vmin": 0.0, "vmax": 0.10, "palette": SEDIMENT,
                                "label": "turbidity", "unit": "red reflectance (relative turbidity)"},
    "landsat_fai_proxy": {"kind": "continuous", "vmin": -0.02, "vmax": 0.06, "palette": ALGAE,
                          "label": "fai", "unit": "index (floating algae / vegetation)"},
    "landsat_aquatic_vegetation_candidate": {"kind": "mask", "colour": "#3f8f2f",
                                             "label": "vegetation", "unit": "class"},
}

# Decade products derived from the monthly Landsat water masks (scripts/build_change_maps.py).
DERIVED = {
    "landsat_water_occurrence": {"kind": "continuous", "vmin": 0.0, "vmax": 1.0, "palette": WATER,
                                 "label": "occurrence", "unit": "fraction of observed months that were water",
                                 "zero_transparent": True},  # never-water pixels stay basemap
    "landsat_water_change": {"kind": "classes", "label": "change", "unit": "class", "classes": [
        {"value": 1, "colour": "#9cc3e0", "label": "permanent_water"},
        {"value": 2, "colour": "#c0502d", "label": "water_lost"},
        {"value": 3, "colour": "#1d4f91", "label": "water_gained"}]},
}


def _rgb(hex_colour: str) -> np.ndarray:
    h = hex_colour.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float64)


def colourise(values: np.ndarray, valid: np.ndarray, spec: dict) -> np.ndarray:
    rgba = np.zeros(values.shape[-2:] + (4,), dtype=np.uint8)
    if spec["kind"] == "rgb":
        scaled = np.clip((values - spec["vmin"]) / (spec["vmax"] - spec["vmin"]), 0, 1) ** spec["gamma"]
        rgba[..., :3] = (np.moveaxis(scaled, 0, -1) * 255).astype(np.uint8)
    elif spec["kind"] == "classes":
        for cls in spec["classes"]:
            on = valid & (values[0] == cls["value"])
            rgba[on, :3] = _rgb(cls["colour"]).astype(np.uint8)
            rgba[on, 3] = 230
        return rgba
    elif spec["kind"] == "mask":
        on = valid & (values[0] >= 0.5)
        rgba[on, :3] = _rgb(spec["colour"]).astype(np.uint8)
        rgba[..., 3] = np.where(on, 200, 0)
        return rgba
    else:
        stops = np.array([_rgb(c) for c in spec["palette"]])
        t = np.clip((values[0] - spec["vmin"]) / (spec["vmax"] - spec["vmin"]), 0, 1) * (len(stops) - 1)
        low = np.floor(t).astype(int).clip(0, len(stops) - 2)
        frac = (t - low)[..., None]
        rgba[..., :3] = (stops[low] * (1 - frac) + stops[low + 1] * frac).astype(np.uint8)
    shown = valid & (values[0] > 0) if spec.get("zero_transparent") else valid
    rgba[..., 3] = np.where(shown, 235, 0)
    return rgba


def render(path: str, spec: dict, max_width: int) -> tuple[Image.Image, list[list[float]]]:
    with rasterio.open(path) as src:
        dst_crs = "EPSG:3857"
        transform, width, height = calculate_default_transform(src.crs, dst_crs, src.width, src.height,
                                                               *src.bounds)
        if width > max_width:
            factor = max_width / width
            width, height = max_width, max(1, round(height * factor))
            transform, _, _ = calculate_default_transform(src.crs, dst_crs, src.width, src.height,
                                                          *src.bounds, dst_width=width, dst_height=height)
        bands = 3 if spec["kind"] == "rgb" else 1
        data = np.full((bands, height, width), np.nan, dtype=np.float64)
        nodata = src.nodata
        for band in range(bands):
            source = src.read(band + 1).astype(np.float64)
            if nodata is not None:
                source[source == nodata] = np.nan
            reproject(source, data[band], src_transform=src.transform, src_crs=src.crs,
                      dst_transform=transform, dst_crs=dst_crs, src_nodata=np.nan, dst_nodata=np.nan,
                      resampling=Resampling.nearest)
        valid = np.all(np.isfinite(data), axis=0)
        left, top = transform * (0, 0)
        right, bottom = transform * (width, height)
        w, s, e, n = transform_bounds(dst_crs, "EPSG:4326", left, bottom, right, top)
    image = Image.fromarray(colourise(np.nan_to_num(data), valid, spec), mode="RGBA")
    return image, [[w, n], [e, n], [e, s], [w, s]]


def save(image: Image.Image, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    # 256-colour palette PNG (alpha kept): ~5x smaller, visually identical at web zoom.
    image.quantize(colors=256, method=Image.Quantize.FASTOCTREE).save(target, optimize=True)


def render_derived(lake: str, max_width: int, manifest: dict) -> None:
    """Decade occurrence + first-vs-last change maps; each entry is a period, not a month."""
    folder = ROOT / "data" / "derived" / lake
    summary_path = folder / "change_summary.json"
    if not summary_path.exists():
        return
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    periods = [("landsat_water_occurrence", label, info["file"], info) for label, info in summary["decades"].items()]
    if "change" in summary:
        change = summary["change"]
        periods.append(("landsat_water_change", f"{change['from']} → {change['to']}", change["file"], change))
    for layer_id, label, name, info in periods:
        spec = DERIVED[layer_id]
        image, corners = render(str(folder / name), spec, max_width)
        slug = label.replace(" → ", "_to_")
        target = OUT / lake / layer_id / f"{slug}.png"
        save(image, target)
        layer = manifest["layers"].setdefault(layer_id, {**spec, "min_valid_months": summary["min_valid_months"],
                                                         "months": []})
        layer["months"].append({"month": slug, "label": label, "file": f"{lake}/{layer_id}/{slug}.png",
                                "corners": corners, "valid_fraction": None, "status": "DERIVED",
                                "source_dataset": "LANDSAT_COLLECTION_2_LEVEL_2",
                                "processing_version": "knight-water-occurrence-1", "summary": info})
        print(f"{layer_id:40s} {label}  {target.stat().st_size // 1024} kB")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake", default="manzala")
    parser.add_argument("--max-width", type=int, default=1600)
    parser.add_argument("--incremental", action="store_true",
                        help="reuse an existing PNG when its manifest entry has the same file, processing "
                             "version and valid fraction; render only new or changed layer-months")
    parser.add_argument("--derived-only", action="store_true",
                        help="re-render only the decade maps into the existing manifest")
    args = parser.parse_args()
    if args.derived_only:
        path = OUT / args.lake / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        for layer_id in DERIVED:
            manifest["layers"].pop(layer_id, None)
        render_derived(args.lake, args.max_width, manifest)
        path.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
        return 0

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    assets = conn.execute(
        """SELECT layer_id, period_start, asset_uri, source_dataset, product_version, processing_version,
                  processing_method, valid_fraction, status, created_at
           FROM lake_raster_asset WHERE lake_id=? AND is_current=1
           ORDER BY layer_id, period_start, created_at""",
        (args.lake,)).fetchall()
    # One image per layer-month. Where the source still marks two processing
    # versions current for the same month, the most recently processed wins.
    latest: dict[tuple[str, str], sqlite3.Row] = {}
    for asset in assets:
        latest[(asset["layer_id"], str(asset["period_start"])[:7])] = asset
    assets = list(latest.values())
    previous = {}
    old_path = OUT / args.lake / "manifest.json"
    if args.incremental and old_path.exists():
        for layer in json.loads(old_path.read_text(encoding="utf-8"))["layers"].values():
            for entry in layer["months"]:
                previous[entry["file"]] = entry
    reused = 0
    manifest = {"lake_id": args.lake, "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "projection": "EPSG:3857 image, corners in EPSG:4326", "layers": {}}
    for asset in assets:
        spec = LAYERS.get(asset["layer_id"])
        if spec is None or not Path(asset["asset_uri"]).exists():
            continue
        month = str(asset["period_start"])[:7]
        target = OUT / args.lake / asset["layer_id"] / f"{month}.png"
        old = previous.get(f"{args.lake}/{asset['layer_id']}/{month}.png")
        if (old and target.exists() and old["processing_version"] == asset["processing_version"]
                and old["valid_fraction"] == asset["valid_fraction"] and old["status"] == asset["status"]):
            manifest["layers"].setdefault(asset["layer_id"], {
                **{k: v for k, v in spec.items() if k != "gamma"}, "months": []})["months"].append(old)
            reused += 1
            continue
        image, corners = render(asset["asset_uri"], spec, args.max_width)
        save(image, target)
        layer = manifest["layers"].setdefault(asset["layer_id"], {
            **{k: v for k, v in spec.items() if k != "gamma"}, "months": []})
        layer["months"].append({
            "month": month, "file": f"{args.lake}/{asset['layer_id']}/{month}.png", "corners": corners,
            "valid_fraction": asset["valid_fraction"], "status": asset["status"],
            "source_dataset": asset["source_dataset"], "product_version": asset["product_version"],
            "processing_version": asset["processing_version"], "processing_method": asset["processing_method"],
        })
        print(f"{asset['layer_id']:40s} {month}  {image.width}x{image.height}  {target.stat().st_size // 1024} kB")
    print(f"reused {reused} unchanged images")
    render_derived(args.lake, args.max_width, manifest)
    (OUT / args.lake).mkdir(parents=True, exist_ok=True)
    boundary = conn.execute(
        """SELECT geometry_role, source_version, path, area_km2 FROM lake_geometry
           WHERE lake_id=? AND is_current=1 ORDER BY created_at DESC LIMIT 1""", (args.lake,)).fetchone()
    if boundary is not None:
        import geopandas as gpd

        gpkg = ROOT / "data" / "lakes" / args.lake / "boundaries" / Path(boundary["path"]).name
        # Display copy only: simplified to ~5 m; the governed boundary is unchanged.
        frame = gpd.read_file(gpkg).to_crs("EPSG:4326")
        import shapely

        frame["geometry"] = shapely.set_precision(frame.geometry.simplify(0.00005, preserve_topology=True).values, 1e-5)
        (OUT / args.lake / "boundary.geojson").write_text(frame.to_json(), encoding="utf-8")
        manifest["boundary"] = {"file": f"{args.lake}/boundary.geojson", "role": boundary["geometry_role"],
                                "version": boundary["source_version"], "area_km2": boundary["area_km2"]}
    (OUT / args.lake / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
