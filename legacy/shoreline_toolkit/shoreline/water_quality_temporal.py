"""
Water Quality Temporal Analysis - Time Series and Trend Visualization
=====================================================================

This script focuses on temporal changes in water quality parameters,
generating time series charts and CSV exports for trend analysis.

Key Features:
- Monthly/Yearly time series for NDTI, Chlorophyll, Water Extent
- Interactive and static charts
- CSV export for further analysis
- Trend detection and statistics

Author: Generated for Multi-Hazard Assessment Project
"""

import ee
import geemap
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime
import os

# Import GEE authentication
import Gee_auth

# =============================================================================
# CONFIGURATION
# =============================================================================

# Area of Interest (AOI) - Damietta, Egypt near Lake Manzala
AOI_COORDINATES = [
    [31.23329969802593, 31.73487798289153],
    [31.16901585075926, 31.35694823889927],
    [32.57440047248624, 31.07184299687893],
    [32.71324438469522, 31.42652799895258],
    [31.23329969802593, 31.73487798289153]
]

# Sample points for detailed temporal analysis (Lon, Lat)
SAMPLE_POINTS = {
    'Lake_Manzala_Center': [32.0, 31.4],
    'Damietta_Coast': [31.8, 31.5],
    'Nile_Delta_Outlet': [31.5, 31.45],
    'Eastern_Lagoon': [32.3, 31.25],
}

# Time period
START_YEAR = 2017  # Sentinel-2 availability
END_YEAR = 2024

# Thresholds
MAX_CLOUD_COVER = 20
NDWI_WATER_THRESHOLD = 0.3

# Output directories
OUTPUT_DIR = 'outputs/temporal_analysis'
EXPORT_FOLDER = 'Water_Quality_Temporal'

# =============================================================================
# CLOUD MASKING FUNCTIONS
# =============================================================================

def mask_s2_clouds(image):
    """Mask clouds in Sentinel-2 using SCL band."""
    scl = image.select('SCL')
    clear_mask = scl.eq(4).Or(scl.eq(5)).Or(scl.eq(6))
    return image.updateMask(clear_mask)


def mask_landsat_clouds(image):
    """Mask clouds in Landsat using QA_PIXEL."""
    qa = image.select('QA_PIXEL')
    mask = qa.bitwiseAnd(1 << 3).eq(0).And(
        qa.bitwiseAnd(1 << 4).eq(0)
    )
    return image.updateMask(mask)

# =============================================================================
# WATER QUALITY INDEX FUNCTIONS
# =============================================================================

def add_water_quality_bands_s2(image):
    """
    Add water quality bands to Sentinel-2 image.

    Adds: NDWI, NDTI, CHL_proxy, water_mask
    """
    # NDWI for water detection
    ndwi = image.normalizedDifference(['B3', 'B8']).rename('NDWI')

    # Water mask
    water_mask = ndwi.gt(NDWI_WATER_THRESHOLD).rename('water_mask')

    # NDTI (Turbidity) - only on water pixels
    ndti = image.normalizedDifference(['B4', 'B3']).rename('NDTI')
    ndti = ndti.updateMask(water_mask)

    # Chlorophyll proxy (B5/B4) - only on water pixels
    chl = image.select('B5').divide(image.select('B4').add(0.0001)).rename('CHL_proxy')
    chl = chl.updateMask(water_mask)

    # Add date as band for tracking
    date = ee.Date(image.get('system:time_start'))

    return image.addBands([ndwi, ndti, chl, water_mask]).set({
        'date': date.format('YYYY-MM-dd'),
        'year': date.get('year'),
        'month': date.get('month')
    })


def add_water_quality_bands_landsat(image, sensor='LANDSAT_8'):
    """Add water quality bands to Landsat image."""
    if sensor in ['LANDSAT_5', 'LANDSAT_7']:
        green, red, nir = 'SR_B2', 'SR_B3', 'SR_B4'
    else:
        green, red, nir = 'SR_B3', 'SR_B4', 'SR_B5'

    ndwi = image.normalizedDifference([green, nir]).rename('NDWI')
    water_mask = ndwi.gt(NDWI_WATER_THRESHOLD).rename('water_mask')
    ndti = image.normalizedDifference([red, green]).updateMask(water_mask).rename('NDTI')

    # Simple chlorophyll proxy for Landsat
    chl = image.select(green).divide(image.select('SR_B2' if sensor in ['LANDSAT_5', 'LANDSAT_7'] else 'SR_B2').add(0.0001))
    chl = chl.updateMask(water_mask).rename('CHL_proxy')

    date = ee.Date(image.get('system:time_start'))

    return image.addBands([ndwi, ndti, chl, water_mask]).set({
        'date': date.format('YYYY-MM-dd'),
        'year': date.get('year'),
        'month': date.get('month')
    })

