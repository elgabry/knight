"""
Water Quality and Extent Dynamics Analysis for Damietta, Egypt (Near Lake Manzala)
==================================================================================

This script analyzes water quality parameters and extent dynamics using
Google Earth Engine with Landsat (1990-2015) and Sentinel-2 (2015-present).

Key Indicators:
- Turbidity proxy (NDTI): (Red - Green) / (Red + Green)
- Chlorophyll-a proxy: B5/B4 (Red Edge/Red) or B3/B2 (Green/Blue)
- Water extent dynamics: Area changes over time

Author: Generated for Multi-Hazard Assessment Project
"""

import ee
import geemap
import pandas as pd
import os
from datetime import datetime

# Import GEE authentication (initializes with project 'knight-484710')
import Gee_auth

# =============================================================================
# CONFIGURATION SECTION
# =============================================================================

# Area of Interest (AOI) - Same as shoreline detection (Damietta, Egypt)
AOI_COORDINATES = [
    [31.23329969802593, 31.73487798289153],
    [31.16901585075926, 31.35694823889927],
    [32.57440047248624, 31.07184299687893],
    [32.71324438469522, 31.42652799895258],
    [31.23329969802593, 31.73487798289153]  # Closing the polygon
]

# Time period for analysis
START_YEAR = 1990
END_YEAR = 2024

# Cloud cover threshold (%)
MAX_CLOUD_COVER = 20

# NDWI threshold for water detection (water pixels > threshold)
NDWI_WATER_THRESHOLD = 0.3

# Seasonal definitions (month ranges)
SEASONS = {
    'Winter': [12, 1, 2],
    'Spring': [3, 4, 5],
    'Summer': [6, 7, 8],
    'Autumn': [9, 10, 11]
}

# Export settings
EXPORT_FOLDER = 'Water_Quality_Analysis_Damietta'
EXPORT_SCALE = 30  # meters

# Visualization parameters
VIS_PARAMS_NDTI = {'min': -0.3, 'max': 0.3, 'palette': ['blue', 'cyan', 'green', 'yellow', 'orange', 'red']}
VIS_PARAMS_CHLOROPHYLL = {'min': 0.5, 'max': 2.5, 'palette': ['blue', 'green', 'yellow', 'orange', 'red']}
VIS_PARAMS_WATER = {'min': 0, 'max': 1, 'palette': ['white', 'blue']}
VIS_PARAMS_EXTENT = {'min': 0, 'max': 1, 'palette': ['brown', 'cyan']}

# =============================================================================
# HELPER FUNCTIONS - CLOUD MASKING
# =============================================================================

def mask_sentinel2_clouds(image):
    """
    Apply cloud mask to Sentinel-2 imagery using SCL band.

    Args:
        image: Sentinel-2 ee.Image with SCL band

    Returns:
        Cloud-masked ee.Image
    """
    scl = image.select('SCL')
    # Keep only vegetation (4), bare soil (5), water (6)
    clear_mask = scl.eq(4).Or(scl.eq(5)).Or(scl.eq(6))
    return image.updateMask(clear_mask)


def mask_sentinel2_clouds_qa60(image):
    """
    Alternative cloud masking using QA60 band.

    Args:
        image: Sentinel-2 ee.Image with QA60 band

    Returns:
        Cloud-masked ee.Image
    """
    qa = image.select('QA60')
    cloud_bit_mask = 1 << 10
    cirrus_bit_mask = 1 << 11
    mask = qa.bitwiseAnd(cloud_bit_mask).eq(0).And(
        qa.bitwiseAnd(cirrus_bit_mask).eq(0)
    )
    return image.updateMask(mask)


def mask_landsat_clouds(image):
    """
    Apply cloud mask to Landsat imagery using QA_PIXEL band.

    Args:
        image: Landsat ee.Image with QA_PIXEL band

    Returns:
        Cloud-masked ee.Image
    """
    qa = image.select('QA_PIXEL')
    cloud_shadow_bit = 1 << 3
    cloud_bit = 1 << 4
    snow_bit = 1 << 5

    mask = qa.bitwiseAnd(cloud_shadow_bit).eq(0) \
        .And(qa.bitwiseAnd(cloud_bit).eq(0)) \
        .And(qa.bitwiseAnd(snow_bit).eq(0))

    return image.updateMask(mask)

# =============================================================================
# HELPER FUNCTIONS - BAND NAMING
# =============================================================================

