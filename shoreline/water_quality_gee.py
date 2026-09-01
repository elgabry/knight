"""
Raster-Based Water Quality Processing Module
=============================================

A comprehensive GEE-based module for multi-sensor, multi-temporal water quality
analysis using a raster-first approach. Supports Sentinel-2 and Landsat (5/7/8/9)
for long-term environmental monitoring.

Key Features:
- Multi-sensor harmonization (1984-present)
- Raster-based water quality indices (NDWI, NDTI, Chlorophyll, CDOM, etc.)
- Time-series compositing and trend analysis
- GeoTIFF export with proper metadata
- Publication-quality visualizations

Author: Multi-Hazard Coastal Assessment Project
Date: 2025
"""

import os
import warnings
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

import ee
import numpy as np
import pandas as pd

# Optional imports for local processing
try:
    import geemap
    HAS_GEEMAP = True
except ImportError:
    HAS_GEEMAP = False

try:
    import matplotlib.pyplot as plt
    import matplotlib.colors as mcolors
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False

try:
    import rasterio
    from rasterio.transform import from_bounds
    HAS_RASTERIO = True
except ImportError:
    HAS_RASTERIO = False

try:
    import geopandas as gpd
    HAS_GEOPANDAS = True
except ImportError:
    HAS_GEOPANDAS = False

warnings.filterwarnings('ignore')


# =============================================================================
# CONFIGURATION
# =============================================================================

@dataclass
class SensorConfig:
    """Configuration for a satellite sensor."""
    collection_id: str
    blue: str
    green: str
    red: str
    nir: str
    swir: Optional[str] = None
    red_edge: Optional[str] = None
    thermal: Optional[str] = None
    qa_band: str = 'QA_PIXEL'
    cloud_bit: int = 3
    scale: int = 30
    start_year: int = 1984
    end_year: int = 2025


# Sensor configurations for Surface Reflectance products
SENSOR_CONFIGS = {
    'SENTINEL2': SensorConfig(
        collection_id='COPERNICUS/S2_SR_HARMONIZED',
        blue='B2',
        green='B3',
        red='B4',
        red_edge='B5',
        nir='B8',
        swir='B11',
        qa_band='SCL',
        cloud_bit=None,  # Uses SCL band
        scale=10,
        start_year=2015,
        end_year=2025,
    ),
    'LANDSAT9': SensorConfig(
        collection_id='LANDSAT/LC09/C02/T1_L2',
        blue='SR_B2',
        green='SR_B3',
        red='SR_B4',
        nir='SR_B5',
        swir='SR_B6',
        thermal='ST_B10',
        scale=30,
        start_year=2022,
        end_year=2025,
    ),
    'LANDSAT8': SensorConfig(
        collection_id='LANDSAT/LC08/C02/T1_L2',
        blue='SR_B2',
        green='SR_B3',
        red='SR_B4',
        nir='SR_B5',
        swir='SR_B6',
        thermal='ST_B10',
        scale=30,
        start_year=2013,
        end_year=2025,
    ),
    'LANDSAT7': SensorConfig(
        collection_id='LANDSAT/LE07/C02/T1_L2',
        blue='SR_B1',
        green='SR_B2',
        red='SR_B3',
        nir='SR_B4',
        swir='SR_B5',
        thermal='ST_B6',
        scale=30,
        start_year=1999,
        end_year=2022,
    ),
    'LANDSAT5': SensorConfig(
        collection_id='LANDSAT/LT05/C02/T1_L2',
        blue='SR_B1',
        green='SR_B2',
        red='SR_B3',
        nir='SR_B4',
        swir='SR_B5',
        thermal='ST_B6',
        scale=30,
        start_year=1984,
        end_year=2012,
    ),
}

# Water quality parameter definitions
WATER_QUALITY_PARAMS = {
    # Common parameters (all sensors)
    'ndwi': {
        'name': 'Normalized Difference Water Index',
        'formula': '(green - nir) / (green + nir)',
        'bands': ['green', 'nir'],
        'range': (-1, 1),
        'cmap': 'RdYlBu',
        'unit': 'Index',
    },
    'ndti': {
        'name': 'Normalized Difference Turbidity Index',
        'formula': '(red - green) / (red + green)',
        'bands': ['red', 'green'],
        'range': (-0.5, 0.5),
        'cmap': 'YlOrBr',
        'unit': 'Index',
    },
    'suspended_matter': {
        'name': 'Suspended Matter Proxy',
        'formula': 'red reflectance',
        'bands': ['red'],
        'range': (0, 0.3),
        'cmap': 'Oranges',
        'unit': 'Reflectance',
    },
    'tsm_proxy': {
        'name': 'Total Suspended Matter Proxy',
        'formula': 'red / blue',
        'bands': ['red', 'blue'],
        'range': (0, 3),
        'cmap': 'YlOrBr',
        'unit': 'Ratio',
    },
    'chlorophyll_basic': {
        'name': 'Chlorophyll-a Proxy (Basic)',
        'formula': 'green / blue',
        'bands': ['green', 'blue'],
        'range': (0.5, 3),
        'cmap': 'YlGn',
        'unit': 'Ratio',
    },
    'cdom_proxy': {
        'name': 'CDOM Proxy',
        'formula': 'blue / green',
        'bands': ['blue', 'green'],
        'range': (0.3, 1.5),
        'cmap': 'BuPu',
        'unit': 'Ratio',
    },
    'water_clarity': {
        'name': 'Water Clarity Index',
        'formula': 'green / red',
        'bands': ['green', 'red'],
        'range': (0.5, 3),
        'cmap': 'Blues',
        'unit': 'Ratio',
    },
    'floating_biomass': {
        'name': 'Floating Biomass Index',
        'formula': 'nir / red',
        'bands': ['nir', 'red'],
        'range': (0, 2),
        'cmap': 'Greens',
        'unit': 'Ratio',
    },
    # Sentinel-2 specific
    'chlorophyll_enhanced': {
        'name': 'Enhanced Chlorophyll-a (Red-Edge)',
        'formula': 'red_edge / red',
        'bands': ['red_edge', 'red'],
        'range': (0.8, 2.5),
        'cmap': 'YlGn',
        'unit': 'Ratio',
        'sensors': ['SENTINEL2'],
    },
    'chlorophyll_gradient': {
        'name': 'Chlorophyll Gradient',
        'formula': 'red_edge / green',
        'bands': ['red_edge', 'green'],
        'range': (0.3, 1.5),
        'cmap': 'YlGn',
        'unit': 'Ratio',
        'sensors': ['SENTINEL2'],
    },
    'fai': {
        'name': 'Floating Algae Index',
        'formula': 'nir - (red + (swir - red) * (833 - 665) / (1614 - 665))',
        'bands': ['nir', 'red', 'swir'],
        'range': (-0.1, 0.1),
        'cmap': 'RdYlGn',
        'unit': 'Index',
        'sensors': ['SENTINEL2'],
    },
    'phytoplankton_proxy': {
        'name': 'Phytoplankton Proxy',
        'formula': 'red_edge / blue',
        'bands': ['red_edge', 'blue'],
        'range': (0.2, 1.5),
        'cmap': 'Greens',
        'unit': 'Ratio',
        'sensors': ['SENTINEL2'],
    },
    # Landsat specific (thermal)
    'water_surface_temp': {
        'name': 'Water Surface Temperature',
        'formula': 'thermal band calibration',
        'bands': ['thermal'],
        'range': (280, 320),
        'cmap': 'coolwarm',
        'unit': 'Kelvin',
        'sensors': ['LANDSAT5', 'LANDSAT7', 'LANDSAT8', 'LANDSAT9'],
    },
}

