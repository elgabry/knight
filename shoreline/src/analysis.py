"""Erosion and accretion analysis between shoreline epochs."""

from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString, MultiLineString
from shapely.ops import nearest_points


def load_shorelines(output_dir: str, epochs: list[int]) -> dict[int, gpd.GeoDataFrame]:
    """
    Load shoreline GeoDataFrames from exported files.

    Args:
        output_dir: Directory containing shoreline files.
        epochs: List of epoch years to load.

    Returns:
        Dictionary mapping year to GeoDataFrame.
    """
    shorelines = {}
    output_path = Path(output_dir)

    for year in epochs:
        geojson_path = output_path / f"shoreline_{year}.geojson"
        shp_path = output_path / f"shoreline_{year}.shp"

        if geojson_path.exists():
            shorelines[year] = gpd.read_file(geojson_path)
        elif shp_path.exists():
            shorelines[year] = gpd.read_file(shp_path)
        else:
            print(f"Warning: No shoreline file found for {year}")

    return shorelines


def calculate_area_change(
    shorelines: dict[int, gpd.GeoDataFrame],
) -> pd.DataFrame:
    """
    Calculate area changes between consecutive epochs.

    Positive values indicate accretion (land gain).
    Negative values indicate erosion (land loss).

    Args:
        shorelines: Dictionary mapping year to shoreline GeoDataFrame.

    Returns:
        DataFrame with area change statistics.
    """
    epochs = sorted(shorelines.keys())
    results = []

    for i in range(len(epochs) - 1):
        year1, year2 = epochs[i], epochs[i + 1]
        gdf1 = shorelines[year1]
        gdf2 = shorelines[year2]

        # Ensure same CRS
        if gdf1.crs != gdf2.crs:
            gdf2 = gdf2.to_crs(gdf1.crs)

        # Dissolve all geometries into single multipolygon
        poly1 = gdf1.union_all()
        poly2 = gdf2.union_all()

        # Calculate areas (convert to metric CRS for accurate measurement)
        gdf1_metric = gdf1.to_crs(epsg=32636)  # UTM zone 36N for Egypt
        gdf2_metric = gdf2.to_crs(epsg=32636)

        area1 = gdf1_metric.union_all().area
        area2 = gdf2_metric.union_all().area

        # Calculate changes
        area_change = area2 - area1
        area_change_km2 = area_change / 1e6

        results.append(
            {
                "period": f"{year1}-{year2}",
                "start_year": year1,
                "end_year": year2,
                "area_change_m2": area_change,
                "area_change_km2": area_change_km2,
                "interpretation": "accretion" if area_change > 0 else "erosion",
            }
        )

    return pd.DataFrame(results)


def calculate_shoreline_displacement(
    shoreline1: gpd.GeoDataFrame,
    shoreline2: gpd.GeoDataFrame,
    sample_distance: float = 500,
) -> gpd.GeoDataFrame:
    """
    Calculate displacement distances between two shorelines.

    Uses transect-based analysis to measure perpendicular distances.

    Args:
        shoreline1: Earlier shoreline GeoDataFrame.
        shoreline2: Later shoreline GeoDataFrame.
        sample_distance: Distance between sample points (meters).

    Returns:
        GeoDataFrame with displacement measurements.
    """
    # Convert to metric CRS for distance calculations
    crs_metric = "EPSG:32636"  # UTM zone 36N
    s1 = shoreline1.to_crs(crs_metric)
    s2 = shoreline2.to_crs(crs_metric)

    # Get combined shoreline geometry
    line1 = s1.union_all()
    line2 = s2.union_all()

    # Generate sample points along first shoreline
    if isinstance(line1, (LineString, MultiLineString)):
        points = []
        length = line1.length
        num_points = int(length / sample_distance)

        for i in range(num_points):
            point = line1.interpolate(i * sample_distance)
            points.append(point)
    else:
        # Handle polygon boundaries
        boundary = line1.boundary
        points = []
        length = boundary.length
        num_points = int(length / sample_distance)

        for i in range(num_points):
            point = boundary.interpolate(i * sample_distance)
            points.append(point)

    # Calculate distances to second shoreline
    displacements = []
    for point in points:
        if isinstance(line2, (LineString, MultiLineString)):
            nearest = nearest_points(point, line2)[1]
        else:
            nearest = nearest_points(point, line2.boundary)[1]

        distance = point.distance(nearest)
        displacements.append(
            {
                "geometry": point,
                "displacement_m": distance,
            }
        )

    return gpd.GeoDataFrame(displacements, crs=crs_metric)


def generate_summary_report(
    shorelines: dict[int, gpd.GeoDataFrame],
    output_path: str | None = None,
) -> pd.DataFrame:
    """
    Generate comprehensive summary report of shoreline changes.

    Args:
        shorelines: Dictionary mapping year to shoreline GeoDataFrame.
        output_path: Optional path to save CSV report.

    Returns:
        DataFrame with summary statistics.
    """
    area_changes = calculate_area_change(shorelines)

    # Add cumulative changes
    area_changes["cumulative_change_km2"] = area_changes["area_change_km2"].cumsum()

    # Calculate annual rates
    area_changes["years"] = area_changes["end_year"] - area_changes["start_year"]
    area_changes["annual_rate_km2"] = (
        area_changes["area_change_km2"] / area_changes["years"]
    )

    if output_path:
        area_changes.to_csv(output_path, index=False)
        print(f"Report saved: {output_path}")

    return area_changes
