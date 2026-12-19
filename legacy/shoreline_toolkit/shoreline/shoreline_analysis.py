"""
Shoreline Change Detection Analysis for Damietta, Egypt (Near Lake Manzala)
Multi-hazard Assessment: Coastal Erosion and Accretion Analysis (1984-2025)

This script uses Google Earth Engine to analyze shoreline changes using
Landsat (1984-present) and Sentinel-2 (2017-present) imagery.

Author: Generated for Multi-Hazard Assessment Project
"""

import ee
import geemap
import os
from datetime import datetime

# Import GEE authentication (initializes with project 'knight-484710')
import Gee_auth

# =============================================================================
# CONFIGURATION SECTION - Modify these parameters as needed
# =============================================================================

# Area of Interest (AOI) - Damietta, Egypt near Lake Manzala
AOI_COORDINATES = [
    [31.23329969802593, 31.73487798289153],
    [31.16901585075926, 31.35694823889927],
    [32.57440047248624, 31.07184299687893],
    [32.71324438469522, 31.42652799895258],
    [31.23329969802593, 31.73487798289153]  # Closing the polygon
]

# Analysis epochs (years to analyze)
EPOCHS = [1990, 1995, 2000, 2005, 2010, 2015, 2020, 2024]

# Date ranges for each epoch (dry season: May-September for Egypt)
# Using dry season to minimize tidal variability
EPOCH_DATE_RANGES = {
    1990: ('1989-05-01', '1991-09-30'),
    1995: ('1994-05-01', '1996-09-30'),
    2000: ('1999-05-01', '2001-09-30'),
    2005: ('2004-05-01', '2006-09-30'),
    2010: ('2009-05-01', '2011-09-30'),
    2015: ('2014-05-01', '2016-09-30'),
    2020: ('2019-05-01', '2021-09-30'),
    2024: ('2023-05-01', '2024-09-30'),
}

# Sensor mapping by epoch
SENSOR_BY_EPOCH = {
    1990: 'LANDSAT_5',
    1995: 'LANDSAT_5',
    2000: 'LANDSAT_7',
    2005: 'LANDSAT_5',
    2010: 'LANDSAT_5',
    2015: 'LANDSAT_8',
    2020: 'LANDSAT_8',
    2024: 'SENTINEL_2',  # Use Sentinel-2 for recent high-res data
}

# Cloud cover threshold (%)
MAX_CLOUD_COVER = 20

# NDWI threshold for water classification
# Water > threshold, Land <= threshold
NDWI_THRESHOLD = 0.0

# Use MNDWI instead of NDWI for turbid water (set to True if needed)
USE_MNDWI = False

# Dynamic thresholding using Otsu method
USE_DYNAMIC_THRESHOLD = True

# Export scale in meters
EXPORT_SCALE = 30  # Landsat resolution

# Export folder in Google Drive
EXPORT_FOLDER = 'Shoreline_Analysis_Damietta'

# Visualization parameters
VIS_PARAMS_NDWI = {'min': -1, 'max': 1, 'palette': ['red', 'yellow', 'green', 'cyan', 'blue']}
VIS_PARAMS_WATER = {'min': 0, 'max': 1, 'palette': ['brown', 'blue']}
VIS_PARAMS_CHANGE = {'min': -1, 'max': 1, 'palette': ['red', 'white', 'green']}  # Erosion=red, Stable=white, Accretion=green

# =============================================================================
# HELPER FUNCTIONS - CLOUD MASKING
# =============================================================================

def mask_landsat_clouds(image):
    """
    Apply cloud mask to Landsat imagery using QA_PIXEL band.

    Works with Landsat 4-9 Collection 2 Surface Reflectance.

    Args:
        image: Landsat ee.Image with QA_PIXEL band

    Returns:
        Cloud-masked ee.Image
    """
    # Get QA_PIXEL band
    qa = image.select('QA_PIXEL')

    # Bit positions for cloud masking
    # Bit 3: Cloud shadow, Bit 4: Cloud, Bit 5: Snow
    cloud_shadow_bit = 1 << 3
    cloud_bit = 1 << 4
    snow_bit = 1 << 5

    # Create mask where all these bits are 0 (clear)
    mask = qa.bitwiseAnd(cloud_shadow_bit).eq(0) \
        .And(qa.bitwiseAnd(cloud_bit).eq(0)) \
        .And(qa.bitwiseAnd(snow_bit).eq(0))

    return image.updateMask(mask)