# Default AOI - Nile Delta / Lake Manzala region
DEFAULT_AOI = [
    [31.23329969802593, 31.73487798289153],
    [31.16901585075926, 31.35694823889927],
    [32.57440047248624, 31.07184299687893],
    [32.71324438469522, 31.42652799895258],
    [31.23329969802593, 31.73487798289153],
]

# Processing defaults
DEFAULT_CONFIG = {
    'ndwi_threshold': 0.0,          # Water mask threshold
    'cloud_cover_max': 20,          # Maximum cloud cover %
    'outlier_percentile_low': 2,    # Lower percentile for clipping
    'outlier_percentile_high': 98,  # Upper percentile for clipping
    'scale': 30,                    # Export scale in meters
    'crs': 'EPSG:4326',             # Coordinate reference system
}


# =============================================================================
# GEE INITIALIZATION
# =============================================================================

def initialize_gee(project: Optional[str] = None) -> None:
    """
    Initialize Google Earth Engine.

    Parameters
    ----------
    project : str, optional
        GEE project ID. If None, uses default credentials.
    """
    try:
        if project:
            ee.Initialize(project=project)
        else:
            ee.Initialize()
        print(f"GEE initialized successfully{f' (project: {project})' if project else ''}")
    except ee.EEException:
        print("Authenticating with Google Earth Engine...")
        ee.Authenticate()
        if project:
            ee.Initialize(project=project)
        else:
            ee.Initialize()
        print("GEE initialized after authentication")


# =============================================================================
# DATA LOADING
# =============================================================================

def load_gee_collection(
    sensor: str,
    aoi: Union[ee.Geometry, List[List[float]]],
    start_date: str,
    end_date: str,
    cloud_cover_max: int = 20,
) -> ee.ImageCollection:
    """
    Load and filter a GEE image collection for a specific sensor.

    Parameters
    ----------
    sensor : str
        Sensor name: 'SENTINEL2', 'LANDSAT9', 'LANDSAT8', 'LANDSAT7', 'LANDSAT5'
    aoi : ee.Geometry or list
        Area of interest as GEE Geometry or coordinate list.
    start_date : str
        Start date in 'YYYY-MM-DD' format.
    end_date : str
        End date in 'YYYY-MM-DD' format.
    cloud_cover_max : int
        Maximum cloud cover percentage.

    Returns
    -------
    ee.ImageCollection
        Filtered image collection.
    """
    if sensor not in SENSOR_CONFIGS:
        raise ValueError(f"Unknown sensor: {sensor}. Available: {list(SENSOR_CONFIGS.keys())}")

    config = SENSOR_CONFIGS[sensor]

    # Convert AOI to ee.Geometry if needed
    if isinstance(aoi, list):
        aoi = ee.Geometry.Polygon([aoi])

    # Load collection
    collection = ee.ImageCollection(config.collection_id)

    # Apply filters
    collection = collection.filterBounds(aoi) \
                          .filterDate(start_date, end_date)

    # Cloud cover filter (different property names for different sensors)
    if sensor == 'SENTINEL2':
        collection = collection.filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', cloud_cover_max))
    else:
        collection = collection.filter(ee.Filter.lt('CLOUD_COVER', cloud_cover_max))

    print(f"Loaded {sensor} collection: {start_date} to {end_date}")

    return collection


def get_sensor_for_year(year: int) -> str:
    """
    Determine the best available sensor for a given year.

    Parameters
    ----------
    year : int
        Target year.

    Returns
    -------
    str
        Sensor name.
    """
    if year >= 2022:
        return 'LANDSAT9'
    elif year >= 2015:
        return 'SENTINEL2'  # Or LANDSAT8
    elif year >= 2013:
        return 'LANDSAT8'
    elif year >= 1999:
        return 'LANDSAT7'
    elif year >= 1984:
        return 'LANDSAT5'
    else:
        raise ValueError(f"No satellite data available for year {year}")