# =============================================================================
# TIME SERIES EXTRACTION FUNCTIONS
# =============================================================================

def extract_monthly_time_series(aoi, start_year, end_year):
    """
    Extract monthly time series of water quality parameters.

    Returns:
        ee.FeatureCollection with monthly statistics
    """
    print("Extracting monthly time series...")

    # Build list of year-month pairs as dictionaries
    year_month_list = []
    for year in range(start_year, end_year + 1):
        for month in range(1, 13):
            year_month_list.append({'year': year, 'month': month})

    def compute_monthly_stats(ym_dict):
        ym_dict = ee.Dictionary(ym_dict)
        year = ee.Number(ym_dict.get('year'))
        month = ee.Number(ym_dict.get('month'))

        start_date = ee.Date.fromYMD(year, month, 1)
        end_date = start_date.advance(1, 'month')

        # Get Sentinel-2 collection for this month
        collection = ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED') \
            .filterBounds(aoi) \
            .filterDate(start_date, end_date) \
            .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', MAX_CLOUD_COVER)) \
            .map(mask_s2_clouds) \
            .map(add_water_quality_bands_s2)

        # Compute monthly composite
        composite = collection.median()

        # Calculate NDTI statistics
        ndti_stats = composite.select('NDTI').reduceRegion(
            reducer=ee.Reducer.mean().combine(ee.Reducer.stdDev(), '', True),
            geometry=aoi,
            scale=100,  # Coarser scale for faster processing
            maxPixels=1e10,
            bestEffort=True
        )

        # Calculate CHL statistics
        chl_stats = composite.select('CHL_proxy').reduceRegion(
            reducer=ee.Reducer.mean().combine(ee.Reducer.stdDev(), '', True),
            geometry=aoi,
            scale=100,
            maxPixels=1e10,
            bestEffort=True
        )

        # Water extent
        water_area = composite.select('water_mask').multiply(ee.Image.pixelArea()).reduceRegion(
            reducer=ee.Reducer.sum(),
            geometry=aoi,
            scale=100,
            maxPixels=1e10,
            bestEffort=True
        )

        return ee.Feature(None, {
            'year': year,
            'month': month,
            'date': start_date.format('YYYY-MM-dd'),
            'image_count': collection.size(),
            'ndti_mean': ndti_stats.get('NDTI_mean'),
            'ndti_std': ndti_stats.get('NDTI_stdDev'),
            'chl_mean': chl_stats.get('CHL_proxy_mean'),
            'chl_std': chl_stats.get('CHL_proxy_stdDev'),
            'water_area_m2': water_area.get('water_mask'),
        })

    # Convert to ee.List
    year_months_ee = ee.List(year_month_list)

    # Compute statistics for each month
    monthly_stats = ee.FeatureCollection(year_months_ee.map(compute_monthly_stats))

    return monthly_stats


def extract_yearly_time_series(aoi, start_year, end_year):
    """
    Extract yearly time series of water quality parameters.

    Returns:
        ee.FeatureCollection with yearly statistics
    """
    print("Extracting yearly time series...")

    # Build list of years as dictionaries
    years_list = [{'year': y} for y in range(start_year, end_year + 1)]

    def compute_yearly_stats(year_dict):
        year_dict = ee.Dictionary(year_dict)
        year = ee.Number(year_dict.get('year'))

        start_date = ee.Date.fromYMD(year, 1, 1)
        end_date = ee.Date.fromYMD(year, 12, 31)

        # Get Sentinel-2 collection for this year
        collection = ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED') \
            .filterBounds(aoi) \
            .filterDate(start_date, end_date) \
            .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', MAX_CLOUD_COVER)) \
            .map(mask_s2_clouds) \
            .map(add_water_quality_bands_s2)

        # Compute yearly composite
        composite = collection.median()

        # Calculate statistics with coarser scale
        ndti_stats = composite.select('NDTI').reduceRegion(
            reducer=ee.Reducer.mean().combine(ee.Reducer.stdDev(), '', True),
            geometry=aoi, scale=100, maxPixels=1e10, bestEffort=True
        )

        chl_stats = composite.select('CHL_proxy').reduceRegion(
            reducer=ee.Reducer.mean().combine(ee.Reducer.stdDev(), '', True),
            geometry=aoi, scale=100, maxPixels=1e10, bestEffort=True
        )

        # Water extent
        water_area = composite.select('water_mask').multiply(ee.Image.pixelArea()).reduceRegion(
            reducer=ee.Reducer.sum(),
            geometry=aoi, scale=100, maxPixels=1e10, bestEffort=True
        )

        return ee.Feature(None, {
            'year': year,
            'date': start_date.format('YYYY'),
            'image_count': collection.size(),
            'ndti_mean': ndti_stats.get('NDTI_mean'),
            'ndti_std': ndti_stats.get('NDTI_stdDev'),
            'chl_mean': chl_stats.get('CHL_proxy_mean'),
            'chl_std': chl_stats.get('CHL_proxy_stdDev'),
            'water_area_km2': ee.Number(water_area.get('water_mask')).divide(1e6),
        })

    years_ee = ee.List(years_list)
    yearly_stats = ee.FeatureCollection(years_ee.map(compute_yearly_stats))

    return yearly_stats