def mask_sentinel2_clouds(image):
    """
    Apply cloud mask to Sentinel-2 imagery using SCL band.

    Args:
        image: Sentinel-2 ee.Image with SCL band

    Returns:
        Cloud-masked ee.Image
    """
    # Scene Classification Layer (SCL) band
    scl = image.select('SCL')

    # Clear pixels: 4 (vegetation), 5 (bare soil), 6 (water), 11 (snow/ice for completeness)
    # Mask out: 3 (cloud shadow), 8 (cloud medium prob), 9 (cloud high prob), 10 (thin cirrus)
    clear_mask = scl.eq(4).Or(scl.eq(5)).Or(scl.eq(6)).Or(scl.eq(11))

    return image.updateMask(clear_mask)


def mask_sentinel2_clouds_simple(image):
    """
    Alternative cloud masking for Sentinel-2 using QA60 band.
    Use this if SCL band is not available.

    Args:
        image: Sentinel-2 ee.Image with QA60 band

    Returns:
        Cloud-masked ee.Image
    """
    qa = image.select('QA60')

    # Bit 10: Opaque clouds, Bit 11: Cirrus clouds
    cloud_bit_mask = 1 << 10
    cirrus_bit_mask = 1 << 11

    mask = qa.bitwiseAnd(cloud_bit_mask).eq(0) \
        .And(qa.bitwiseAnd(cirrus_bit_mask).eq(0))

    return image.updateMask(mask)

# =============================================================================
# HELPER FUNCTIONS - BAND NAMING
# =============================================================================

def get_landsat_bands(sensor):
    """
    Get band names for different Landsat sensors.

    Args:
        sensor: String indicating sensor ('LANDSAT_5', 'LANDSAT_7', 'LANDSAT_8', 'LANDSAT_9')

    Returns:
        Dictionary with standardized band names
    """
    if sensor in ['LANDSAT_5', 'LANDSAT_7']:
        return {
            'green': 'SR_B2',
            'nir': 'SR_B4',
            'swir': 'SR_B5'
        }
    elif sensor in ['LANDSAT_8', 'LANDSAT_9']:
        return {
            'green': 'SR_B3',
            'nir': 'SR_B5',
            'swir': 'SR_B6'
        }
    else:
        raise ValueError(f"Unknown sensor: {sensor}")


def get_sentinel2_bands():
    """
    Get band names for Sentinel-2.

    Returns:
        Dictionary with standardized band names
    """
    return {
        'green': 'B3',
        'nir': 'B8',
        'swir': 'B11'
    }

# =============================================================================
# HELPER FUNCTIONS - WATER INDEX CALCULATION
# =============================================================================

def calculate_ndwi(image, green_band, nir_band):
    """
    Calculate Normalized Difference Water Index (McFeeters).

    NDWI = (Green - NIR) / (Green + NIR)

    Args:
        image: ee.Image with green and NIR bands
        green_band: Name of green band
        nir_band: Name of NIR band

    Returns:
        ee.Image with NDWI band
    """
    ndwi = image.normalizedDifference([green_band, nir_band]).rename('NDWI')
    return ndwi


def calculate_mndwi(image, green_band, swir_band):
    """
    Calculate Modified Normalized Difference Water Index.

    MNDWI = (Green - SWIR) / (Green + SWIR)
    Better for distinguishing water from built-up areas and turbid water.

    Args:
        image: ee.Image with green and SWIR bands
        green_band: Name of green band
        swir_band: Name of SWIR band

    Returns:
        ee.Image with MNDWI band
    """
    mndwi = image.normalizedDifference([green_band, swir_band]).rename('MNDWI')
    return mndwi