def load_multi_sensor_collection(
    aoi: Union[ee.Geometry, List[List[float]]],
    start_date: str,
    end_date: str,
    sensors: Optional[List[str]] = None,
    cloud_cover_max: int = 20,
) -> Dict[str, ee.ImageCollection]:
    """
    Load collections from multiple sensors for a time period.

    Parameters
    ----------
    aoi : ee.Geometry or list
        Area of interest.
    start_date : str
        Start date.
    end_date : str
        End date.
    sensors : list, optional
        List of sensors to use. If None, auto-selects based on date range.
    cloud_cover_max : int
        Maximum cloud cover percentage.

    Returns
    -------
    dict
        Dictionary mapping sensor names to collections.
    """
    start_year = int(start_date[:4])
    end_year = int(end_date[:4])

    # Auto-select sensors if not specified
    if sensors is None:
        sensors = []
        for sensor, config in SENSOR_CONFIGS.items():
            if config.start_year <= end_year and config.end_year >= start_year:
                sensors.append(sensor)

    collections = {}
    for sensor in sensors:
        config = SENSOR_CONFIGS[sensor]

        # Adjust dates to sensor availability
        sensor_start = max(start_date, f"{config.start_year}-01-01")
        sensor_end = min(end_date, f"{config.end_year}-12-31")

        try:
            collection = load_gee_collection(
                sensor, aoi, sensor_start, sensor_end, cloud_cover_max
            )
            collections[sensor] = collection
        except Exception as e:
            print(f"Warning: Could not load {sensor}: {e}")

    return collections


# =============================================================================
# CLOUD MASKING
# =============================================================================

def mask_clouds_sentinel2(image: ee.Image) -> ee.Image:
    """
    Apply cloud mask to Sentinel-2 image using SCL band.

    Clear pixels: vegetation (4), bare soil (5), water (6), snow (11)

    Parameters
    ----------
    image : ee.Image
        Sentinel-2 image with SCL band.

    Returns
    -------
    ee.Image
        Cloud-masked image.
    """
    scl = image.select('SCL')

    # Keep clear pixels
    clear_mask = scl.eq(4).Or(scl.eq(5)).Or(scl.eq(6)).Or(scl.eq(11))

    return image.updateMask(clear_mask)


def mask_clouds_landsat(image: ee.Image) -> ee.Image:
    """
    Apply cloud mask to Landsat image using QA_PIXEL band.

    Uses bit flags to identify clear pixels.

    Parameters
    ----------
    image : ee.Image
        Landsat image with QA_PIXEL band.

    Returns
    -------
    ee.Image
        Cloud-masked image.
    """
    qa = image.select('QA_PIXEL')

    # Bit masks
    dilated_cloud_bit = 1 << 1
    cirrus_bit = 1 << 2
    cloud_bit = 1 << 3
    cloud_shadow_bit = 1 << 4

    # Create mask (0 = clear)
    mask = qa.bitwiseAnd(dilated_cloud_bit).eq(0) \
             .And(qa.bitwiseAnd(cirrus_bit).eq(0)) \
             .And(qa.bitwiseAnd(cloud_bit).eq(0)) \
             .And(qa.bitwiseAnd(cloud_shadow_bit).eq(0))

    return image.updateMask(mask)


def apply_cloud_mask(image: ee.Image, sensor: str) -> ee.Image:
    """
    Apply appropriate cloud mask based on sensor type.

    Parameters
    ----------
    image : ee.Image
        Input image.
    sensor : str
        Sensor name.

    Returns
    -------
    ee.Image
        Cloud-masked image.
    """
    if sensor == 'SENTINEL2':
        return mask_clouds_sentinel2(image)
    else:
        return mask_clouds_landsat(image)


# =============================================================================
# WATER MASK GENERATION
# =============================================================================

def compute_ndwi(image: ee.Image, sensor: str) -> ee.Image:
    """
    Compute Normalized Difference Water Index (NDWI).

    NDWI = (Green - NIR) / (Green + NIR)

    Parameters
    ----------
    image : ee.Image
        Input image.
    sensor : str
        Sensor name.

    Returns
    -------
    ee.Image
        NDWI band.
    """
    config = SENSOR_CONFIGS[sensor]

    green = image.select(config.green)
    nir = image.select(config.nir)

    # Safe division to handle zeros
    ndwi = green.subtract(nir).divide(green.add(nir).add(1e-10))

    return ndwi.rename('ndwi')


def generate_water_mask(
    image: ee.Image,
    sensor: str,
    threshold: float = 0.0,
) -> ee.Image:
    """
    Generate binary water mask from NDWI.

    Parameters
    ----------
    image : ee.Image
        Input image.
    sensor : str
        Sensor name.
    threshold : float
        NDWI threshold for water classification.

    Returns
    -------
    ee.Image
        Binary water mask (1 = water, 0 = non-water).
    """
    ndwi = compute_ndwi(image, sensor)
    water_mask = ndwi.gt(threshold).rename('water_mask')

    return water_mask


def apply_water_mask(image: ee.Image, water_mask: ee.Image) -> ee.Image:
    """
    Mask non-water pixels in an image.

    Parameters
    ----------
    image : ee.Image
        Input image.
    water_mask : ee.Image
        Binary water mask.

    Returns
    -------
    ee.Image
        Masked image with only water pixels.
    """
    return image.updateMask(water_mask)


# =============================================================================
# WATER QUALITY INDICES
# =============================================================================

