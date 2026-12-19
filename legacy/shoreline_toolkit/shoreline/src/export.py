"""Export functions for shoreline data."""

import os
from pathlib import Path

import ee
import geemap
import geopandas as gpd

from . import config


def export_to_drive(
    features: ee.FeatureCollection,
    filename: str,
    folder: str = "shoreline_exports",
) -> ee.batch.Task:
    """
    Export FeatureCollection to Google Drive as shapefile.

    Args:
        features: FeatureCollection to export.
        filename: Output filename (without extension).
        folder: Google Drive folder name.

    Returns:
        Export task (already started).
    """
    task = ee.batch.Export.table.toDrive(
        collection=features,
        description=filename,
        folder=folder,
        fileNamePrefix=filename,
        fileFormat="SHP",
    )
    task.start()
    print(f"Export task started: {filename}")
    return task


def export_to_geojson(
    features: ee.FeatureCollection,
    filename: str,
    output_dir: str | None = None,
) -> Path:
    """
    Export FeatureCollection to local GeoJSON file.

    Args:
        features: FeatureCollection to export.
        filename: Output filename (without extension).
        output_dir: Output directory. Defaults to config.OUTPUT_DIR.

    Returns:
        Path to the created GeoJSON file.
    """
    if output_dir is None:
        output_dir = config.OUTPUT_DIR

    os.makedirs(output_dir, exist_ok=True)
    output_path = Path(output_dir) / f"{filename}.geojson"

    # Convert to GeoDataFrame and save
    gdf = geemap.ee_to_gdf(features)
    gdf.to_file(output_path, driver="GeoJSON")

    print(f"Exported: {output_path}")
    return output_path


def export_to_shapefile(
    features: ee.FeatureCollection,
    filename: str,
    output_dir: str | None = None,
) -> Path:
    """
    Export FeatureCollection to local Shapefile.

    Args:
        features: FeatureCollection to export.
        filename: Output filename (without extension).
        output_dir: Output directory. Defaults to config.OUTPUT_DIR.

    Returns:
        Path to the created Shapefile.
    """
    if output_dir is None:
        output_dir = config.OUTPUT_DIR

    os.makedirs(output_dir, exist_ok=True)
    output_path = Path(output_dir) / f"{filename}.shp"

    # Convert to GeoDataFrame and save
    gdf = geemap.ee_to_gdf(features)
    gdf.to_file(output_path, driver="ESRI Shapefile")

    print(f"Exported: {output_path}")
    return output_path


def export_epoch_shorelines(
    shorelines: dict[int, ee.FeatureCollection],
    output_dir: str | None = None,
    file_format: str = "geojson",
) -> list[Path]:
    """
    Export shorelines for all epochs.

    Args:
        shorelines: Dictionary mapping year to shoreline FeatureCollection.
        output_dir: Output directory.
        file_format: Output format ('geojson' or 'shapefile').

    Returns:
        List of paths to exported files.
    """
    export_func = export_to_geojson if file_format == "geojson" else export_to_shapefile
    paths = []

    for year, features in shorelines.items():
        filename = f"shoreline_{year}"
        path = export_func(features, filename, output_dir)
        paths.append(path)

    return paths