def extract_point_time_series(point, point_name, start_year, end_year):
    """
    Extract time series for a specific point location.

    Args:
        point: ee.Geometry.Point
        point_name: Name for the point
        start_year, end_year: Time range

    Returns:
        ee.FeatureCollection with point time series
    """
    print(f"Extracting time series for {point_name}...")

    # Buffer the point slightly for more stable readings
    buffered = point.buffer(100)  # 100m buffer

    def extract_image_values(image):
        # Get water quality values at the point
        values = image.reduceRegion(
            reducer=ee.Reducer.mean(),
            geometry=buffered,
            scale=10,
            maxPixels=1e9
        )

        return ee.Feature(point, {
            'point_name': point_name,
            'date': image.date().format('YYYY-MM-dd'),
            'year': image.date().get('year'),
            'month': image.date().get('month'),
            'ndwi': values.get('NDWI'),
            'ndti': values.get('NDTI'),
            'chl_proxy': values.get('CHL_proxy'),
            'is_water': values.get('water_mask')
        })

    # Get all Sentinel-2 images for the point
    collection = ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED') \
        .filterBounds(point) \
        .filterDate(f'{start_year}-01-01', f'{end_year}-12-31') \
        .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', MAX_CLOUD_COVER)) \
        .map(mask_s2_clouds) \
        .map(add_water_quality_bands_s2)

    point_series = collection.map(extract_image_values)

    return ee.FeatureCollection(point_series)

# =============================================================================
# DATA CONVERSION AND EXPORT
# =============================================================================

def fc_to_dataframe(fc, max_features=10000):
    """
    Convert ee.FeatureCollection to pandas DataFrame.

    Args:
        fc: ee.FeatureCollection
        max_features: Maximum number of features to retrieve

    Returns:
        pandas DataFrame
    """
    # Get feature collection as list
    features = fc.limit(max_features).getInfo()['features']

    # Extract properties
    data = [f['properties'] for f in features]

    return pd.DataFrame(data)


def extract_yearly_stats_direct(aoi, start_year, end_year):
    """
    Extract yearly statistics directly (avoiding aggregation limits).
    Processes one year at a time.

    Returns:
        pandas DataFrame with yearly statistics
    """
    print("Extracting yearly statistics (direct method)...")

    all_data = []

    for year in range(start_year, end_year + 1):
        print(f"  Processing {year}...", end=" ")

        try:
            start_date = f'{year}-01-01'
            end_date = f'{year}-12-31'

            # Get Sentinel-2 collection for this year
            collection = ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED') \
                .filterBounds(aoi) \
                .filterDate(start_date, end_date) \
                .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', MAX_CLOUD_COVER)) \
                .map(mask_s2_clouds) \
                .map(add_water_quality_bands_s2)

            count = collection.size().getInfo()

            if count == 0:
                print(f"no images")
                continue

            # Compute yearly composite
            composite = collection.median()

            # Calculate statistics
            ndti_stats = composite.select('NDTI').reduceRegion(
                reducer=ee.Reducer.mean().combine(ee.Reducer.stdDev(), '', True),
                geometry=aoi, scale=100, maxPixels=1e10, bestEffort=True
            ).getInfo()

            chl_stats = composite.select('CHL_proxy').reduceRegion(
                reducer=ee.Reducer.mean().combine(ee.Reducer.stdDev(), '', True),
                geometry=aoi, scale=100, maxPixels=1e10, bestEffort=True
            ).getInfo()

            water_area = composite.select('water_mask').multiply(ee.Image.pixelArea()).reduceRegion(
                reducer=ee.Reducer.sum(),
                geometry=aoi, scale=100, maxPixels=1e10, bestEffort=True
            ).getInfo()

            all_data.append({
                'year': year,
                'image_count': count,
                'ndti_mean': ndti_stats.get('NDTI_mean'),
                'ndti_std': ndti_stats.get('NDTI_stdDev'),
                'chl_mean': chl_stats.get('CHL_proxy_mean'),
                'chl_std': chl_stats.get('CHL_proxy_stdDev'),
                'water_area_km2': water_area.get('water_mask', 0) / 1e6 if water_area.get('water_mask') else None
            })

            print(f"{count} images, NDTI={ndti_stats.get('NDTI_mean', 'N/A'):.3f}" if ndti_stats.get('NDTI_mean') else f"{count} images")

        except Exception as e:
            print(f"error: {e}")

    return pd.DataFrame(all_data)