def compute_single_index(
    image: ee.Image,
    sensor: str,
    param_name: str,
) -> ee.Image:
    """
    Compute a single water quality index.

    Parameters
    ----------
    image : ee.Image
        Input image.
    sensor : str
        Sensor name.
    param_name : str
        Parameter name from WATER_QUALITY_PARAMS.

    Returns
    -------
    ee.Image
        Single-band image with the computed index.
    """
    if param_name not in WATER_QUALITY_PARAMS:
        raise ValueError(f"Unknown parameter: {param_name}")

    param = WATER_QUALITY_PARAMS[param_name]
    config = SENSOR_CONFIGS[sensor]

    # Check sensor compatibility
    if 'sensors' in param and sensor not in param['sensors']:
        return None

    # Get required bands
    bands = param['bands']

    # Check band availability
    for band in bands:
        if getattr(config, band, None) is None:
            return None

    # Compute index based on formula type
    if param_name == 'ndwi':
        green = image.select(config.green)
        nir = image.select(config.nir)
        result = green.subtract(nir).divide(green.add(nir).add(1e-10))

    elif param_name == 'ndti':
        red = image.select(config.red)
        green = image.select(config.green)
        result = red.subtract(green).divide(red.add(green).add(1e-10))

    elif param_name == 'suspended_matter':
        result = image.select(config.red)

    elif param_name == 'tsm_proxy':
        red = image.select(config.red)
        blue = image.select(config.blue)
        result = red.divide(blue.add(1e-10))

    elif param_name == 'chlorophyll_basic':
        green = image.select(config.green)
        blue = image.select(config.blue)
        result = green.divide(blue.add(1e-10))

    elif param_name == 'cdom_proxy':
        blue = image.select(config.blue)
        green = image.select(config.green)
        result = blue.divide(green.add(1e-10))

    elif param_name == 'water_clarity':
        green = image.select(config.green)
        red = image.select(config.red)
        result = green.divide(red.add(1e-10))

    elif param_name == 'floating_biomass':
        nir = image.select(config.nir)
        red = image.select(config.red)
        result = nir.divide(red.add(1e-10))

    elif param_name == 'chlorophyll_enhanced':
        red_edge = image.select(config.red_edge)
        red = image.select(config.red)
        result = red_edge.divide(red.add(1e-10))

    elif param_name == 'chlorophyll_gradient':
        red_edge = image.select(config.red_edge)
        green = image.select(config.green)
        result = red_edge.divide(green.add(1e-10))

    elif param_name == 'fai':
        # Floating Algae Index: NIR - (Red + (SWIR - Red) * λ_factor)
        nir = image.select(config.nir)
        red = image.select(config.red)
        swir = image.select(config.swir)
        lambda_factor = (833 - 665) / (1614 - 665)
        baseline = red.add(swir.subtract(red).multiply(lambda_factor))
        result = nir.subtract(baseline)

    elif param_name == 'phytoplankton_proxy':
        red_edge = image.select(config.red_edge)
        blue = image.select(config.blue)
        result = red_edge.divide(blue.add(1e-10))

    elif param_name == 'water_surface_temp':
        # Landsat thermal band (already in Kelvin * 0.00341802 + 149.0)
        thermal = image.select(config.thermal)
        # Convert to Kelvin (Landsat Collection 2 scaling)
        result = thermal.multiply(0.00341802).add(149.0)

    else:
        raise ValueError(f"Formula not implemented for: {param_name}")

    return result.rename(param_name)


def compute_water_quality_indices(
    image: ee.Image,
    sensor: str,
    params: Optional[List[str]] = None,
    apply_mask: bool = True,
    ndwi_threshold: float = 0.0,
) -> ee.Image:
    """
    Compute multiple water quality indices for an image.

    Parameters
    ----------
    image : ee.Image
        Input image (cloud-masked).
    sensor : str
        Sensor name.
    params : list, optional
        List of parameter names to compute. If None, computes all available.
    apply_mask : bool
        Whether to apply water mask.
    ndwi_threshold : float
        NDWI threshold for water mask.

    Returns
    -------
    ee.Image
        Multi-band image with all computed indices.
    """
    config = SENSOR_CONFIGS[sensor]

    # Generate water mask
    if apply_mask:
        water_mask = generate_water_mask(image, sensor, ndwi_threshold)

    # Determine which parameters to compute
    if params is None:
        params = list(WATER_QUALITY_PARAMS.keys())

    # Compute each index
    bands = []
    for param_name in params:
        param_config = WATER_QUALITY_PARAMS[param_name]

        # Check sensor compatibility
        if 'sensors' in param_config and sensor not in param_config['sensors']:
            continue

        try:
            index = compute_single_index(image, sensor, param_name)
            if index is not None:
                bands.append(index)
        except Exception as e:
            print(f"Warning: Could not compute {param_name}: {e}")

    if not bands:
        raise ValueError("No indices could be computed for this sensor/image")

    # Combine all bands into a single image
    if len(bands) == 1:
        result = bands[0]
    else:
        result = bands[0]
        for band in bands[1:]:
            result = result.addBands(band)

    # Apply water mask
    if apply_mask:
        result = apply_water_mask(result, water_mask)

    # Copy image metadata - set properties individually to maintain ee.Image type
    time_start = image.get('system:time_start')
    index = image.get('system:index')
    result = result.set('system:time_start', time_start).set('system:index', index)

    return ee.Image(result)


# =============================================================================
# OUTLIER DETECTION AND CLIPPING
# =============================================================================

def clip_outliers(
    image: ee.Image,
    band_name: str,
    percentile_low: float = 2,
    percentile_high: float = 98,
    aoi: Optional[ee.Geometry] = None,
) -> ee.Image:
    """
    Clip outliers using percentile-based thresholds.

    This preserves spatial continuity while removing extreme values.

    Parameters
    ----------
    image : ee.Image
        Input image.
    band_name : str
        Band to clip.
    percentile_low : float
        Lower percentile (default: 2%).
    percentile_high : float
        Upper percentile (default: 98%).
    aoi : ee.Geometry, optional
        Area for computing percentiles.

    Returns
    -------
    ee.Image
        Image with outliers clipped.
    """
    band = image.select(band_name)

    # Compute percentiles
    if aoi is None:
        aoi = image.geometry()

    percentiles = band.reduceRegion(
        reducer=ee.Reducer.percentile([percentile_low, percentile_high]),
        geometry=aoi,
        scale=30,
        maxPixels=1e9,
    )

    p_low = ee.Number(percentiles.get(f'{band_name}_p{int(percentile_low)}'))
    p_high = ee.Number(percentiles.get(f'{band_name}_p{int(percentile_high)}'))

    # Clip values
    clipped = band.clamp(p_low, p_high)

    return image.addBands(clipped, overwrite=True)


def clip_all_bands(
    image: ee.Image,
    percentile_low: float = 2,
    percentile_high: float = 98,
    aoi: Optional[ee.Geometry] = None,
) -> ee.Image:
    """
    Clip outliers in all bands of an image.

    Parameters
    ----------
    image : ee.Image
        Input image.
    percentile_low : float
        Lower percentile.
    percentile_high : float
        Upper percentile.
    aoi : ee.Geometry, optional
        Area for computing percentiles.

    Returns
    -------
    ee.Image
        Image with all bands clipped.
    """
    band_names = image.bandNames().getInfo()

    result = image
    for band_name in band_names:
        result = clip_outliers(result, band_name, percentile_low, percentile_high, aoi)

    return result


# =============================================================================
# TIME-SERIES PROCESSING
# =============================================================================