def otsu_threshold(histogram):
    """
    Calculate optimal threshold using Otsu's method.

    Args:
        histogram: ee.Dictionary containing histogram data

    Returns:
        ee.Number representing optimal threshold
    """
    counts = ee.Array(ee.Dictionary(histogram).get('histogram'))
    means = ee.Array(ee.Dictionary(histogram).get('bucketMeans'))
    size = means.length().get([0])
    total = counts.reduce(ee.Reducer.sum(), [0]).get([0])
    sum_val = means.multiply(counts).reduce(ee.Reducer.sum(), [0]).get([0])
    mean = sum_val.divide(total)

    indices = ee.List.sequence(1, size)

    def compute_bss(i):
        """Compute between-class sum of squares."""
        aCounts = counts.slice(0, 0, i)
        aCount = aCounts.reduce(ee.Reducer.sum(), [0]).get([0])
        aMeans = means.slice(0, 0, i)
        aMean = aMeans.multiply(aCounts) \
            .reduce(ee.Reducer.sum(), [0]).get([0]) \
            .divide(aCount)
        bCount = total.subtract(aCount)
        bMean = sum_val.subtract(aCount.multiply(aMean)).divide(bCount)
        return aCount.multiply(aMean.subtract(mean).pow(2)) \
            .add(bCount.multiply(bMean.subtract(mean).pow(2)))

    bss = indices.map(compute_bss)

    return means.sort(ee.Array(bss)).get([-1])


def get_dynamic_threshold(water_index_image, aoi, scale=30):
    """
    Calculate dynamic threshold using Otsu's method.

    Args:
        water_index_image: ee.Image with water index (NDWI or MNDWI)
        aoi: ee.Geometry for analysis area
        scale: Scale for histogram computation

    Returns:
        ee.Number representing optimal threshold
    """
    histogram = water_index_image.reduceRegion(
        reducer=ee.Reducer.histogram(255, 0.01),
        geometry=aoi,
        scale=scale,
        maxPixels=1e13,
        bestEffort=True
    )

    # Get the histogram for the water index band
    band_name = water_index_image.bandNames().get(0)
    hist_dict = histogram.get(band_name)

    threshold = otsu_threshold(ee.Dictionary(hist_dict))
    return threshold

# =============================================================================
# HELPER FUNCTIONS - WATER CLASSIFICATION
# =============================================================================

def classify_water(water_index_image, threshold, aoi=None, use_dynamic=False, scale=30):
    """
    Classify water and land based on water index threshold.

    Args:
        water_index_image: ee.Image with water index
        threshold: Static threshold value
        aoi: Area of interest for dynamic thresholding
        use_dynamic: Whether to use dynamic (Otsu) thresholding
        scale: Scale for histogram computation

    Returns:
        ee.Image with binary water mask (1=water, 0=land)
    """
    if use_dynamic and aoi is not None:
        try:
            threshold = get_dynamic_threshold(water_index_image, aoi, scale)
            print(f"  Using dynamic threshold from Otsu method")
        except Exception as e:
            print(f"  Dynamic thresholding failed, using static threshold: {threshold}")

    water_mask = water_index_image.gt(threshold).rename('water')
    return water_mask

# =============================================================================
# IMAGERY COLLECTION FUNCTIONS
# =============================================================================

def get_landsat_collection(sensor, aoi, start_date, end_date, max_cloud=20):
    """
    Get Landsat Surface Reflectance collection filtered by parameters.

    Args:
        sensor: Landsat sensor ('LANDSAT_5', 'LANDSAT_7', 'LANDSAT_8', 'LANDSAT_9')
        aoi: ee.Geometry for filtering
        start_date: Start date string (YYYY-MM-DD)
        end_date: End date string (YYYY-MM-DD)
        max_cloud: Maximum cloud cover percentage

    Returns:
        ee.ImageCollection
    """
    # Collection IDs for Landsat Collection 2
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
        .filter(ee.Filter.lt('CLOUD_COVER', max_cloud)) \
        .map(mask_landsat_clouds)

    return collection