def get_sentinel2_bands():
    """Get Sentinel-2 band names for water quality analysis."""
    return {
        'blue': 'B2',
        'green': 'B3',
        'red': 'B4',
        'red_edge1': 'B5',
        'red_edge2': 'B6',
        'red_edge3': 'B7',
        'nir': 'B8',
        'nir_narrow': 'B8A',
        'swir1': 'B11',
        'swir2': 'B12'
    }


def get_landsat_bands(sensor):
    """
    Get Landsat band names for water quality analysis.

    Args:
        sensor: 'LANDSAT_5', 'LANDSAT_7', 'LANDSAT_8', or 'LANDSAT_9'
    """
    if sensor in ['LANDSAT_5', 'LANDSAT_7']:
        return {
            'blue': 'SR_B1',
            'green': 'SR_B2',
            'red': 'SR_B3',
            'nir': 'SR_B4',
            'swir1': 'SR_B5',
            'swir2': 'SR_B7'
        }
    else:  # LANDSAT_8, LANDSAT_9
        return {
            'blue': 'SR_B2',
            'green': 'SR_B3',
            'red': 'SR_B4',
            'nir': 'SR_B5',
            'swir1': 'SR_B6',
            'swir2': 'SR_B7'
        }

# =============================================================================
# WATER DETECTION FUNCTIONS
# =============================================================================

def calculate_ndwi(image, green_band, nir_band):
    """
    Calculate NDWI for water detection.

    NDWI = (Green - NIR) / (Green + NIR)

    Args:
        image: ee.Image
        green_band: Name of green band
        nir_band: Name of NIR band

    Returns:
        ee.Image with NDWI band
    """
    ndwi = image.normalizedDifference([green_band, nir_band]).rename('NDWI')
    return ndwi


def create_water_mask(image, green_band, nir_band, threshold=0.3):
    """
    Create binary water mask using NDWI threshold.

    Args:
        image: ee.Image
        green_band: Name of green band
        nir_band: Name of NIR band
        threshold: NDWI threshold for water detection

    Returns:
        ee.Image binary water mask (1=water, 0=land)
    """
    ndwi = calculate_ndwi(image, green_band, nir_band)
    water_mask = ndwi.gt(threshold).rename('water_mask')
    return water_mask


def apply_water_mask(image, water_mask):
    """
    Apply water mask to image, keeping only water pixels.

    Args:
        image: ee.Image to mask
        water_mask: ee.Image binary water mask

    Returns:
        ee.Image with only water pixels
    """
    return image.updateMask(water_mask)

# =============================================================================
# WATER QUALITY INDEX FUNCTIONS
# =============================================================================

def calculate_ndti(image, red_band, green_band):
    """
    Calculate Normalized Difference Turbidity Index.

    NDTI = (Red - Green) / (Red + Green)
    Higher values indicate higher turbidity.

    Args:
        image: ee.Image
        red_band: Name of red band
        green_band: Name of green band

    Returns:
        ee.Image with NDTI band
    """
    ndti = image.normalizedDifference([red_band, green_band]).rename('NDTI')
    return ndti


def calculate_chlorophyll_proxy_s2(image, bands):
    """
    Calculate chlorophyll-a proxy for Sentinel-2.

    Primary: B5/B4 (Red Edge 1 / Red)
    Fallback: B3/B2 (Green / Blue) - less accurate but more stable

    Args:
        image: Sentinel-2 ee.Image
        bands: Dictionary of band names

    Returns:
        ee.Image with chlorophyll proxy band
    """
    # Primary method: Red Edge / Red ratio
    chl_primary = image.select(bands['red_edge1']).divide(
        image.select(bands['red']).add(0.0001)  # Avoid division by zero
    ).rename('CHL_proxy')

    return chl_primary


def calculate_chlorophyll_proxy_landsat(image, bands):
    """
    Calculate chlorophyll-a proxy for Landsat.

    Uses Green/Blue ratio as proxy (limited compared to Sentinel-2).

    Args:
        image: Landsat ee.Image
        bands: Dictionary of band names

    Returns:
        ee.Image with chlorophyll proxy band
    """
    chl_proxy = image.select(bands['green']).divide(
        image.select(bands['blue']).add(0.0001)
    ).rename('CHL_proxy')

    return chl_proxy


def calculate_tsi(chlorophyll_value):
    """
    Calculate Trophic State Index from chlorophyll-a.

    TSI = 9.81 * ln(Chl-a) + 30.6

    This is for reference - actual Chl-a values need calibration.
    """
    return 9.81 * chlorophyll_value.log().add(30.6)