def process_time_series(
    collection: ee.ImageCollection,
    sensor: str,
    params: Optional[List[str]] = None,
    apply_mask: bool = True,
    ndwi_threshold: float = 0.0,
) -> ee.ImageCollection:
    """
    Process a time series of images to compute water quality indices.

    Parameters
    ----------
    collection : ee.ImageCollection
        Input image collection.
    sensor : str
        Sensor name.
    params : list, optional
        Parameters to compute.
    apply_mask : bool
        Whether to apply water mask.
    ndwi_threshold : float
        NDWI threshold.

    Returns
    -------
    ee.ImageCollection
        Collection with water quality indices.
    """
    def process_image(image):
        # Apply cloud mask
        masked = apply_cloud_mask(image, sensor)

        # Compute indices
        indices = compute_water_quality_indices(
            masked, sensor, params, apply_mask, ndwi_threshold
        )

        return indices

    return collection.map(process_image)


def create_temporal_composite(
    collection: ee.ImageCollection,
    reducer: str = 'median',
) -> ee.Image:
    """
    Create a temporal composite from an image collection.

    Parameters
    ----------
    collection : ee.ImageCollection
        Input collection.
    reducer : str
        Reduction method: 'mean', 'median', 'max', 'min', 'stdDev'.

    Returns
    -------
    ee.Image
        Composite image.
    """
    reducers = {
        'mean': ee.Reducer.mean(),
        'median': ee.Reducer.median(),
        'max': ee.Reducer.max(),
        'min': ee.Reducer.min(),
        'stdDev': ee.Reducer.stdDev(),
    }

    if reducer not in reducers:
        raise ValueError(f"Unknown reducer: {reducer}. Available: {list(reducers.keys())}")

    return collection.reduce(reducers[reducer])


def create_seasonal_composites(
    collection: ee.ImageCollection,
    year: int,
    reducer: str = 'median',
) -> Dict[str, ee.Image]:
    """
    Create seasonal composites for a given year.

    Seasons:
    - Winter: Dec (prev year), Jan, Feb
    - Spring: Mar, Apr, May
    - Summer: Jun, Jul, Aug
    - Autumn: Sep, Oct, Nov

    Parameters
    ----------
    collection : ee.ImageCollection
        Input collection (should span the full year).
    year : int
        Target year.
    reducer : str
        Reduction method.

    Returns
    -------
    dict
        Dictionary of seasonal composites.
    """
    seasons = {
        'winter': [12, 1, 2],
        'spring': [3, 4, 5],
        'summer': [6, 7, 8],
        'autumn': [9, 10, 11],
    }

    composites = {}

    for season_name, months in seasons.items():
        # Filter by months
        season_filter = ee.Filter.calendarRange(months[0], months[-1], 'month')

        # Handle winter (Dec from previous year)
        if season_name == 'winter':
            dec_filter = ee.Filter.And(
                ee.Filter.calendarRange(year - 1, year - 1, 'year'),
                ee.Filter.calendarRange(12, 12, 'month')
            )
            jan_feb_filter = ee.Filter.And(
                ee.Filter.calendarRange(year, year, 'year'),
                ee.Filter.calendarRange(1, 2, 'month')
            )
            season_collection = collection.filter(ee.Filter.Or(dec_filter, jan_feb_filter))
        else:
            season_collection = collection.filter(
                ee.Filter.And(
                    ee.Filter.calendarRange(year, year, 'year'),
                    season_filter
                )
            )

        # Create composite
        composites[season_name] = create_temporal_composite(season_collection, reducer)

    return composites


def compute_temporal_statistics(
    collection: ee.ImageCollection,
) -> ee.Image:
    """
    Compute temporal statistics (mean, median, std) for a collection.

    Parameters
    ----------
    collection : ee.ImageCollection
        Input collection.

    Returns
    -------
    ee.Image
        Multi-band image with statistics for each original band.
    """
    mean = collection.reduce(ee.Reducer.mean())
    median = collection.reduce(ee.Reducer.median())
    std = collection.reduce(ee.Reducer.stdDev())

    return ee.Image.cat([mean, median, std])


# =============================================================================
# RASTER EXPORT
# =============================================================================