def extract_monthly_stats_direct(aoi, year):
    """
    Extract monthly statistics for a single year (avoiding aggregation limits).

    Returns:
        pandas DataFrame with monthly statistics for that year
    """
    all_data = []

    for month in range(1, 13):
        try:
            start_date = ee.Date.fromYMD(year, month, 1)
            end_date = start_date.advance(1, 'month')

            collection = ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED') \
                .filterBounds(aoi) \
                .filterDate(start_date, end_date) \
                .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', MAX_CLOUD_COVER)) \
                .map(mask_s2_clouds) \
                .map(add_water_quality_bands_s2)

            count = collection.size().getInfo()

            if count == 0:
                continue

            composite = collection.median()

            ndti_stats = composite.select('NDTI').reduceRegion(
                reducer=ee.Reducer.mean().combine(ee.Reducer.stdDev(), '', True),
                geometry=aoi, scale=100, maxPixels=1e10, bestEffort=True
            ).getInfo()

            chl_stats = composite.select('CHL_proxy').reduceRegion(
                reducer=ee.Reducer.mean().combine(ee.Reducer.stdDev(), '', True),
                geometry=aoi, scale=100, maxPixels=1e10, bestEffort=True
            ).getInfo()

            water_area = composite.select('water_mask').multiply(ee.Image.pixelArea()).reduceRegion(
                reducer=ee.Reducer.sum(),
                geometry=aoi, scale=100, maxPixels=1e10, bestEffort=True
            ).getInfo()

            all_data.append({
                'year': year,
                'month': month,
                'date': f'{year}-{month:02d}-01',
                'image_count': count,
                'ndti_mean': ndti_stats.get('NDTI_mean'),
                'ndti_std': ndti_stats.get('NDTI_stdDev'),
                'chl_mean': chl_stats.get('CHL_proxy_mean'),
                'chl_std': chl_stats.get('CHL_proxy_stdDev'),
                'water_area_m2': water_area.get('water_mask', 0) if water_area.get('water_mask') else None
            })

        except Exception as e:
            pass  # Skip months with errors

    return pd.DataFrame(all_data)


def export_time_series_csv(fc, filename, folder):
    """Export time series to CSV via Google Drive."""
    task = ee.batch.Export.table.toDrive(
        collection=fc,
        description=filename,
        folder=folder,
        fileNamePrefix=filename,
        fileFormat='CSV'
    )
    task.start()
    print(f"  Export started: {filename}.csv")
    return task

# =============================================================================
# VISUALIZATION FUNCTIONS
# =============================================================================