# =============================================================================
# WATER EXTENT FUNCTIONS
# =============================================================================

def calculate_water_area(water_mask, aoi, scale=30):
    """
    Calculate total water area within AOI.

    Args:
        water_mask: ee.Image binary water mask
        aoi: ee.Geometry
        scale: Scale in meters

    Returns:
        ee.Number area in square kilometers
    """
    # Count water pixels and convert to area
    pixel_area = ee.Image.pixelArea()
    water_area = water_mask.multiply(pixel_area).reduceRegion(
        reducer=ee.Reducer.sum(),
        geometry=aoi,
        scale=scale,
        maxPixels=1e13,
        bestEffort=True
    )

    # Convert from m² to km²
    area_km2 = ee.Number(water_area.get('water_mask')).divide(1e6)
    return area_km2


def calculate_water_extent_stats(water_mask, aoi, scale=30):
    """
    Calculate water extent statistics.

    Args:
        water_mask: ee.Image binary water mask
        aoi: ee.Geometry
        scale: Scale in meters

    Returns:
        Dictionary with area and coverage percentage
    """
    # Total AOI area
    aoi_area = aoi.area(scale)

    # Water area
    water_area = calculate_water_area(water_mask, aoi, scale)

    # Coverage percentage
    coverage = water_area.multiply(1e6).divide(aoi_area).multiply(100)

    return {
        'water_area_km2': water_area,
        'coverage_percent': coverage
    }

# =============================================================================
# IMAGE PROCESSING PIPELINE
# =============================================================================

def process_sentinel2_image(image, aoi):
    """
    Process a single Sentinel-2 image for water quality analysis.

    Args:
        image: Sentinel-2 ee.Image
        aoi: ee.Geometry

    Returns:
        ee.Image with water quality bands and properties
    """
    bands = get_sentinel2_bands()

    # Apply cloud mask
    masked = mask_sentinel2_clouds(image)

    # Create water mask
    water_mask = create_water_mask(masked, bands['green'], bands['nir'], NDWI_WATER_THRESHOLD)

    # Apply water mask to get only water pixels
    water_only = apply_water_mask(masked, water_mask)

    # Calculate water quality indices
    ndti = calculate_ndti(water_only, bands['red'], bands['green'])
    chl = calculate_chlorophyll_proxy_s2(water_only, bands)
    ndwi = calculate_ndwi(masked, bands['green'], bands['nir'])

    # Calculate water area
    water_area = calculate_water_area(water_mask, aoi, 10)  # 10m for Sentinel-2

    # Combine all bands
    result = ndwi.addBands([ndti, chl, water_mask.rename('water')])

    # Add properties
    result = result.set({
        'water_area_km2': water_area,
        'system:time_start': image.get('system:time_start'),
        'date': image.date().format('YYYY-MM-dd')
    })

    return result


def process_landsat_image(image, aoi, sensor):
    """
    Process a single Landsat image for water quality analysis.

    Args:
        image: Landsat ee.Image
        aoi: ee.Geometry
        sensor: Landsat sensor name

    Returns:
        ee.Image with water quality bands and properties
    """
    bands = get_landsat_bands(sensor)

    # Apply cloud mask
    masked = mask_landsat_clouds(image)

    # Create water mask
    water_mask = create_water_mask(masked, bands['green'], bands['nir'], NDWI_WATER_THRESHOLD)

    # Apply water mask to get only water pixels
    water_only = apply_water_mask(masked, water_mask)

    # Calculate water quality indices
    ndti = calculate_ndti(water_only, bands['red'], bands['green'])
    chl = calculate_chlorophyll_proxy_landsat(water_only, bands)
    ndwi = calculate_ndwi(masked, bands['green'], bands['nir'])

    # Calculate water area
    water_area = calculate_water_area(water_mask, aoi, 30)  # 30m for Landsat

    # Combine all bands
    result = ndwi.addBands([ndti, chl, water_mask.rename('water')])

    # Add properties
    result = result.set({
        'water_area_km2': water_area,
        'system:time_start': image.get('system:time_start'),
        'date': image.date().format('YYYY-MM-dd'),
        'sensor': sensor
    })

    return result

# =============================================================================
# IMAGE COLLECTION FUNCTIONS
# =============================================================================

def get_sentinel2_collection(aoi, start_date, end_date, max_cloud=20):
    """
    Get Sentinel-2 Surface Reflectance collection.

    Args:
        aoi: ee.Geometry
        start_date: Start date string
        end_date: End date string
        max_cloud: Maximum cloud cover percentage

    Returns:
        ee.ImageCollection
    """
    collection = ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED') \
        .filterBounds(aoi) \
        .filterDate(start_date, end_date) \
        .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', max_cloud))

    return collection


