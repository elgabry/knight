"""Image collection handling for Landsat data."""

import ee

from . import config
from .cloud_mask import apply_scale_factors, mask_landsat_clouds


def get_landsat_collection(year: int, aoi: ee.Geometry) -> ee.ImageCollection:
    """
    Get filtered Landsat collection for a given year.

    Automatically selects appropriate Landsat sensor based on year.

    Args:
        year: Target year for imagery.
        aoi: Area of interest geometry.

    Returns:
        Filtered and preprocessed ImageCollection.
    """
    sensor = config.SENSOR_BY_YEAR.get(year)
    if sensor is None:
        raise ValueError(f"No sensor configured for year {year}")

    collection_id = config.LANDSAT_COLLECTIONS[sensor]
    bands = config.BAND_NAMES[sensor]

    start_date = f"{year}-01-01"
    end_date = f"{year}-12-31"

    collection = (
        ee.ImageCollection(collection_id)
        .filterBounds(aoi)
        .filterDate(start_date, end_date)
        .filter(ee.Filter.lt("CLOUD_COVER", config.MAX_CLOUD_COVER))
        .map(mask_landsat_clouds)
        .map(apply_scale_factors)
    )

    # Rename bands to common names for consistency
    def rename_bands(image: ee.Image) -> ee.Image:
        return image.select(
            [bands["green"], bands["nir"]], ["green", "nir"]
        ).copyProperties(image, image.propertyNames())

    return collection.map(rename_bands)


def create_yearly_composite(year: int, aoi: ee.Geometry) -> ee.Image:
    """
    Create a median composite for a given year.

    Args:
        year: Target year.
        aoi: Area of interest geometry.

    Returns:
        Median composite image with 'green' and 'nir' bands.
    """
    collection = get_landsat_collection(year, aoi)
    composite = collection.median().clip(aoi)
    return composite.set("year", year)