def get_sentinel2_collection(aoi, start_date, end_date, max_cloud=20):
    """
    Get Sentinel-2 Surface Reflectance collection filtered by parameters.

    Args:
        aoi: ee.Geometry for filtering
        start_date: Start date string (YYYY-MM-DD)
        end_date: End date string (YYYY-MM-DD)
        max_cloud: Maximum cloud cover percentage

    Returns:
        ee.ImageCollection
    """
    collection = ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED') \
        .filterBounds(aoi) \
        .filterDate(start_date, end_date) \
        .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', max_cloud)) \
        .map(mask_sentinel2_clouds)

    return collection


def create_median_composite(collection):
    """
    Create median composite from image collection.

    Median compositing helps reduce cloud contamination effects.

    Args:
        collection: ee.ImageCollection

    Returns:
        ee.Image median composite
    """
    return collection.median()

# =============================================================================
# SHORELINE EXTRACTION FUNCTIONS
# =============================================================================

def extract_shoreline_raster(water_mask):
    """
    Extract shoreline as raster (edge detection) from binary water mask.

    Args:
        water_mask: ee.Image binary water mask

    Returns:
        ee.Image with shoreline edges
    """
    # Detect edges using Canny edge detector
    edges = ee.Algorithms.CannyEdgeDetector(
        image=water_mask.toFloat(),
        threshold=0.5,
        sigma=1
    )
    return edges.selfMask().rename('shoreline')


def extract_shoreline_vector(water_mask, aoi, scale=30):
    """
    Extract shoreline as vector features from binary water mask.

    Extracts water polygons and converts boundaries to line features.

    Args:
        water_mask: ee.Image binary water mask
        aoi: ee.Geometry for analysis area
        scale: Scale in meters for vectorization

    Returns:
        ee.FeatureCollection of shoreline features (polygon boundaries)
    """
    # Convert water mask to integer and extract as polygons
    water_int = water_mask.toInt().selfMask()

    water_polygons = water_int.reduceToVectors(
        geometry=aoi,
        scale=scale,
        geometryType='polygon',
        eightConnected=True,
        labelProperty='water',
        maxPixels=1e13,
        bestEffort=True
    )

    # Convert polygon boundaries to line features (shorelines)
    def polygon_to_line(feature):
        return feature.setGeometry(feature.geometry().dissolve().bounds())

    shoreline = water_polygons.map(polygon_to_line)

    return shoreline


def extract_water_polygon(water_mask, aoi, scale=30):
    """
    Extract water body as polygon features from binary water mask.

    Args:
        water_mask: ee.Image binary water mask
        aoi: ee.Geometry for analysis area
        scale: Scale in meters for vectorization

    Returns:
        ee.FeatureCollection of water polygon features
    """
    # Convert to integer (required for reduceToVectors)
    water_int = water_mask.toInt().selfMask()

    water_vectors = water_int.reduceToVectors(
        geometry=aoi,
        scale=scale,
        geometryType='polygon',
        eightConnected=True,
        labelProperty='water',
        maxPixels=1e13,
        bestEffort=True
    )

    return water_vectors

# =============================================================================
# CHANGE DETECTION FUNCTIONS
# =============================================================================

def calculate_shoreline_change(water_mask_early, water_mask_late):
    """
    Calculate shoreline change between two epochs.

    Returns:
        ee.Image with change classification:
        - 1: Accretion (was water, now land)
        - 0: No change
        - -1: Erosion (was land, now water)

    Args:
        water_mask_early: ee.Image binary water mask for earlier epoch
        water_mask_late: ee.Image binary water mask for later epoch

    Returns:
        ee.Image with change values
    """
    # Calculate difference: early - late
    # If early=1 (water) and late=0 (land): 1-0=1 (accretion - land gained)
    # If early=0 (land) and late=1 (water): 0-1=-1 (erosion - land lost)
    # If same: 0 (no change)

    change = water_mask_early.subtract(water_mask_late).rename('change')

    return change