def get_landsat_collection(aoi, start_date, end_date, sensor, max_cloud=20):
    """
    Get Landsat Surface Reflectance collection.

    Args:
        aoi: ee.Geometry
        start_date: Start date string
        end_date: End date string
        sensor: Landsat sensor name
        max_cloud: Maximum cloud cover percentage

    Returns:
        ee.ImageCollection
    """
    collection_ids = {
        'LANDSAT_5': 'LANDSAT/LT05/C02/T1_L2',
        'LANDSAT_7': 'LANDSAT/LE07/C02/T1_L2',
        'LANDSAT_8': 'LANDSAT/LC08/C02/T1_L2',
        'LANDSAT_9': 'LANDSAT/LC09/C02/T1_L2'
    }

    collection_id = collection_ids.get(sensor)
    if not collection_id:
        raise ValueError(f"Unknown sensor: {sensor}")

    collection = ee.ImageCollection(collection_id) \
        .filterBounds(aoi) \
        .filterDate(start_date, end_date) \
        .filter(ee.Filter.lt('CLOUD_COVER', max_cloud))

    return collection


def get_combined_collection(aoi, start_year, end_year, max_cloud=20):
    """
    Get combined Landsat and Sentinel-2 collection for full time series.

    Uses appropriate sensors for each time period:
    - 1984-1999: Landsat 5
    - 1999-2003: Landsat 7
    - 2003-2012: Landsat 5 (backup) + Landsat 7
    - 2013-2015: Landsat 8
    - 2015-present: Sentinel-2 (primary) + Landsat 8/9

    Args:
        aoi: ee.Geometry
        start_year: Start year
        end_year: End year
        max_cloud: Maximum cloud cover

    Returns:
        List of dictionaries with collection info
    """
    collections = []

    # Landsat 5: 1984-2012
    if start_year <= 2012:
        l5_start = max(start_year, 1984)
        l5_end = min(end_year, 2012)
        collections.append({
            'sensor': 'LANDSAT_5',
            'start': f'{l5_start}-01-01',
            'end': f'{l5_end}-12-31',
            'scale': 30
        })

    # Landsat 7: 1999-present (SLC-off after 2003, but still useful)
    if start_year <= 2003 and end_year >= 1999:
        l7_start = max(start_year, 1999)
        l7_end = min(end_year, 2003)  # Avoid SLC-off period
        collections.append({
            'sensor': 'LANDSAT_7',
            'start': f'{l7_start}-01-01',
            'end': f'{l7_end}-12-31',
            'scale': 30
        })

    # Landsat 8: 2013-present
    if end_year >= 2013:
        l8_start = max(start_year, 2013)
        l8_end = min(end_year, 2024)
        collections.append({
            'sensor': 'LANDSAT_8',
            'start': f'{l8_start}-01-01',
            'end': f'{l8_end}-12-31',
            'scale': 30
        })

    # Sentinel-2: 2017-present (high resolution)
    if end_year >= 2017:
        s2_start = max(start_year, 2017)
        s2_end = end_year
        collections.append({
            'sensor': 'SENTINEL_2',
            'start': f'{s2_start}-01-01',
            'end': f'{s2_end}-12-31',
            'scale': 10
        })

    return collections

# =============================================================================
# SEASONAL AND TIME SERIES ANALYSIS
# =============================================================================

def get_season(month):
    """
    Get season name from month number.

    Args:
        month: Month number (1-12)

    Returns:
        Season name string
    """
    for season, months in SEASONS.items():
        if month in months:
            return season
    return 'Unknown'