def export_raster(
    image: ee.Image,
    filename: str,
    aoi: ee.Geometry,
    output_dir: Union[str, Path] = 'outputs/rasters',
    scale: int = 30,
    crs: str = 'EPSG:4326',
    export_to: str = 'drive',
    folder: str = 'WaterQuality_GEE',
) -> Optional[ee.batch.Task]:
    """
    Export a raster image to GeoTIFF.

    Parameters
    ----------
    image : ee.Image
        Image to export.
    filename : str
        Output filename (without extension).
    aoi : ee.Geometry
        Area of interest for export bounds.
    output_dir : str or Path
        Local output directory (for local export).
    scale : int
        Export scale in meters.
    crs : str
        Coordinate reference system.
    export_to : str
        Export destination: 'drive', 'cloud', or 'local'.
    folder : str
        Google Drive folder name (for drive export).

    Returns
    -------
    ee.batch.Task or None
        Export task (for drive/cloud) or None (for local).
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    if export_to == 'local' and HAS_GEEMAP:
        # Local export using geemap
        output_path = output_dir / f"{filename}.tif"
        geemap.ee_export_image(
            image,
            filename=str(output_path),
            scale=scale,
            region=aoi,
            crs=crs,
            file_per_band=False,
        )
        print(f"Exported: {output_path}")
        return None

    elif export_to == 'drive':
        # Export to Google Drive
        task = ee.batch.Export.image.toDrive(
            image=image,
            description=filename,
            folder=folder,
            fileNamePrefix=filename,
            region=aoi,
            scale=scale,
            crs=crs,
            maxPixels=1e13,
            fileFormat='GeoTIFF',
        )
        task.start()
        print(f"Started export task: {filename} -> Google Drive/{folder}/")
        return task

    elif export_to == 'cloud':
        # Export to Cloud Storage (requires bucket setup)
        raise NotImplementedError("Cloud Storage export not yet implemented")

    else:
        raise ValueError(f"Unknown export destination: {export_to}")


def export_time_series(
    collection: ee.ImageCollection,
    sensor: str,
    param: str,
    aoi: ee.Geometry,
    output_dir: Union[str, Path] = 'outputs/rasters',
    scale: int = 30,
    export_to: str = 'drive',
) -> List:
    """
    Export a time series of rasters.

    Parameters
    ----------
    collection : ee.ImageCollection
        Collection to export.
    sensor : str
        Sensor name (for filename).
    param : str
        Parameter name (for filename).
    aoi : ee.Geometry
        Export bounds.
    output_dir : str or Path
        Output directory.
    scale : int
        Export scale.
    export_to : str
        Export destination.

    Returns
    -------
    list
        List of export tasks.
    """
    # Get image IDs and dates
    info = collection.getInfo()

    tasks = []
    for feature in info['features']:
        image_id = feature['id']
        date = feature['properties'].get('system:time_start', 'unknown')

        if isinstance(date, (int, float)):
            date = datetime.fromtimestamp(date / 1000).strftime('%Y%m%d')

        image = ee.Image(image_id).select(param)
        filename = f"{sensor}_{param}_{date}"

        task = export_raster(image, filename, aoi, output_dir, scale, export_to=export_to)
        if task:
            tasks.append(task)

    return tasks


# =============================================================================
# VISUALIZATION
# =============================================================================

def plot_raster(
    image: ee.Image,
    band_name: str,
    aoi: ee.Geometry,
    title: Optional[str] = None,
    cmap: str = 'viridis',
    vmin: Optional[float] = None,
    vmax: Optional[float] = None,
    output_path: Optional[Union[str, Path]] = None,
    figsize: Tuple[int, int] = (12, 10),
    scale: int = 100,
) -> Optional[plt.Figure]:
    """
    Create a publication-quality visualization of a raster.

    Parameters
    ----------
    image : ee.Image
        Image to visualize.
    band_name : str
        Band to display.
    aoi : ee.Geometry
        Display bounds.
    title : str, optional
        Plot title.
    cmap : str
        Colormap name.
    vmin, vmax : float, optional
        Value range for colormap.
    output_path : str or Path, optional
        Path to save figure.
    figsize : tuple
        Figure size.
    scale : int
        Sample scale for visualization.

    Returns
    -------
    plt.Figure or None
        Figure object if matplotlib is available.
    """
    if not HAS_MATPLOTLIB:
        print("matplotlib not available for visualization")
        return None

    # Sample the image to array
    band = image.select(band_name)

    # Get array data
    try:
        sample = band.sampleRectangle(region=aoi, defaultValue=np.nan)
        array = np.array(sample.get(band_name).getInfo())
    except Exception as e:
        print(f"Could not sample image: {e}")
        print("Using reduceRegion instead (lower resolution)")

        # Fallback: get bounds and sample at lower resolution
        bounds = aoi.bounds().getInfo()['coordinates'][0]
        lons = [c[0] for c in bounds]
        lats = [c[1] for c in bounds]

        # This is a simplified visualization
        stats = band.reduceRegion(
            reducer=ee.Reducer.mean(),
            geometry=aoi,
            scale=scale,
            maxPixels=1e9,
        ).getInfo()

        print(f"Mean value: {stats.get(band_name, 'N/A')}")
        return None

    # Get parameter config for labels
    param_config = WATER_QUALITY_PARAMS.get(band_name, {})

    # Create figure
    fig, ax = plt.subplots(figsize=figsize)

    # Handle NaN values with transparent masking
    masked_array = np.ma.masked_invalid(array)

    # Set value range
    if vmin is None:
        vmin = param_config.get('range', (None, None))[0]
    if vmax is None:
        vmax = param_config.get('range', (None, None))[1]

    # Use parameter-specific colormap if available
    if cmap == 'viridis' and 'cmap' in param_config:
        cmap = param_config['cmap']

    # Plot
    im = ax.imshow(
        masked_array,
        cmap=cmap,
        vmin=vmin,
        vmax=vmax,
        aspect='auto',
    )

    # Colorbar
    cbar = plt.colorbar(im, ax=ax, shrink=0.8)
    unit = param_config.get('unit', 'Value')
    cbar.set_label(f"{band_name.upper()} ({unit})", fontsize=11)

    # Title
    if title is None:
        title = param_config.get('name', band_name.upper())
    ax.set_title(title, fontsize=14, fontweight='bold')

    # Labels
    ax.set_xlabel('Column (pixels)')
    ax.set_ylabel('Row (pixels)')

    plt.tight_layout()

    # Save
    if output_path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output_path, dpi=300, bbox_inches='tight')
        fig.savefig(output_path.with_suffix('.pdf'), bbox_inches='tight')
        print(f"Saved: {output_path}")

    return fig


def create_visualization_map(
    image: ee.Image,
    band_name: str,
    aoi: ee.Geometry,
    output_path: Optional[Union[str, Path]] = None,
) -> Optional[object]:
    """
    Create an interactive map visualization using geemap.

    Parameters
    ----------
    image : ee.Image
        Image to visualize.
    band_name : str
        Band to display.
    aoi : ee.Geometry
        Map center/bounds.
    output_path : str or Path, optional
        Path to save HTML map.

    Returns
    -------
    geemap.Map or None
        Interactive map if geemap is available.
    """
    if not HAS_GEEMAP:
        print("geemap not available for interactive visualization")
        return None

    # Get parameter config
    param_config = WATER_QUALITY_PARAMS.get(band_name, {})
    value_range = param_config.get('range', (-1, 1))
    cmap = param_config.get('cmap', 'viridis')

    # Colormap to palette mapping
    PALETTES = {
        'RdYlBu': ['#d73027', '#fc8d59', '#fee090', '#e0f3f8', '#91bfdb', '#4575b4'],
        'RdYlBu_r': ['#4575b4', '#91bfdb', '#e0f3f8', '#fee090', '#fc8d59', '#d73027'],
        'YlOrBr': ['#ffffd4', '#fed98e', '#fe9929', '#d95f0e', '#993404'],
        'YlGn': ['#ffffcc', '#c2e699', '#78c679', '#31a354', '#006837'],
        'Blues': ['#f7fbff', '#c6dbef', '#6baed6', '#2171b5', '#084594'],
        'Greens': ['#f7fcf5', '#c7e9c0', '#74c476', '#238b45', '#00441b'],
        'Oranges': ['#fff5eb', '#fdd0a2', '#fd8d3c', '#d94801', '#7f2704'],
        'BuPu': ['#f7fcfd', '#bfd3e6', '#8c96c6', '#8856a7', '#810f7c'],
        'coolwarm': ['#3b4cc0', '#7092d1', '#aac7fd', '#f7f7f7', '#f7a789', '#d14f4f', '#b40426'],
        'RdYlGn': ['#d73027', '#fc8d59', '#fee08b', '#d9ef8b', '#91cf60', '#1a9850'],
        'viridis': ['#440154', '#414487', '#2a788e', '#22a884', '#7ad151', '#fde725'],
    }

    palette = PALETTES.get(cmap, PALETTES['viridis'])

    # Create map
    Map = geemap.Map()

    # Center on AOI
    Map.centerObject(aoi, zoom=10)

    # Add layer
    vis_params = {
        'bands': [band_name],
        'min': value_range[0],
        'max': value_range[1],
        'palette': palette,
    }

    Map.addLayer(image.select(band_name), vis_params, band_name.upper())
    Map.addLayer(aoi, {'color': 'red'}, 'AOI', False)

    # Save
    if output_path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        Map.to_html(str(output_path))
        print(f"Saved interactive map: {output_path}")

    return Map


# =============================================================================
# SPATIAL SAMPLING
# =============================================================================

def sample_points(
    image: ee.Image,
    points: Union[ee.FeatureCollection, gpd.GeoDataFrame, str],
    scale: int = 30,
) -> ee.FeatureCollection:
    """
    Sample raster values at point locations.

    Parameters
    ----------
    image : ee.Image
        Image to sample.
    points : ee.FeatureCollection, GeoDataFrame, or str
        Point locations (or path to file).
    scale : int
        Sampling scale.

    Returns
    -------
    ee.FeatureCollection
        Points with sampled values.
    """
    # Convert to FeatureCollection if needed
    if isinstance(points, str):
        if HAS_GEOPANDAS:
            gdf = gpd.read_file(points)
            points = geemap.gdf_to_ee(gdf)
        else:
            raise ValueError("geopandas required to read point files")
    elif HAS_GEOPANDAS and isinstance(points, gpd.GeoDataFrame):
        points = geemap.gdf_to_ee(points)

    # Sample
    sampled = image.sampleRegions(
        collection=points,
        scale=scale,
        geometries=True,
    )

    return sampled


def extract_time_series_at_points(
    collection: ee.ImageCollection,
    points: Union[ee.FeatureCollection, gpd.GeoDataFrame, str],
    scale: int = 30,
    output_path: Optional[Union[str, Path]] = None,
) -> pd.DataFrame:
    """
    Extract time series values at point locations.

    Parameters
    ----------
    collection : ee.ImageCollection
        Image collection to sample.
    points : various
        Point locations.
    scale : int
        Sampling scale.
    output_path : str or Path, optional
        Path to save CSV output.

    Returns
    -------
    pd.DataFrame
        Time series data for all points.
    """
    # Convert points if needed
    if isinstance(points, str):
        if HAS_GEOPANDAS:
            gdf = gpd.read_file(points)
            points = geemap.gdf_to_ee(gdf)
        else:
            raise ValueError("geopandas required")
    elif HAS_GEOPANDAS and isinstance(points, gpd.GeoDataFrame):
        points = geemap.gdf_to_ee(points)

    # Sample all images
    def sample_image(image):
        return image.sampleRegions(
            collection=points,
            scale=scale,
            geometries=True,
        )

    sampled = collection.map(sample_image).flatten()

    # Convert to DataFrame
    data = sampled.getInfo()

    records = []
    for feature in data['features']:
        props = feature['properties']
        records.append(props)

    df = pd.DataFrame(records)

    # Save
    if output_path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(output_path, index=False)
        print(f"Saved time series: {output_path}")

    return df


# =============================================================================
# MAIN PROCESSING PIPELINE
# =============================================================================

def export_individual_images(
    collection: ee.ImageCollection,
    sensor: str,
    aoi: ee.Geometry,
    output_dir: Union[str, Path] = 'outputs/water_quality_rasters',
    export_to: str = 'drive',
    max_images: Optional[int] = None,
) -> List:
    """
    Export each image in a collection as a separate GeoTIFF.

    Parameters
    ----------
    collection : ee.ImageCollection
        Water quality collection to export.
    sensor : str
        Sensor name for filenames.
    aoi : ee.Geometry
        Export bounds.
    output_dir : str or Path
        Output directory.
    export_to : str
        Export destination: 'drive' or 'local'.
    max_images : int, optional
        Maximum number of images to export (None = all).

    Returns
    -------
    list
        List of export tasks.
    """
    output_dir = Path(output_dir)

    # Get list of images with dates
    image_list = collection.toList(collection.size())
    count = collection.size().getInfo()

    if max_images:
        count = min(count, max_images)

    print(f"  Exporting {count} individual images...")

    tasks = []
    for i in range(count):
        image = ee.Image(image_list.get(i))

        # Get date from image
        date = ee.Date(image.get('system:time_start'))
        date_str = date.format('YYYY-MM-dd').getInfo()

        # Create filename
        filename = f"{sensor}_WQ_{date_str.replace('-', '')}"

        # Export
        task = export_raster(
            image, filename, aoi,
            output_dir=output_dir / 'individual',
            scale=SENSOR_CONFIGS[sensor].scale,
            export_to=export_to,
        )

        if task:
            tasks.append(task)

        # Progress indicator
        if (i + 1) % 10 == 0:
            print(f"    Started {i + 1}/{count} exports...")

    return tasks


def run_water_quality_pipeline(
    aoi: Union[ee.Geometry, List[List[float]]],
    start_date: str,
    end_date: str,
    sensors: Optional[List[str]] = None,
    params: Optional[List[str]] = None,
    output_dir: Union[str, Path] = 'outputs/water_quality_rasters',
    export_composites: bool = False,
    export_individual: bool = True,
    max_images: Optional[int] = None,
    export_to: str = 'drive',
    create_maps: bool = True,
    config: Optional[Dict] = None,
) -> Dict:
    """
    Run the complete water quality processing pipeline.

    Parameters
    ----------
    aoi : ee.Geometry or list
        Area of interest.
    start_date : str
        Start date (YYYY-MM-DD).
    end_date : str
        End date (YYYY-MM-DD).
    sensors : list, optional
        Sensors to process. If None, auto-selects.
    params : list, optional
        Parameters to compute. If None, computes all available.
    output_dir : str or Path
        Output directory.
    export_composites : bool
        Whether to export temporal composite rasters (median/mean/std).
    export_individual : bool
        Whether to export individual date rasters.
    max_images : int, optional
        Maximum number of individual images to export per sensor.
    export_to : str
        Export destination: 'drive', 'local'.
    create_maps : bool
        Whether to create visualization maps.
    config : dict, optional
        Processing configuration.

    Returns
    -------
    dict
        Results including collections, composites, and export tasks.
    """
    if config is None:
        config = DEFAULT_CONFIG.copy()

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Convert AOI
    if isinstance(aoi, list):
        aoi_geom = ee.Geometry.Polygon([aoi])
    else:
        aoi_geom = aoi

    print("=" * 60)
    print("WATER QUALITY RASTER PROCESSING PIPELINE")
    print("=" * 60)
    print(f"Period: {start_date} to {end_date}")
    print(f"Output: {output_dir}")
    print()

    results = {
        'collections': {},
        'composites': {},
        'tasks': [],
    }

    # Load collections for each sensor
    print("[1/4] Loading satellite collections...")
    collections = load_multi_sensor_collection(
        aoi_geom, start_date, end_date, sensors, config['cloud_cover_max']
    )

    # Process each sensor
    print("\n[2/4] Computing water quality indices...")
    for sensor, collection in collections.items():
        print(f"\nProcessing {sensor}...")

        # Get image count
        count = collection.size().getInfo()
        print(f"  Images available: {count}")

        if count == 0:
            continue

        # Process time series
        wq_collection = process_time_series(
            collection, sensor, params,
            apply_mask=True,
            ndwi_threshold=config['ndwi_threshold']
        )

        results['collections'][sensor] = wq_collection

        # Create composites
        print(f"  Creating composites...")
        median_composite = create_temporal_composite(wq_collection, 'median')
        mean_composite = create_temporal_composite(wq_collection, 'mean')
        std_composite = create_temporal_composite(wq_collection, 'stdDev')

        results['composites'][sensor] = {
            'median': median_composite,
            'mean': mean_composite,
            'std': std_composite,
        }

        # Export composites
        if export_composites:
            print(f"  Exporting composites...")

            date_range = f"{start_date.replace('-', '')}_{end_date.replace('-', '')}"

            for stat_name, composite in results['composites'][sensor].items():
                filename = f"{sensor}_WQ_{stat_name}_{date_range}"
                task = export_raster(
                    composite, filename, aoi_geom,
                    output_dir=output_dir / 'composites',
                    scale=SENSOR_CONFIGS[sensor].scale,
                    export_to=export_to,
                )
                if task:
                    results['tasks'].append(task)

        # Export individual date rasters
        if export_individual:
            individual_tasks = export_individual_images(
                wq_collection, sensor, aoi_geom,
                output_dir=output_dir,
                export_to=export_to,
                max_images=max_images,
            )
            results['tasks'].extend(individual_tasks)

    # Create visualizations
    if create_maps and HAS_GEEMAP:
        print("\n[3/4] Creating visualizations...")

        for sensor, composites in results['composites'].items():
            median = composites['median']
            band_names = median.bandNames().getInfo()

            for band_name in band_names[:3]:  # Limit to first 3 bands
                if band_name.endswith('_median'):
                    clean_name = band_name.replace('_median', '')
                else:
                    clean_name = band_name

                map_path = output_dir / 'maps' / f"{sensor}_{clean_name}_map.html"
                create_visualization_map(median, band_name, aoi_geom, map_path)

    print("\n[4/4] Pipeline complete!")
    print(f"  Sensors processed: {list(results['collections'].keys())}")
    print(f"  Export tasks started: {len(results['tasks'])}")

    return results


# =============================================================================
# COMMAND LINE INTERFACE
# =============================================================================

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="GEE-based Water Quality Raster Processing"
    )
    parser.add_argument(
        "--project",
        type=str,
        default="knight-484710",
        help="GEE project ID",
    )
    parser.add_argument(
        "--start-date",
        type=str,
        default="2020-01-01",
        help="Start date (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--end-date",
        type=str,
        default="2024-12-31",
        help="End date (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--sensors",
        type=str,
        nargs="+",
        default=None,
        help="Sensors to use (e.g., SENTINEL2 LANDSAT8)",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="outputs/water_quality_rasters",
        help="Output directory",
    )
    parser.add_argument(
        "--export-to",
        type=str,
        choices=["drive", "local"],
        default="drive",
        help="Export destination",
    )
    parser.add_argument(
        "--no-export",
        action="store_true",
        help="Skip all raster exports",
    )
    parser.add_argument(
        "--composites-only",
        action="store_true",
        help="Export only composites (not individual dates)",
    )
    parser.add_argument(
        "--max-images",
        type=int,
        default=None,
        help="Maximum number of individual images to export per sensor",
    )

    args = parser.parse_args()

    # Initialize GEE
    initialize_gee(args.project)

    # Determine export mode
    if args.no_export:
        export_individual = False
        export_composites = False
    elif args.composites_only:
        export_individual = False
        export_composites = True
    else:
        export_individual = True
        export_composites = False

    # Run pipeline
    results = run_water_quality_pipeline(
        aoi=DEFAULT_AOI,
        start_date=args.start_date,
        end_date=args.end_date,
        sensors=args.sensors,
        output_dir=args.output_dir,
        export_composites=export_composites,
        export_individual=export_individual,
        max_images=args.max_images,
        export_to=args.export_to,
    )

    print("\nDone!")