def calculate_area_change(change_image, aoi, scale=30):
    """
    Calculate area of erosion and accretion.

    Args:
        change_image: ee.Image with change values (-1, 0, 1)
        aoi: ee.Geometry for analysis area
        scale: Scale in meters

    Returns:
        Dictionary with erosion and accretion areas in square meters
    """
    # Erosion area (change = -1)
    erosion_mask = change_image.eq(-1)
    erosion_area = erosion_mask.multiply(ee.Image.pixelArea()).reduceRegion(
        reducer=ee.Reducer.sum(),
        geometry=aoi,
        scale=scale,
        maxPixels=1e13,
        bestEffort=True
    )

    # Accretion area (change = 1)
    accretion_mask = change_image.eq(1)
    accretion_area = accretion_mask.multiply(ee.Image.pixelArea()).reduceRegion(
        reducer=ee.Reducer.sum(),
        geometry=aoi,
        scale=scale,
        maxPixels=1e13,
        bestEffort=True
    )

    return {
        'erosion_m2': erosion_area,
        'accretion_m2': accretion_area
    }


def create_transects(baseline, aoi, spacing=500, length=2000):
    """
    Create transect lines perpendicular to a baseline for shoreline analysis.

    Note: This is a simplified implementation. For full DSAS-style analysis,
    consider using external tools or more complex GEE implementations.

    Args:
        baseline: ee.FeatureCollection representing baseline
        aoi: ee.Geometry for clipping
        spacing: Spacing between transects in meters
        length: Length of each transect in meters

    Returns:
        ee.FeatureCollection of transect lines
    """
    # Create a grid of points along the baseline
    # This is a simplified approach - actual DSAS uses more sophisticated methods

    # Buffer the baseline and create sample points
    baseline_geom = baseline.geometry()

    # Create sample points along the baseline
    coords = baseline_geom.coordinates()

    # For simplicity, create transects at regular intervals
    # In practice, you'd want to compute perpendicular lines
    transects = baseline.map(lambda f: f.buffer(length))

    return transects

# =============================================================================
# PROCESSING PIPELINE
# =============================================================================

def process_epoch(epoch, aoi, use_mndwi=False, use_dynamic_threshold=True):
    """
    Process a single epoch to extract water mask and shoreline.

    Args:
        epoch: Year to process
        aoi: ee.Geometry for analysis
        use_mndwi: Use MNDWI instead of NDWI
        use_dynamic_threshold: Use Otsu thresholding

    Returns:
        Dictionary with water_mask, ndwi/mndwi image, and shoreline
    """
    print(f"\nProcessing epoch: {epoch}")

    # Get date range and sensor for this epoch
    date_range = EPOCH_DATE_RANGES.get(epoch)
    if not date_range:
        raise ValueError(f"No date range defined for epoch {epoch}")

    sensor = SENSOR_BY_EPOCH.get(epoch)
    if not sensor:
        raise ValueError(f"No sensor defined for epoch {epoch}")

    start_date, end_date = date_range
    print(f"  Sensor: {sensor}")
    print(f"  Date range: {start_date} to {end_date}")

    # Get image collection based on sensor
    if sensor == 'SENTINEL_2':
        collection = get_sentinel2_collection(aoi, start_date, end_date, MAX_CLOUD_COVER)
        bands = get_sentinel2_bands()
        scale = 10  # Sentinel-2 resolution
    else:
        collection = get_landsat_collection(sensor, aoi, start_date, end_date, MAX_CLOUD_COVER)
        bands = get_landsat_bands(sensor)
        scale = 30  # Landsat resolution

    # Get image count
    count = collection.size()
    print(f"  Images found: {count.getInfo()}")

    # Create median composite
    composite = create_median_composite(collection)

    # Calculate water index
    if use_mndwi:
        water_index = calculate_mndwi(composite, bands['green'], bands['swir'])
        print("  Using MNDWI for turbid water")
    else:
        water_index = calculate_ndwi(composite, bands['green'], bands['nir'])
        print("  Using NDWI")

    # Classify water
    water_mask = classify_water(
        water_index,
        NDWI_THRESHOLD,
        aoi,
        use_dynamic_threshold,
        scale
    )

    # Extract shoreline (raster for visualization, vector for export)
    shoreline_raster = extract_shoreline_raster(water_mask)
    shoreline_vector = extract_shoreline_vector(water_mask, aoi, scale)

    # Extract water polygons
    water_polygons = extract_water_polygon(water_mask, aoi, scale)

    return {
        'epoch': epoch,
        'sensor': sensor,
        'scale': scale,
        'composite': composite,
        'water_index': water_index,
        'water_mask': water_mask,
        'shoreline_raster': shoreline_raster,
        'shoreline_vector': shoreline_vector,
        'water_polygons': water_polygons
    }