def aggregate_by_month(collection, aoi, band_name):
    """
    Aggregate image collection by month.

    Args:
        collection: ee.ImageCollection
        aoi: ee.Geometry
        band_name: Band to aggregate

    Returns:
        ee.FeatureCollection with monthly statistics
    """
    def compute_monthly_stats(year_month):
        year_month = ee.List(year_month)
        year = ee.Number(year_month.get(0))
        month = ee.Number(year_month.get(1))

        start = ee.Date.fromYMD(year, month, 1)
        end = start.advance(1, 'month')

        filtered = collection.filterDate(start, end)

        # Compute statistics
        mean_img = filtered.select(band_name).mean()
        stats = mean_img.reduceRegion(
            reducer=ee.Reducer.mean().combine(
                ee.Reducer.stdDev(), '', True
            ).combine(
                ee.Reducer.minMax(), '', True
            ),
            geometry=aoi,
            scale=30,
            maxPixels=1e13,
            bestEffort=True
        )

        return ee.Feature(None, {
            'year': year,
            'month': month,
            'date': start.format('YYYY-MM'),
            'mean': stats.get(f'{band_name}_mean'),
            'stdDev': stats.get(f'{band_name}_stdDev'),
            'min': stats.get(f'{band_name}_min'),
            'max': stats.get(f'{band_name}_max'),
            'image_count': filtered.size()
        })

    # Generate year-month combinations
    years = ee.List.sequence(START_YEAR, END_YEAR)
    months = ee.List.sequence(1, 12)

    year_months = years.map(lambda y: months.map(lambda m: ee.List([y, m]))).flatten()

    monthly_stats = ee.FeatureCollection(year_months.map(compute_monthly_stats))

    return monthly_stats


def aggregate_by_season(collection, aoi, band_name, year):
    """
    Aggregate image collection by season for a specific year.

    Args:
        collection: ee.ImageCollection
        aoi: ee.Geometry
        band_name: Band to aggregate
        year: Year to analyze

    Returns:
        Dictionary with seasonal statistics
    """
    results = {}

    for season, months in SEASONS.items():
        # Handle winter crossing year boundary
        if season == 'Winter':
            # December of previous year + Jan/Feb of current year
            start = ee.Date.fromYMD(year - 1, 12, 1)
            end = ee.Date.fromYMD(year, 3, 1)
        else:
            start = ee.Date.fromYMD(year, months[0], 1)
            end = ee.Date.fromYMD(year, months[-1], 1).advance(1, 'month')

        filtered = collection.filterDate(start, end)

        # Compute seasonal composite and statistics
        seasonal_mean = filtered.select(band_name).mean()

        stats = seasonal_mean.reduceRegion(
            reducer=ee.Reducer.mean().combine(
                ee.Reducer.stdDev(), '', True
            ).combine(
                ee.Reducer.minMax(), '', True
            ),
            geometry=aoi,
            scale=30,
            maxPixels=1e13,
            bestEffort=True
        )

        results[season] = {
            'mean': stats.get(f'{band_name}_mean'),
            'stdDev': stats.get(f'{band_name}_stdDev'),
            'min': stats.get(f'{band_name}_min'),
            'max': stats.get(f'{band_name}_max')
        }

    return results


def compute_water_extent_time_series(aoi, start_year, end_year, temporal_resolution='monthly'):
    """
    Compute water extent time series.

    Args:
        aoi: ee.Geometry
        start_year: Start year
        end_year: End year
        temporal_resolution: 'monthly' or 'yearly'

    Returns:
        ee.FeatureCollection with water extent over time
    """
    bands = get_sentinel2_bands()

    def compute_extent_for_period(period_info):
        period_info = ee.Dictionary(period_info)
        start = ee.Date(period_info.get('start'))
        end = ee.Date(period_info.get('end'))

        # Get Sentinel-2 collection for this period
        collection = ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED') \
            .filterBounds(aoi) \
            .filterDate(start, end) \
            .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', MAX_CLOUD_COVER))

        # Create composite
        composite = collection.median()

        # Calculate water mask
        water_mask = create_water_mask(composite, 'B3', 'B8', NDWI_WATER_THRESHOLD)

        # Calculate area
        water_area = calculate_water_area(water_mask, aoi, 10)

        return ee.Feature(None, {
            'date': start.format('YYYY-MM'),
            'water_area_km2': water_area,
            'image_count': collection.size()
        })

    # Generate time periods
    if temporal_resolution == 'monthly':
        periods = []
        for year in range(max(start_year, 2017), end_year + 1):
            for month in range(1, 13):
                start = f'{year}-{month:02d}-01'
                if month == 12:
                    end = f'{year + 1}-01-01'
                else:
                    end = f'{year}-{month + 1:02d}-01'
                periods.append({'start': start, 'end': end})
    else:  # yearly
        periods = []
        for year in range(max(start_year, 2017), end_year + 1):
            periods.append({'start': f'{year}-01-01', 'end': f'{year}-12-31'})

    periods_list = ee.List(periods)
    extent_series = ee.FeatureCollection(periods_list.map(compute_extent_for_period))

    return extent_series

# =============================================================================
# COMPREHENSIVE ANALYSIS FUNCTION
# =============================================================================

