"""Shoreline extraction from water masks."""

import ee

from . import config


def extract_shoreline(water_mask: ee.Image, aoi: ee.Geometry) -> ee.FeatureCollection:
    """
    Extract shoreline as vector from water mask.

    Uses edge detection and vectorization to extract the water-land boundary.

    Args:
        water_mask: Binary water mask (1=water, 0=land).
        aoi: Area of interest geometry.

    Returns:
        FeatureCollection containing shoreline vectors.
    """
    # Detect edges using Canny edge detector
    edges = ee.Algorithms.CannyEdgeDetector(
        image=water_mask, threshold=0.5, sigma=1
    )

    # Convert edges to vectors
    vectors = edges.reduceToVectors(
        geometry=aoi,
        geometryType="polygon",
        scale=config.SCALE,
        maxPixels=1e10,
        eightConnected=True,
    )

    # Simplify geometries to reduce complexity
    def simplify_feature(feature: ee.Feature) -> ee.Feature:
        simplified = feature.geometry().simplify(config.SIMPLIFY_TOLERANCE)
        return feature.setGeometry(simplified)

    return vectors.map(simplify_feature)


def extract_shoreline_contour(
    water_mask: ee.Image, aoi: ee.Geometry
) -> ee.FeatureCollection:
    """
    Extract shoreline as contour line at the water-land boundary.

    Alternative method using contour extraction at threshold 0.5.

    Args:
        water_mask: Binary water mask (1=water, 0=land).
        aoi: Area of interest geometry.

    Returns:
        FeatureCollection containing shoreline as line vectors.
    """
    # Create smooth gradient for better contour extraction
    smoothed = water_mask.focal_mean(radius=1, kernelType="circle")

    # Extract contour at 0.5 (boundary between water and land)
    contours = smoothed.reduceToVectors(
        geometry=aoi,
        geometryType="line",
        scale=config.SCALE,
        maxPixels=1e10,
        eightConnected=True,
        reducer=ee.Reducer.countEvery(),
    )

    # Simplify geometries
    def simplify_feature(feature: ee.Feature) -> ee.Feature:
        simplified = feature.geometry().simplify(config.SIMPLIFY_TOLERANCE)
        return feature.setGeometry(simplified)

    return contours.map(simplify_feature)


def extract_water_polygons(
    water_mask: ee.Image, aoi: ee.Geometry
) -> ee.FeatureCollection:
    """
    Extract water bodies as polygons.

    Args:
        water_mask: Binary water mask (1=water, 0=land).
        aoi: Area of interest geometry.

    Returns:
        FeatureCollection containing water body polygons.
    """
    vectors = water_mask.selfMask().reduceToVectors(
        geometry=aoi,
        geometryType="polygon",
        scale=config.SCALE,
        maxPixels=1e10,
        eightConnected=True,
        reducer=ee.Reducer.countEvery(),
    )

    # Filter small polygons and simplify
    def process_feature(feature: ee.Feature) -> ee.Feature:
        simplified = feature.geometry().simplify(config.SIMPLIFY_TOLERANCE)
        return feature.setGeometry(simplified)

    return vectors.map(process_feature)
