"""Configuration for Shoreline Change Detection."""

import ee

# Area of Interest - Nile Delta coastal region
AOI_COORDINATES = [
    [31.23329969802593, 31.73487798289153],
    [31.16901585075926, 31.35694823889927],
    [32.57440047248624, 31.07184299687893],
    [32.71324438469522, 31.42652799895258],
    [31.23329969802593, 31.73487798289153],
]


def get_aoi() -> ee.Geometry:
    """Get Area of Interest as an Earth Engine Geometry."""
    return ee.Geometry.Polygon([AOI_COORDINATES])


# Epochs for shoreline analysis
EPOCHS = [1990, 1995, 2000, 2005, 2010, 2015, 2020, 2025]

# NDWI threshold for water classification
# Water > threshold, Land <= threshold
NDWI_THRESHOLD = 0.0

# Cloud cover percentage filter
MAX_CLOUD_COVER = 20

# Landsat collection IDs (Collection 2, Level 2 Surface Reflectance)
LANDSAT_COLLECTIONS = {
    "L5": "LANDSAT/LT05/C02/T1_L2",  # 1984-2012
    "L7": "LANDSAT/LE07/C02/T1_L2",  # 1999-2022
    "L8": "LANDSAT/LC08/C02/T1_L2",  # 2013-present
    "L9": "LANDSAT/LC09/C02/T1_L2",  # 2022-present
}

# Band names for each Landsat sensor
BAND_NAMES = {
    "L5": {"green": "SR_B2", "nir": "SR_B4", "qa": "QA_PIXEL"},
    "L7": {"green": "SR_B2", "nir": "SR_B4", "qa": "QA_PIXEL"},
    "L8": {"green": "SR_B3", "nir": "SR_B5", "qa": "QA_PIXEL"},
    "L9": {"green": "SR_B3", "nir": "SR_B5", "qa": "QA_PIXEL"},
}

# Sensor availability by year
SENSOR_BY_YEAR = {
    1990: "L5",
    1995: "L5",
    2000: "L7",
    2005: "L5",
    2010: "L5",
    2015: "L8",
    2020: "L8",
    2025: "L9",
}

# Output directory for shapefiles
OUTPUT_DIR = "outputs"

# Simplification tolerance for shoreline vectors (in meters)
SIMPLIFY_TOLERANCE = 30

# Scale for Earth Engine computations (in meters)
SCALE = 30