def run_water_quality_analysis(aoi, start_year, end_year):
    """
    Run comprehensive water quality analysis.

    Args:
        aoi: ee.Geometry
        start_year: Start year
        end_year: End year

    Returns:
        Dictionary with analysis results
    """
    print("="*60)
    print("WATER QUALITY AND EXTENT ANALYSIS")
    print("Damietta, Egypt - Lake Manzala Region")
    print("="*60)

    results = {
        'processed_images': {},
        'time_series': {},
        'statistics': {},
        'errors': []
    }

    # Get collection info for the time period
    collection_info = get_combined_collection(aoi, start_year, end_year, MAX_CLOUD_COVER)

    print(f"\nAnalyzing period: {start_year} to {end_year}")
    print(f"Collections to process: {len(collection_info)}")

    # Process each sensor collection
    for info in collection_info:
        sensor = info['sensor']
        print(f"\nProcessing {sensor} ({info['start']} to {info['end']})...")

        try:
            if sensor == 'SENTINEL_2':
                collection = get_sentinel2_collection(
                    aoi, info['start'], info['end'], MAX_CLOUD_COVER
                )

                # Process images
                processed = collection.map(lambda img: process_sentinel2_image(img, aoi))

            else:  # Landsat
                collection = get_landsat_collection(
                    aoi, info['start'], info['end'], sensor, MAX_CLOUD_COVER
                )

                # Process images
                processed = collection.map(lambda img: process_landsat_image(img, aoi, sensor))

            # Get image count
            count = collection.size().getInfo()
            print(f"  Images found: {count}")

            if count > 0:
                results['processed_images'][sensor] = {
                    'collection': processed,
                    'count': count,
                    'period': f"{info['start']} to {info['end']}",
                    'scale': info['scale']
                }
            else:
                results['errors'].append(f"No images found for {sensor}")

        except Exception as e:
            error_msg = f"Error processing {sensor}: {str(e)}"
            print(f"  {error_msg}")
            results['errors'].append(error_msg)

    return results


def compute_summary_statistics(results, aoi):
    """
    Compute summary statistics for all processed collections.

    Args:
        results: Dictionary from run_water_quality_analysis
        aoi: ee.Geometry

    Returns:
        Dictionary with summary statistics
    """
    print("\n" + "="*60)
    print("COMPUTING SUMMARY STATISTICS")
    print("="*60)

    summary = {}

    for sensor, data in results['processed_images'].items():
        print(f"\nComputing statistics for {sensor}...")

        collection = data['collection']

        # Compute mean values across all images
        try:
            # Mean NDTI
            ndti_mean = collection.select('NDTI').mean()
            ndti_stats = ndti_mean.reduceRegion(
                reducer=ee.Reducer.mean().combine(ee.Reducer.stdDev(), '', True),
                geometry=aoi,
                scale=data['scale'],
                maxPixels=1e13,
                bestEffort=True
            ).getInfo()

            # Mean Chlorophyll proxy
            chl_mean = collection.select('CHL_proxy').mean()
            chl_stats = chl_mean.reduceRegion(
                reducer=ee.Reducer.mean().combine(ee.Reducer.stdDev(), '', True),
                geometry=aoi,
                scale=data['scale'],
                maxPixels=1e13,
                bestEffort=True
            ).getInfo()

            # Mean water extent
            water_mean = collection.select('water').mean()
            water_stats = water_mean.reduceRegion(
                reducer=ee.Reducer.mean(),
                geometry=aoi,
                scale=data['scale'],
                maxPixels=1e13,
                bestEffort=True
            ).getInfo()

            summary[sensor] = {
                'period': data['period'],
                'image_count': data['count'],
                'ndti': ndti_stats,
                'chlorophyll': chl_stats,
                'water_coverage': water_stats
            }

            print(f"  NDTI mean: {ndti_stats.get('NDTI_mean', 'N/A')}")
            print(f"  CHL proxy mean: {chl_stats.get('CHL_proxy_mean', 'N/A')}")

        except Exception as e:
            print(f"  Error computing statistics: {str(e)}")

    return summary

# =============================================================================
# EXPORT FUNCTIONS
# =============================================================================

def export_time_series_to_csv(time_series_fc, description, folder):
    """
    Export time series FeatureCollection to CSV.

    Args:
        time_series_fc: ee.FeatureCollection with time series data
        description: Export description
        folder: Google Drive folder

    Returns:
        Export task
    """
    task = ee.batch.Export.table.toDrive(
        collection=time_series_fc,
        description=description,
        folder=folder,
        fileNamePrefix=description,
        fileFormat='CSV'
    )
    task.start()
    print(f"  Export started: {description}")
    return task