def run_multi_epoch_analysis(epochs, aoi, use_mndwi=False, use_dynamic_threshold=True):
    """
    Run analysis across multiple epochs and calculate changes.

    Args:
        epochs: List of years to analyze
        aoi: ee.Geometry for analysis
        use_mndwi: Use MNDWI instead of NDWI
        use_dynamic_threshold: Use Otsu thresholding

    Returns:
        Dictionary with epoch results and change analysis
    """
    results = {}

    # Process each epoch
    for epoch in epochs:
        try:
            results[epoch] = process_epoch(epoch, aoi, use_mndwi, use_dynamic_threshold)
        except Exception as e:
            print(f"  Error processing epoch {epoch}: {str(e)}")
            continue

    # Calculate changes between consecutive epochs
    changes = {}
    sorted_epochs = sorted(results.keys())

    for i in range(len(sorted_epochs) - 1):
        early_epoch = sorted_epochs[i]
        late_epoch = sorted_epochs[i + 1]

        print(f"\nCalculating change: {early_epoch} to {late_epoch}")

        early_mask = results[early_epoch]['water_mask']
        late_mask = results[late_epoch]['water_mask']

        change_image = calculate_shoreline_change(early_mask, late_mask)
        area_change = calculate_area_change(change_image, aoi)

        change_key = f"{early_epoch}_{late_epoch}"
        changes[change_key] = {
            'early_epoch': early_epoch,
            'late_epoch': late_epoch,
            'change_image': change_image,
            'area_change': area_change
        }

    # Calculate total change (first to last epoch)
    if len(sorted_epochs) >= 2:
        first_epoch = sorted_epochs[0]
        last_epoch = sorted_epochs[-1]

        print(f"\nCalculating total change: {first_epoch} to {last_epoch}")

        total_change = calculate_shoreline_change(
            results[first_epoch]['water_mask'],
            results[last_epoch]['water_mask']
        )
        total_area = calculate_area_change(total_change, aoi)

        changes['total'] = {
            'early_epoch': first_epoch,
            'late_epoch': last_epoch,
            'change_image': total_change,
            'area_change': total_area
        }

    return {
        'epochs': results,
        'changes': changes
    }

# =============================================================================
# EXPORT FUNCTIONS
# =============================================================================

def export_shoreline_to_drive(shoreline, epoch, folder, description=None):
    """
    Export shoreline vectors to Google Drive as GeoJSON.

    Args:
        shoreline: ee.FeatureCollection
        epoch: Year for naming
        folder: Google Drive folder
        description: Optional description
    """
    if description is None:
        description = f"shoreline_{epoch}"

    task = ee.batch.Export.table.toDrive(
        collection=shoreline,
        description=description,
        folder=folder,
        fileNamePrefix=f"shoreline_{epoch}",
        fileFormat='GeoJSON'
    )
    task.start()
    print(f"  Export started: {description}")
    return task