def plot_time_series(df, output_path=None):
    """
    Create comprehensive time series plots.

    Args:
        df: pandas DataFrame with time series data
        output_path: Path to save figure (optional)
    """
    # Convert date column
    if 'date' in df.columns:
        df['date'] = pd.to_datetime(df['date'])

    # Create figure with subplots
    fig, axes = plt.subplots(3, 1, figsize=(14, 12), sharex=True)
    fig.suptitle('Water Quality Temporal Analysis - Damietta, Egypt', fontsize=14, fontweight='bold')

    # Plot 1: NDTI (Turbidity)
    ax1 = axes[0]
    if 'ndti_mean' in df.columns:
        ax1.plot(df['date'], df['ndti_mean'], 'b-', linewidth=1.5, label='Mean NDTI')
        if 'ndti_std' in df.columns:
            ax1.fill_between(df['date'],
                           df['ndti_mean'] - df['ndti_std'],
                           df['ndti_mean'] + df['ndti_std'],
                           alpha=0.3, color='blue', label='±1 Std Dev')
    ax1.set_ylabel('NDTI (Turbidity)', fontsize=11)
    ax1.set_title('Turbidity Index Over Time', fontsize=12)
    ax1.legend(loc='upper right')
    ax1.grid(True, alpha=0.3)
    ax1.axhline(y=0, color='gray', linestyle='--', alpha=0.5)

    # Plot 2: Chlorophyll Proxy
    ax2 = axes[1]
    if 'chl_mean' in df.columns:
        ax2.plot(df['date'], df['chl_mean'], 'g-', linewidth=1.5, label='Mean CHL Proxy')
        if 'chl_std' in df.columns:
            ax2.fill_between(df['date'],
                           df['chl_mean'] - df['chl_std'],
                           df['chl_mean'] + df['chl_std'],
                           alpha=0.3, color='green', label='±1 Std Dev')
    ax2.set_ylabel('Chlorophyll Proxy', fontsize=11)
    ax2.set_title('Chlorophyll-a Proxy Over Time', fontsize=12)
    ax2.legend(loc='upper right')
    ax2.grid(True, alpha=0.3)

    # Plot 3: Water Extent
    ax3 = axes[2]
    if 'water_area_km2' in df.columns:
        ax3.plot(df['date'], df['water_area_km2'], 'c-', linewidth=1.5, marker='o', markersize=4)
        ax3.fill_between(df['date'], 0, df['water_area_km2'], alpha=0.3, color='cyan')
    elif 'water_area_m2' in df.columns:
        water_km2 = df['water_area_m2'] / 1e6
        ax3.plot(df['date'], water_km2, 'c-', linewidth=1.5, marker='o', markersize=4)
        ax3.fill_between(df['date'], 0, water_km2, alpha=0.3, color='cyan')
    ax3.set_ylabel('Water Area (km²)', fontsize=11)
    ax3.set_xlabel('Date', fontsize=11)
    ax3.set_title('Water Extent Over Time', fontsize=12)
    ax3.grid(True, alpha=0.3)

    # Format x-axis
    ax3.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m'))
    ax3.xaxis.set_major_locator(mdates.MonthLocator(interval=6))
    plt.xticks(rotation=45)

    plt.tight_layout()

    if output_path:
        plt.savefig(output_path, dpi=150, bbox_inches='tight')
        print(f"  Chart saved to: {output_path}")

    return fig


def plot_yearly_comparison(df, output_path=None):
    """
    Create yearly comparison bar charts.

    Args:
        df: pandas DataFrame with yearly data
        output_path: Path to save figure
    """
    fig, axes = plt.subplots(1, 3, figsize=(15, 5))
    fig.suptitle('Yearly Water Quality Comparison - Damietta, Egypt', fontsize=14, fontweight='bold')

    years = df['year'].astype(int).values

    # NDTI comparison
    ax1 = axes[0]
    colors = plt.cm.RdYlBu_r(np.linspace(0.2, 0.8, len(years)))
    bars1 = ax1.bar(years, df['ndti_mean'], color=colors, edgecolor='black', linewidth=0.5)
    if 'ndti_std' in df.columns:
        ax1.errorbar(years, df['ndti_mean'], yerr=df['ndti_std'], fmt='none', color='black', capsize=3)
    ax1.set_xlabel('Year')
    ax1.set_ylabel('Mean NDTI')
    ax1.set_title('Turbidity by Year')
    ax1.axhline(y=0, color='gray', linestyle='--', alpha=0.5)

    # Chlorophyll comparison
    ax2 = axes[1]
    colors = plt.cm.Greens(np.linspace(0.3, 0.9, len(years)))
    bars2 = ax2.bar(years, df['chl_mean'], color=colors, edgecolor='black', linewidth=0.5)
    if 'chl_std' in df.columns:
        ax2.errorbar(years, df['chl_mean'], yerr=df['chl_std'], fmt='none', color='black', capsize=3)
    ax2.set_xlabel('Year')
    ax2.set_ylabel('Mean CHL Proxy')
    ax2.set_title('Chlorophyll by Year')

    # Water extent comparison
    ax3 = axes[2]
    colors = plt.cm.Blues(np.linspace(0.3, 0.9, len(years)))
    bars3 = ax3.bar(years, df['water_area_km2'], color=colors, edgecolor='black', linewidth=0.5)
    ax3.set_xlabel('Year')
    ax3.set_ylabel('Water Area (km²)')
    ax3.set_title('Water Extent by Year')

    plt.tight_layout()

    if output_path:
        plt.savefig(output_path, dpi=150, bbox_inches='tight')
        print(f"  Chart saved to: {output_path}")

    return fig