def export_water_quality_raster(image, aoi, description, folder, scale=30):
    """
    Export water quality raster to Google Drive.

    Args:
        image: ee.Image with water quality bands
        aoi: ee.Geometry
        description: Export description
        folder: Google Drive folder
        scale: Export scale in meters

    Returns:
        Export task
    """
    task = ee.batch.Export.image.toDrive(
        image=image.toFloat(),
        description=description,
        folder=folder,
        region=aoi,
        scale=scale,
        maxPixels=1e13,
        fileFormat='GeoTiff'
    )
    task.start()
    print(f"  Export started: {description}")
    return task


def export_all_results(results, aoi, folder):
    """
    Export all analysis results.

    Args:
        results: Analysis results dictionary
        aoi: ee.Geometry
        folder: Google Drive folder

    Returns:
        List of export tasks
    """
    print("\n" + "="*60)
    print("EXPORTING RESULTS TO GOOGLE DRIVE")
    print("="*60)

    tasks = []

    # Export composite images for each sensor
    for sensor, data in results['processed_images'].items():
        collection = data['collection']

        # Create composite
        composite = collection.median()

        # Export NDTI composite
        task = export_water_quality_raster(
            composite.select('NDTI'),
            aoi,
            f'NDTI_{sensor}',
            folder,
            data['scale']
        )
        tasks.append(task)

        # Export Chlorophyll composite
        task = export_water_quality_raster(
            composite.select('CHL_proxy'),
            aoi,
            f'CHL_{sensor}',
            folder,
            data['scale']
        )
        tasks.append(task)

        # Export water mask composite
        task = export_water_quality_raster(
            composite.select('water'),
            aoi,
            f'Water_Mask_{sensor}',
            folder,
            data['scale']
        )
        tasks.append(task)

    print(f"\nTotal export tasks started: {len(tasks)}")
    print(f"Check your Google Drive folder: {folder}")

    return tasks

# =============================================================================
# VISUALIZATION FUNCTIONS
# =============================================================================

def create_water_quality_map(results, aoi):
    """
    Create interactive map with water quality layers.

    Args:
        results: Analysis results dictionary
        aoi: ee.Geometry

    Returns:
        geemap.Map object
    """
    print("\n" + "="*60)
    print("CREATING INTERACTIVE MAP")
    print("="*60)

    # Create map centered on AOI
    Map = geemap.Map()
    Map.centerObject(aoi, 10)

    # Add AOI boundary
    Map.addLayer(aoi, {'color': 'yellow'}, 'Area of Interest', False)

    # Add layers for each sensor
    for sensor, data in results['processed_images'].items():
        collection = data['collection']
        composite = collection.median()

        print(f"\nAdding layers for {sensor}...")

        # Add water mask
        Map.addLayer(
            composite.select('water').selfMask(),
            VIS_PARAMS_WATER,
            f'Water Mask ({sensor})',
            sensor == 'SENTINEL_2'  # Show Sentinel-2 by default
        )

        # Add NDTI (turbidity)
        Map.addLayer(
            composite.select('NDTI').selfMask(),
            VIS_PARAMS_NDTI,
            f'Turbidity NDTI ({sensor})',
            False
        )

        # Add Chlorophyll proxy
        Map.addLayer(
            composite.select('CHL_proxy').selfMask(),
            VIS_PARAMS_CHLOROPHYLL,
            f'Chlorophyll Proxy ({sensor})',
            False
        )

        # Add NDWI
        Map.addLayer(
            composite.select('NDWI'),
            {'min': -1, 'max': 1, 'palette': ['red', 'yellow', 'green', 'cyan', 'blue']},
            f'NDWI ({sensor})',
            False
        )

    # Add legends
    Map.add_legend(
        title='Turbidity (NDTI)',
        legend_dict={
            'Low (Clear)': '#0000ff',
            'Moderate': '#00ff00',
            'High (Turbid)': '#ff0000'
        }
    )

    return Map


