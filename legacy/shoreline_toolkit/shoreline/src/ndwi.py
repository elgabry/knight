"""NDWI calculation and water classification."""

import ee

from . import config


def calculate_ndwi(image: ee.Image) -> ee.Image:
    """
    Calculate Normalized Difference Water Index (McFeeters).

    NDWI = (Green - NIR) / (Green + NIR)

    Args:
        image: Image with 'green' and 'nir' bands.

    Returns:
        Image with NDWI band added.
    """
    ndwi = image.normalizedDifference(["green", "nir"]).rename("ndwi")
    return image.addBands(ndwi)


def classify_water(image: ee.Image, threshold: float | None = None) -> ee.Image:
    """
    Classify water vs land using NDWI threshold.

    Args:
        image: Image with 'ndwi' band.
        threshold: NDWI threshold value. Defaults to config.NDWI_THRESHOLD.

    Returns:
        Image with 'water' band (1=water, 0=land).
    """
    if threshold is None:
        threshold = config.NDWI_THRESHOLD

    water = image.select("ndwi").gt(threshold).rename("water")
    return image.addBands(water)


def get_water_mask(image: ee.Image, threshold: float | None = None) -> ee.Image:
    """
    Get water mask from an image with green and nir bands.

    Convenience function that calculates NDWI and classifies water.

    Args:
        image: Image with 'green' and 'nir' bands.
        threshold: NDWI threshold value.

    Returns:
        Binary water mask image.
    """
    with_ndwi = calculate_ndwi(image)
    with_water = classify_water(with_ndwi, threshold)
    return with_water.select("water")