def export_water_mask_to_drive(water_mask, aoi, epoch, folder, scale=30, description=None):
    """
    Export water mask raster to Google Drive.

    Args:
        water_mask: ee.Image binary water mask
        aoi: ee.Geometry for export region
        epoch: Year for naming
        folder: Google Drive folder
        scale: Export scale in meters
        description: Optional description
    """
    if description is None:
        description = f"water_mask_{epoch}"

    task = ee.batch.Export.image.toDrive(
        image=water_mask.toByte(),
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


def export_change_to_drive(change_image, aoi, early_epoch, late_epoch, folder, scale=30):
    """
    Export change raster to Google Drive.

    Args:
        change_image: ee.Image with change values
        aoi: ee.Geometry for export region
        early_epoch: Early year
        late_epoch: Late year
        folder: Google Drive folder
        scale: Export scale in meters
    """
    description = f"change_{early_epoch}_{late_epoch}"

    task = ee.batch.Export.image.toDrive(
        image=change_image.toInt8(),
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


def export_all_results(analysis_results, aoi, folder):
    """
    Export all analysis results to Google Drive.

    Args:
        analysis_results: Dictionary from run_multi_epoch_analysis
        aoi: ee.Geometry for exports
        folder: Google Drive folder
    """
    print("\n" + "="*60)
    print("EXPORTING RESULTS TO GOOGLE DRIVE")
    print("="*60)

    tasks = []

    # Export shorelines and water masks for each epoch
    for epoch, data in analysis_results['epochs'].items():
        print(f"\nExporting epoch {epoch}...")

        # Export shoreline vector
        task = export_shoreline_to_drive(
            data['shoreline_vector'],
            epoch,
            folder
        )
        tasks.append(task)

        # Export water mask
        task = export_water_mask_to_drive(
            data['water_mask'],
            aoi,
            epoch,
            folder,
            data['scale']
        )
        tasks.append(task)

    # Export change rasters
    for change_key, change_data in analysis_results['changes'].items():
        print(f"\nExporting change {change_key}...")

        task = export_change_to_drive(
            change_data['change_image'],
            aoi,
            change_data['early_epoch'],
            change_data['late_epoch'],
            folder
        )
        tasks.append(task)

    print(f"\nTotal export tasks started: {len(tasks)}")
    print(f"Check your Google Drive folder: {folder}")

    return tasks

# =============================================================================
# VISUALIZATION FUNCTIONS
# =============================================================================

def create_interactive_map(analysis_results, aoi):
    """
    Create an interactive map with all analysis layers.

    Args:
        analysis_results: Dictionary from run_multi_epoch_analysis
        aoi: ee.Geometry for centering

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

    # Color palettes for different epochs
    epoch_colors = {
        1990: '#1f77b4',  # blue
        1995: '#ff7f0e',  # orange
        2000: '#2ca02c',  # green
        2005: '#d62728',  # red
        2010: '#9467bd',  # purple
        2015: '#8c564b',  # brown
        2020: '#e377c2',  # pink
        2024: '#7f7f7f',  # gray
    }

    # Add water masks for each epoch
    print("\nAdding water mask layers...")
    for epoch, data in analysis_results['epochs'].items():
        color = epoch_colors.get(epoch, 'blue')
        Map.addLayer(
            data['water_mask'].selfMask(),
            {'palette': [color]},
            f'Water Mask {epoch}',
            False
        )

        # Add NDWI/MNDWI layer
        Map.addLayer(
            data['water_index'],
            VIS_PARAMS_NDWI,
            f'Water Index {epoch}',
            False
        )

    # Add shoreline layers (using raster edges for visualization)
    print("Adding shoreline layers...")
    for epoch, data in analysis_results['epochs'].items():
        color = epoch_colors.get(epoch, 'blue')
        Map.addLayer(
            data['shoreline_raster'],
            {'palette': [color], 'min': 0, 'max': 1},
            f'Shoreline {epoch}',
            False
        )

    # Add change layers
    print("Adding change detection layers...")
    for change_key, change_data in analysis_results['changes'].items():
        Map.addLayer(
            change_data['change_image'],
            VIS_PARAMS_CHANGE,
            f'Change {change_key}',
            change_key == 'total'  # Show total change by default
        )

    # Add legend
    Map.add_legend(
        title='Shoreline Change',
        legend_dict={
            'Erosion (Land Lost)': '#ff0000',
            'No Change': '#ffffff',
            'Accretion (Land Gained)': '#00ff00'
        }
    )

    return Map


def print_analysis_summary(analysis_results):
    """
    Print a summary of the analysis results.

    Args:
        analysis_results: Dictionary from run_multi_epoch_analysis
    """
    print("\n" + "="*60)
    print("ANALYSIS SUMMARY")
    print("="*60)

    print("\nEpochs Analyzed:")
    for epoch in sorted(analysis_results['epochs'].keys()):
        data = analysis_results['epochs'][epoch]
        print(f"  - {epoch} ({data['sensor']})")

    print("\nChange Analysis Results:")
    for change_key, change_data in analysis_results['changes'].items():
        early = change_data['early_epoch']
        late = change_data['late_epoch']

        # Get area values (these are server-side computations)
        try:
            erosion = change_data['area_change']['erosion_m2'].getInfo()
            accretion = change_data['area_change']['accretion_m2'].getInfo()

            # Extract numeric values
            erosion_val = list(erosion.values())[0] if erosion else 0
            accretion_val = list(accretion.values())[0] if accretion else 0

            # Convert to square kilometers
            erosion_km2 = erosion_val / 1e6 if erosion_val else 0
            accretion_km2 = accretion_val / 1e6 if accretion_val else 0
            net_change = accretion_km2 - erosion_km2

            print(f"\n  {early} to {late}:")
            print(f"    Erosion:   {erosion_km2:.2f} km² (land lost to water)")
            print(f"    Accretion: {accretion_km2:.2f} km² (land gained from water)")
            print(f"    Net:       {net_change:+.2f} km² ({'accretion' if net_change > 0 else 'erosion'})")
        except Exception as e:
            print(f"\n  {early} to {late}: Unable to compute areas ({str(e)})")

    print("\n" + "="*60)

# =============================================================================
# MAIN EXECUTION
# =============================================================================

def main(export_results=True, show_map=True):
    """
    Main function to run the complete shoreline change analysis.

    Args:
        export_results: Whether to export results to Google Drive
        show_map: Whether to create and return interactive map

    Returns:
        Dictionary with analysis results and map (if requested)
    """
    print("="*60)
    print("SHORELINE CHANGE DETECTION ANALYSIS")
    print("Damietta, Egypt - Multi-Hazard Assessment")
    print("="*60)

    # GEE authentication handled by Gee_auth module import
    print("✓ Google Earth Engine initialized (project: knight-484710)")

    # Create AOI geometry
    aoi = ee.Geometry.Polygon([AOI_COORDINATES])
    print(f"\nArea of Interest: Damietta region near Lake Manzala, Egypt")

    # Run multi-epoch analysis
    print(f"\nAnalyzing {len(EPOCHS)} epochs: {EPOCHS}")
    print(f"Using {'MNDWI' if USE_MNDWI else 'NDWI'} for water detection")
    print(f"Dynamic thresholding: {'Enabled' if USE_DYNAMIC_THRESHOLD else 'Disabled'}")

    analysis_results = run_multi_epoch_analysis(
        EPOCHS,
        aoi,
        USE_MNDWI,
        USE_DYNAMIC_THRESHOLD
    )

    # Print summary
    print_analysis_summary(analysis_results)

    # Export results
    if export_results:
        export_all_results(analysis_results, aoi, EXPORT_FOLDER)

    # Create interactive map
    Map = None
    if show_map:
        Map = create_interactive_map(analysis_results, aoi)
        print("\nInteractive map created. Display with Map.show() or Map.to_html()")

    return {
        'analysis': analysis_results,
        'aoi': aoi,
        'map': Map
    }


# =============================================================================
# SCRIPT ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    """
    Run the shoreline change detection analysis.

    Usage:
        python shoreline_analysis.py

    Or import and run:
        from shoreline_analysis import main
        results = main()
        results['map'].show()
    """

    # Run analysis (GEE auth handled by Gee_auth module)
    results = main(
        export_results=True,
        show_map=True
    )

    # Display map (in Jupyter environment)
    if results['map'] is not None:
        try:
            # For Jupyter notebooks
            results['map']
        except:
            # For standalone scripts, save as HTML
            results['map'].to_html('shoreline_analysis_map.html')
            print("\nMap saved to: shoreline_analysis_map.html")

    print("\n✓ Analysis complete!")