def plot_seasonal_patterns(df, output_path=None):
    """
    Create seasonal pattern analysis plots.

    Args:
        df: pandas DataFrame with monthly data
        output_path: Path to save figure
    """
    # Group by month
    monthly_avg = df.groupby('month').agg({
        'ndti_mean': ['mean', 'std'],
        'chl_mean': ['mean', 'std'],
        'water_area_m2': 'mean'
    }).reset_index()

    monthly_avg.columns = ['month', 'ndti_avg', 'ndti_std', 'chl_avg', 'chl_std', 'water_avg']
    monthly_avg['water_avg_km2'] = monthly_avg['water_avg'] / 1e6

    months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
              'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

    fig, axes = plt.subplots(1, 3, figsize=(15, 5))
    fig.suptitle('Seasonal Patterns in Water Quality - Damietta, Egypt', fontsize=14, fontweight='bold')

    # NDTI seasonal pattern
    ax1 = axes[0]
    ax1.plot(monthly_avg['month'], monthly_avg['ndti_avg'], 'b-o', linewidth=2, markersize=8)
    ax1.fill_between(monthly_avg['month'],
                    monthly_avg['ndti_avg'] - monthly_avg['ndti_std'],
                    monthly_avg['ndti_avg'] + monthly_avg['ndti_std'],
                    alpha=0.3, color='blue')
    ax1.set_xticks(range(1, 13))
    ax1.set_xticklabels(months, rotation=45)
    ax1.set_ylabel('Mean NDTI')
    ax1.set_title('Turbidity Seasonal Pattern')
    ax1.grid(True, alpha=0.3)

    # Chlorophyll seasonal pattern
    ax2 = axes[1]
    ax2.plot(monthly_avg['month'], monthly_avg['chl_avg'], 'g-o', linewidth=2, markersize=8)
    ax2.fill_between(monthly_avg['month'],
                    monthly_avg['chl_avg'] - monthly_avg['chl_std'],
                    monthly_avg['chl_avg'] + monthly_avg['chl_std'],
                    alpha=0.3, color='green')
    ax2.set_xticks(range(1, 13))
    ax2.set_xticklabels(months, rotation=45)
    ax2.set_ylabel('Mean CHL Proxy')
    ax2.set_title('Chlorophyll Seasonal Pattern')
    ax2.grid(True, alpha=0.3)

    # Water extent seasonal pattern
    ax3 = axes[2]
    ax3.plot(monthly_avg['month'], monthly_avg['water_avg_km2'], 'c-o', linewidth=2, markersize=8)
    ax3.fill_between(monthly_avg['month'], 0, monthly_avg['water_avg_km2'], alpha=0.3, color='cyan')
    ax3.set_xticks(range(1, 13))
    ax3.set_xticklabels(months, rotation=45)
    ax3.set_ylabel('Water Area (km²)')
    ax3.set_title('Water Extent Seasonal Pattern')
    ax3.grid(True, alpha=0.3)

    plt.tight_layout()

    if output_path:
        plt.savefig(output_path, dpi=150, bbox_inches='tight')
        print(f"  Chart saved to: {output_path}")

    return fig