def create_time_series_chart(collection, aoi, band_name, title):
    """
    Create time series chart for a band.

    Note: For full chart functionality, use in Jupyter notebook with geemap.

    Args:
        collection: ee.ImageCollection
        aoi: ee.Geometry
        band_name: Band to chart
        title: Chart title

    Returns:
        Chart data as dictionary (for plotting with matplotlib/pandas)
    """
    # Reduce region to get time series
    def extract_value(image):
        stats = image.select(band_name).reduceRegion(
            reducer=ee.Reducer.mean(),
            geometry=aoi,
            scale=30,
            maxPixels=1e13,
            bestEffort=True
        )
        return ee.Feature(None, {
            'date': image.date().format('YYYY-MM-dd'),
            'value': stats.get(band_name),
            'system:time_start': image.get('system:time_start')
        })

    time_series = collection.map(extract_value)

    return time_series


def print_summary_report(results, summary_stats):
    """
    Print summary report to console.

    Args:
        results: Analysis results dictionary
        summary_stats: Summary statistics dictionary
    """
    print("\n" + "="*60)
    print("WATER QUALITY ANALYSIS SUMMARY REPORT")
    print("="*60)

    print("\n1. DATA COVERAGE")
    print("-"*40)
    for sensor, data in results['processed_images'].items():
        print(f"\n{sensor}:")
        print(f"  Period: {data['period']}")
        print(f"  Images processed: {data['count']}")
        print(f"  Resolution: {data['scale']}m")

    print("\n2. WATER QUALITY STATISTICS")
    print("-"*40)
    for sensor, stats in summary_stats.items():
        print(f"\n{sensor} ({stats['period']}):")

        ndti = stats.get('ndti', {})
        if ndti:
            ndti_mean = ndti.get('NDTI_mean')
            ndti_std = ndti.get('NDTI_stdDev')
            if ndti_mean is not None:
                print(f"  Turbidity (NDTI):")
                print(f"    Mean: {ndti_mean:.4f}")
                if ndti_std:
                    print(f"    Std Dev: {ndti_std:.4f}")

        chl = stats.get('chlorophyll', {})
        if chl:
            chl_mean = chl.get('CHL_proxy_mean')
            chl_std = chl.get('CHL_proxy_stdDev')
            if chl_mean is not None:
                print(f"  Chlorophyll Proxy:")
                print(f"    Mean: {chl_mean:.4f}")
                if chl_std:
                    print(f"    Std Dev: {chl_std:.4f}")

    if results['errors']:
        print("\n3. ERRORS/WARNINGS")
        print("-"*40)
        for error in results['errors']:
            print(f"  - {error}")

    print("\n" + "="*60)

# =============================================================================
# MAIN EXECUTION
# =============================================================================

def main(export_results=True, show_map=True):
    """
    Main function to run water quality analysis.

    Args:
        export_results: Whether to export results to Google Drive
        show_map: Whether to create interactive map

    Returns:
        Dictionary with analysis results and map
    """
    print("="*60)
    print("WATER QUALITY AND EXTENT DYNAMICS ANALYSIS")
    print("Damietta, Egypt - Lake Manzala Region")
    print("="*60)

    # GEE authentication handled by Gee_auth module import
    print("✓ Google Earth Engine initialized (project: knight-484710)")

    # Create AOI geometry
    aoi = ee.Geometry.Polygon([AOI_COORDINATES])
    print(f"\nArea of Interest: Damietta region near Lake Manzala, Egypt")

    # Run water quality analysis
    print(f"\nAnalyzing water quality from {START_YEAR} to {END_YEAR}")
    print(f"NDWI water threshold: {NDWI_WATER_THRESHOLD}")

    results = run_water_quality_analysis(aoi, START_YEAR, END_YEAR)

    # Compute summary statistics
    summary_stats = compute_summary_statistics(results, aoi)
    results['statistics'] = summary_stats

    # Print summary report
    print_summary_report(results, summary_stats)

    # Export results
    if export_results:
        export_all_results(results, aoi, EXPORT_FOLDER)

    # Create interactive map
    Map = None
    if show_map:
        Map = create_water_quality_map(results, aoi)
        print("\nInteractive map created. Display with Map or Map.to_html()")

    return {
        'results': results,
        'statistics': summary_stats,
        'aoi': aoi,
        'map': Map
    }


# =============================================================================
# SCRIPT ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    """
    Run the water quality analysis.

    Usage:
        python water_quality_analysis.py

    Or import and run:
        from water_quality_analysis import main
        results = main()
        results['map'].show()
    """

    output = main(
        export_results=True,
        show_map=True
    )

    # Save map to HTML
    if output['map'] is not None:
        try:
            output['map'].to_html('water_quality_map.html')
            print("\nMap saved to: water_quality_map.html")
        except Exception as e:
            print(f"\nCould not save map: {str(e)}")

    print("\n✓ Water quality analysis complete!")