def plot_point_comparison(point_data_dict, output_path=None):
    """
    Compare time series across multiple sample points.

    Args:
        point_data_dict: Dictionary of {point_name: DataFrame}
        output_path: Path to save figure
    """
    fig, axes = plt.subplots(2, 1, figsize=(14, 10))
    fig.suptitle('Water Quality Comparison Across Sample Locations', fontsize=14, fontweight='bold')

    colors = plt.cm.tab10(np.linspace(0, 1, len(point_data_dict)))

    # NDTI comparison
    ax1 = axes[0]
    for (name, df), color in zip(point_data_dict.items(), colors):
        if 'date' in df.columns and 'ndti' in df.columns:
            df_clean = df.dropna(subset=['ndti'])
            if len(df_clean) > 0:
                ax1.plot(pd.to_datetime(df_clean['date']), df_clean['ndti'],
                        '-', linewidth=1, color=color, label=name, alpha=0.8)
    ax1.set_ylabel('NDTI (Turbidity)')
    ax1.set_title('Turbidity at Different Locations')
    ax1.legend(loc='upper right')
    ax1.grid(True, alpha=0.3)

    # Chlorophyll comparison
    ax2 = axes[1]
    for (name, df), color in zip(point_data_dict.items(), colors):
        if 'date' in df.columns and 'chl_proxy' in df.columns:
            df_clean = df.dropna(subset=['chl_proxy'])
            if len(df_clean) > 0:
                ax2.plot(pd.to_datetime(df_clean['date']), df_clean['chl_proxy'],
                        '-', linewidth=1, color=color, label=name, alpha=0.8)
    ax2.set_ylabel('Chlorophyll Proxy')
    ax2.set_xlabel('Date')
    ax2.set_title('Chlorophyll-a at Different Locations')
    ax2.legend(loc='upper right')
    ax2.grid(True, alpha=0.3)

    plt.tight_layout()

    if output_path:
        plt.savefig(output_path, dpi=150, bbox_inches='tight')
        print(f"  Chart saved to: {output_path}")

    return fig


def create_trend_analysis(df):
    """
    Compute trend statistics for the time series.

    Args:
        df: pandas DataFrame with time series data

    Returns:
        Dictionary with trend statistics
    """
    from scipy import stats

    trends = {}

    # Convert date to numeric for trend calculation
    if 'date' in df.columns:
        df['date_numeric'] = pd.to_datetime(df['date']).astype(int) / 1e18  # Convert to decimal years

    # NDTI trend
    if 'ndti_mean' in df.columns:
        ndti_clean = df.dropna(subset=['ndti_mean'])
        if len(ndti_clean) > 2:
            slope, intercept, r_value, p_value, std_err = stats.linregress(
                ndti_clean['date_numeric'], ndti_clean['ndti_mean']
            )
            trends['ndti'] = {
                'slope': slope,
                'r_squared': r_value**2,
                'p_value': p_value,
                'trend': 'increasing' if slope > 0 else 'decreasing',
                'significant': p_value < 0.05
            }

    # Chlorophyll trend
    if 'chl_mean' in df.columns:
        chl_clean = df.dropna(subset=['chl_mean'])
        if len(chl_clean) > 2:
            slope, intercept, r_value, p_value, std_err = stats.linregress(
                chl_clean['date_numeric'], chl_clean['chl_mean']
            )
            trends['chlorophyll'] = {
                'slope': slope,
                'r_squared': r_value**2,
                'p_value': p_value,
                'trend': 'increasing' if slope > 0 else 'decreasing',
                'significant': p_value < 0.05
            }

    # Water extent trend
    water_col = 'water_area_km2' if 'water_area_km2' in df.columns else 'water_area_m2'
    if water_col in df.columns:
        water_clean = df.dropna(subset=[water_col])
        if len(water_clean) > 2:
            slope, intercept, r_value, p_value, std_err = stats.linregress(
                water_clean['date_numeric'], water_clean[water_col]
            )
            trends['water_extent'] = {
                'slope': slope,
                'r_squared': r_value**2,
                'p_value': p_value,
                'trend': 'increasing' if slope > 0 else 'decreasing',
                'significant': p_value < 0.05
            }

    return trends

# =============================================================================
# MAIN ANALYSIS FUNCTION
# =============================================================================

def run_temporal_analysis(export_to_drive=True, create_charts=True):
    """
    Run comprehensive temporal analysis.

    Args:
        export_to_drive: Export results to Google Drive
        create_charts: Generate visualization charts

    Returns:
        Dictionary with all results
    """
    print("="*60)
    print("WATER QUALITY TEMPORAL ANALYSIS")
    print("Damietta, Egypt - Lake Manzala Region")
    print("="*60)

    # GEE initialized via Gee_auth import
    print("✓ Google Earth Engine initialized (project: knight-484710)")

    # Create AOI
    aoi = ee.Geometry.Polygon([AOI_COORDINATES])
    print(f"\nAnalysis period: {START_YEAR} to {END_YEAR}")

    results = {}
    tasks = []

    # Create output directory
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # 1. Extract yearly time series (direct method - avoids aggregation limits)
    print("\n" + "-"*40)
    print("1. YEARLY TIME SERIES")
    print("-"*40)
    try:
        yearly_df = extract_yearly_stats_direct(aoi, START_YEAR, END_YEAR)
        yearly_df.to_csv(f'{OUTPUT_DIR}/water_quality_yearly.csv', index=False)
        print(f"  Saved: {OUTPUT_DIR}/water_quality_yearly.csv")
        results['yearly'] = yearly_df
    except Exception as e:
        print(f"  Error extracting yearly data: {e}")
        results['yearly'] = None

    # 2. Extract monthly time series (direct method - year by year)
    print("\n" + "-"*40)
    print("2. MONTHLY TIME SERIES")
    print("-"*40)
    try:
        monthly_dfs = []
        for year in range(START_YEAR, END_YEAR + 1):
            print(f"  Processing {year}...")
            year_df = extract_monthly_stats_direct(aoi, year)
            if len(year_df) > 0:
                monthly_dfs.append(year_df)

        if monthly_dfs:
            monthly_df = pd.concat(monthly_dfs, ignore_index=True)
            monthly_df.to_csv(f'{OUTPUT_DIR}/water_quality_monthly.csv', index=False)
            print(f"  Saved: {OUTPUT_DIR}/water_quality_monthly.csv ({len(monthly_df)} records)")
            results['monthly'] = monthly_df
        else:
            results['monthly'] = None
    except Exception as e:
        print(f"  Error extracting monthly data: {e}")
        results['monthly'] = None

    # 3. Extract point time series
    print("\n" + "-"*40)
    print("3. SAMPLE POINT TIME SERIES")
    print("-"*40)
    point_results = {}

    for name, coords in SAMPLE_POINTS.items():
        point = ee.Geometry.Point(coords)
        point_fc = extract_point_time_series(point, name, START_YEAR, END_YEAR)

        if export_to_drive:
            task = export_time_series_csv(point_fc, f'point_series_{name}', EXPORT_FOLDER)
            tasks.append(task)

        try:
            point_df = fc_to_dataframe(point_fc)
            point_df.to_csv(f'{OUTPUT_DIR}/point_series_{name}.csv', index=False)
            point_results[name] = point_df
            print(f"  {name}: {len(point_df)} observations")
        except Exception as e:
            print(f"  Error for {name}: {e}")

    results['points'] = point_results

    # 4. Create visualizations
    if create_charts:
        print("\n" + "-"*40)
        print("4. CREATING VISUALIZATIONS")
        print("-"*40)

        # Monthly time series plot
        if results['monthly'] is not None and len(results['monthly']) > 0:
            try:
                plot_time_series(results['monthly'], f'{OUTPUT_DIR}/time_series_monthly.png')
            except Exception as e:
                print(f"  Error creating monthly chart: {e}")

        # Yearly comparison plot
        if results['yearly'] is not None and len(results['yearly']) > 0:
            try:
                plot_yearly_comparison(results['yearly'], f'{OUTPUT_DIR}/yearly_comparison.png')
            except Exception as e:
                print(f"  Error creating yearly chart: {e}")

        # Seasonal patterns
        if results['monthly'] is not None and len(results['monthly']) > 0:
            try:
                plot_seasonal_patterns(results['monthly'], f'{OUTPUT_DIR}/seasonal_patterns.png')
            except Exception as e:
                print(f"  Error creating seasonal chart: {e}")

        # Point comparison
        if len(point_results) > 0:
            try:
                plot_point_comparison(point_results, f'{OUTPUT_DIR}/point_comparison.png')
            except Exception as e:
                print(f"  Error creating point comparison chart: {e}")

    # 5. Trend analysis
    print("\n" + "-"*40)
    print("5. TREND ANALYSIS")
    print("-"*40)

    if results['monthly'] is not None:
        try:
            trends = create_trend_analysis(results['monthly'])
            results['trends'] = trends

            for param, stats in trends.items():
                sig = "SIGNIFICANT" if stats['significant'] else "not significant"
                print(f"  {param}: {stats['trend']} trend (R²={stats['r_squared']:.3f}, p={stats['p_value']:.4f}) - {sig}")
        except Exception as e:
            print(f"  Error in trend analysis: {e}")

    # Summary
    print("\n" + "="*60)
    print("ANALYSIS COMPLETE")
    print("="*60)
    print(f"\nOutput directory: {OUTPUT_DIR}/")
    print(f"Google Drive folder: {EXPORT_FOLDER}/")
    print(f"Export tasks started: {len(tasks)}")

    return results


# =============================================================================
# ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    results = run_temporal_analysis(
        export_to_drive=True,
        create_charts=True
    )

    print("\n✓ Temporal analysis complete!")
    print(f"\nCheck outputs in: {OUTPUT_DIR}/")
