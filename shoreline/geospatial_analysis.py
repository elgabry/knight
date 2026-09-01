"""
Geospatial Environmental Data Analysis Module
==============================================

A comprehensive module for analyzing environmental/geospatial measurements
from multiple monitoring locations. Designed for integration with shoreline
change detection and water quality analysis outputs.

Features:
- Data ingestion from CSV files
- Robust preprocessing and quality control
- Statistical analysis by location
- Publication-quality visualizations
- Geospatial mapping with basemaps

Author: Multi-Hazard Coastal Assessment Project
"""

import os
import warnings
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from scipy import stats
from shapely.geometry import Point

# Optional imports for enhanced mapping
try:
    import contextily as ctx
    HAS_CONTEXTILY = True
except ImportError:
    HAS_CONTEXTILY = False
    warnings.warn("contextily not installed. Basemaps will not be available.")

# Set publication-quality defaults
plt.rcParams.update({
    'figure.dpi': 150,
    'savefig.dpi': 300,
    'font.size': 10,
    'axes.titlesize': 12,
    'axes.labelsize': 11,
    'xtick.labelsize': 9,
    'ytick.labelsize': 9,
    'legend.fontsize': 9,
    'figure.figsize': (10, 6),
    'axes.grid': True,
    'grid.alpha': 0.3,
})

# Suppress warnings for cleaner output
warnings.filterwarnings('ignore', category=FutureWarning)


# =============================================================================
# CONFIGURATION
# =============================================================================

# Default monitoring locations with coordinates (Nile Delta region)
DEFAULT_LOCATIONS = {
    'Lake_Manzala_Center': {'lat': 31.25, 'lon': 32.15},
    'Damietta_Coast': {'lat': 31.52, 'lon': 31.82},
    'Eastern_Lagoon': {'lat': 31.18, 'lon': 32.35},
    'Nile_Delta_Outlet': {'lat': 31.45, 'lon': 31.45},
}

# Valid ranges for common environmental variables
VALID_RANGES = {
    'ndti': (-1.0, 1.0),       # Normalized Difference Turbidity Index
    'ndwi': (-1.0, 1.0),       # Normalized Difference Water Index
    'chl_proxy': (0.0, 1000.0), # Chlorophyll proxy (reasonable range)
    'is_water': (0.0, 1.0),    # Water fraction
    'water_area_km2': (0.0, 10000.0),  # Water area
}

# Outlier detection thresholds
OUTLIER_CONFIG = {
    'iqr_multiplier': 1.5,     # IQR method: Q1 - k*IQR, Q3 + k*IQR
    'zscore_threshold': 3.0,   # Z-score method threshold
    'mad_threshold': 3.5,      # MAD method threshold
}


# =============================================================================
# DATA INGESTION
# =============================================================================

def load_data(
    filepath: Union[str, Path],
    location_col: Optional[str] = None,
    lat_col: Optional[str] = None,
    lon_col: Optional[str] = None,
    time_col: Optional[str] = None,
    parse_dates: bool = True,
) -> pd.DataFrame:
    """
    Load environmental/geospatial data from CSV file.

    Automatically detects common column names for location, coordinates,
    and time if not specified.

    Parameters
    ----------
    filepath : str or Path
        Path to the CSV file.
    location_col : str, optional
        Column name for location/site identifier.
    lat_col : str, optional
        Column name for latitude.
    lon_col : str, optional
        Column name for longitude.
    time_col : str, optional
        Column name for time/date.
    parse_dates : bool, default True
        Whether to parse date columns.

    Returns
    -------
    pd.DataFrame
        Loaded data with standardized column names.

    Examples
    --------
    >>> df = load_data('outputs/temporal_analysis/point_series_Lake_Manzala_Center.csv')
    >>> df = load_data('data.csv', location_col='site_id', time_col='timestamp')
    """
    filepath = Path(filepath)
    if not filepath.exists():
        raise FileNotFoundError(f"File not found: {filepath}")

    # Load data
    df = pd.read_csv(filepath)
    print(f"Loaded {len(df)} records from {filepath.name}")
    print(f"Columns: {list(df.columns)}")

    # Auto-detect location column
    location_candidates = ['point_name', 'location', 'site', 'site_id', 'station', 'name']
    if location_col is None:
        for col in location_candidates:
            if col in df.columns:
                location_col = col
                break

    # Auto-detect coordinate columns
    lat_candidates = ['lat', 'latitude', 'y', 'lat_deg']
    lon_candidates = ['lon', 'longitude', 'lng', 'x', 'lon_deg']

    if lat_col is None:
        for col in lat_candidates:
            if col in df.columns:
                lat_col = col
                break

    if lon_col is None:
        for col in lon_candidates:
            if col in df.columns:
                lon_col = col
                break

    # Auto-detect time column
    time_candidates = ['date', 'datetime', 'time', 'timestamp', 'year']
    if time_col is None:
        for col in time_candidates:
            if col in df.columns:
                time_col = col
                break

    # Parse dates if requested
    if parse_dates and time_col and time_col in df.columns:
        try:
            df[time_col] = pd.to_datetime(df[time_col])
            print(f"Parsed '{time_col}' as datetime")
        except Exception:
            pass  # Keep as-is if parsing fails

    # Store metadata
    df.attrs['location_col'] = location_col
    df.attrs['lat_col'] = lat_col
    df.attrs['lon_col'] = lon_col
    df.attrs['time_col'] = time_col

    print(f"Detected columns - Location: {location_col}, Lat: {lat_col}, "
          f"Lon: {lon_col}, Time: {time_col}")

    return df


def load_multiple_point_series(
    directory: Union[str, Path],
    pattern: str = "point_series_*.csv",
    locations: Optional[Dict[str, Dict[str, float]]] = None,
) -> pd.DataFrame:
    """
    Load and combine multiple point series CSV files.

    Parameters
    ----------
    directory : str or Path
        Directory containing the CSV files.
    pattern : str
        Glob pattern for matching files.
    locations : dict, optional
        Dictionary mapping location names to coordinates.
        Format: {'Location_Name': {'lat': 31.0, 'lon': 32.0}}

    Returns
    -------
    pd.DataFrame
        Combined data from all files with coordinates added.
    """
    directory = Path(directory)
    files = list(directory.glob(pattern))

    if not files:
        raise FileNotFoundError(f"No files matching '{pattern}' in {directory}")

    print(f"Found {len(files)} files matching pattern")

    # Use default locations if not provided
    if locations is None:
        locations = DEFAULT_LOCATIONS

    dfs = []
    for f in files:
        df = pd.read_csv(f)

        # Extract location name from filename if not in data
        if 'point_name' not in df.columns:
            # e.g., "point_series_Lake_Manzala_Center.csv" -> "Lake_Manzala_Center"
            location_name = f.stem.replace('point_series_', '')
            df['point_name'] = location_name

        dfs.append(df)

    # Combine all data
    combined = pd.concat(dfs, ignore_index=True)

    # Add coordinates based on location name
    combined['latitude'] = combined['point_name'].map(
        lambda x: locations.get(x, {}).get('lat', np.nan)
    )
    combined['longitude'] = combined['point_name'].map(
        lambda x: locations.get(x, {}).get('lon', np.nan)
    )

    # Store metadata
    combined.attrs['location_col'] = 'point_name'
    combined.attrs['lat_col'] = 'latitude'
    combined.attrs['lon_col'] = 'longitude'
    combined.attrs['time_col'] = 'date'

    print(f"Combined dataset: {len(combined)} records from {len(files)} locations")

    return combined


# =============================================================================
# DATA PREPROCESSING & QUALITY CONTROL
# =============================================================================

def check_missing_values(df: pd.DataFrame) -> pd.DataFrame:
    """
    Check and report missing values in the dataset.

    Parameters
    ----------
    df : pd.DataFrame
        Input data.

    Returns
    -------
    pd.DataFrame
        Summary of missing values per column.
    """
    missing = df.isnull().sum()
    missing_pct = (missing / len(df)) * 100

    summary = pd.DataFrame({
        'missing_count': missing,
        'missing_percent': missing_pct.round(2),
        'dtype': df.dtypes,
    })

    summary = summary[summary['missing_count'] > 0].sort_values(
        'missing_percent', ascending=False
    )

    if len(summary) > 0:
        print("\nMissing Values Summary:")
        print(summary)
    else:
        print("\nNo missing values found.")

    return summary


def check_valid_ranges(
    df: pd.DataFrame,
    valid_ranges: Optional[Dict[str, Tuple[float, float]]] = None,
) -> pd.DataFrame:
    """
    Check for values outside valid/physical ranges.

    Parameters
    ----------
    df : pd.DataFrame
        Input data.
    valid_ranges : dict, optional
        Dictionary mapping column names to (min, max) tuples.

    Returns
    -------
    pd.DataFrame
        Summary of invalid values per column.
    """
    if valid_ranges is None:
        valid_ranges = VALID_RANGES

    invalid_summary = []

    for col, (vmin, vmax) in valid_ranges.items():
        if col in df.columns:
            invalid_mask = (df[col] < vmin) | (df[col] > vmax)
            invalid_count = invalid_mask.sum()

            if invalid_count > 0:
                invalid_summary.append({
                    'column': col,
                    'valid_range': f"[{vmin}, {vmax}]",
                    'invalid_count': invalid_count,
                    'invalid_percent': round(invalid_count / len(df) * 100, 2),
                    'min_found': df[col].min(),
                    'max_found': df[col].max(),
                })

    summary = pd.DataFrame(invalid_summary)

    if len(summary) > 0:
        print("\nInvalid Values Summary:")
        print(summary)
    else:
        print("\nAll values within valid ranges.")

    return summary


def detect_outliers_iqr(
    series: pd.Series,
    multiplier: float = 1.5,
) -> pd.Series:
    """
    Detect outliers using the Interquartile Range (IQR) method.

    Outliers are values below Q1 - k*IQR or above Q3 + k*IQR,
    where k is the multiplier (default 1.5).

    Parameters
    ----------
    series : pd.Series
        Numeric series to check.
    multiplier : float
        IQR multiplier for determining outlier bounds.

    Returns
    -------
    pd.Series
        Boolean mask where True indicates outlier.
    """
    Q1 = series.quantile(0.25)
    Q3 = series.quantile(0.75)
    IQR = Q3 - Q1

    lower_bound = Q1 - multiplier * IQR
    upper_bound = Q3 + multiplier * IQR

    return (series < lower_bound) | (series > upper_bound)


def detect_outliers_zscore(
    series: pd.Series,
    threshold: float = 3.0,
) -> pd.Series:
    """
    Detect outliers using the Z-score method.

    Outliers are values with |z-score| > threshold.

    Parameters
    ----------
    series : pd.Series
        Numeric series to check.
    threshold : float
        Z-score threshold for outlier detection.

    Returns
    -------
    pd.Series
        Boolean mask where True indicates outlier.
    """
    z_scores = np.abs(stats.zscore(series.dropna()))

    # Create mask aligned with original series
    mask = pd.Series(False, index=series.index)
    mask.loc[series.dropna().index] = z_scores > threshold

    return mask


def detect_outliers_mad(
    series: pd.Series,
    threshold: float = 3.5,
) -> pd.Series:
    """
    Detect outliers using Median Absolute Deviation (MAD).

    More robust than z-score for non-normal distributions.
    Modified z-score = 0.6745 * (x - median) / MAD

    Parameters
    ----------
    series : pd.Series
        Numeric series to check.
    threshold : float
        Modified z-score threshold for outlier detection.

    Returns
    -------
    pd.Series
        Boolean mask where True indicates outlier.
    """
    median = series.median()
    mad = np.median(np.abs(series - median))

    # Avoid division by zero
    if mad == 0:
        return pd.Series(False, index=series.index)

    modified_z = 0.6745 * (series - median) / mad

    return np.abs(modified_z) > threshold


def detect_outliers(
    df: pd.DataFrame,
    columns: Optional[List[str]] = None,
    methods: List[str] = ['iqr', 'zscore'],
    config: Optional[Dict] = None,
) -> pd.DataFrame:
    """
    Detect outliers in specified columns using multiple methods.

    Parameters
    ----------
    df : pd.DataFrame
        Input data.
    columns : list, optional
        Columns to check. If None, checks all numeric columns.
    methods : list
        Outlier detection methods: 'iqr', 'zscore', 'mad'.
    config : dict, optional
        Configuration for thresholds.

    Returns
    -------
    pd.DataFrame
        DataFrame with outlier flags for each column and method.
    """
    if config is None:
        config = OUTLIER_CONFIG

    if columns is None:
        columns = df.select_dtypes(include=[np.number]).columns.tolist()

    outlier_flags = pd.DataFrame(index=df.index)

    for col in columns:
        if col not in df.columns:
            continue

        series = df[col].copy()

        # Skip columns with too few valid values
        if series.dropna().shape[0] < 10:
            continue

        if 'iqr' in methods:
            outlier_flags[f'{col}_outlier_iqr'] = detect_outliers_iqr(
                series, config['iqr_multiplier']
            )

        if 'zscore' in methods:
            outlier_flags[f'{col}_outlier_zscore'] = detect_outliers_zscore(
                series, config['zscore_threshold']
            )

        if 'mad' in methods:
            outlier_flags[f'{col}_outlier_mad'] = detect_outliers_mad(
                series, config['mad_threshold']
            )

    # Summary
    print("\nOutlier Detection Summary:")
    for col in outlier_flags.columns:
        count = outlier_flags[col].sum()
        pct = count / len(df) * 100
        print(f"  {col}: {count} outliers ({pct:.2f}%)")

    return outlier_flags


def clean_data(
    df: pd.DataFrame,
    measurement_cols: Optional[List[str]] = None,
    remove_outliers: bool = True,
    outlier_methods: List[str] = ['iqr', 'mad'],
    require_all_methods: bool = False,
    valid_ranges: Optional[Dict[str, Tuple[float, float]]] = None,
    drop_na_subset: Optional[List[str]] = None,
    config: Optional[Dict] = None,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Comprehensive data cleaning pipeline.

    Steps:
    1. Remove rows with invalid values (outside physical ranges)
    2. Optionally remove outliers
    3. Generate before/after statistics

    Parameters
    ----------
    df : pd.DataFrame
        Input data.
    measurement_cols : list, optional
        Columns containing measurements to clean.
    remove_outliers : bool
        Whether to remove detected outliers.
    outlier_methods : list
        Methods to use for outlier detection.
    require_all_methods : bool
        If True, only flag outliers detected by ALL methods.
        If False, flag outliers detected by ANY method.
    valid_ranges : dict, optional
        Valid ranges for measurements.
    drop_na_subset : list, optional
        Columns that must have valid values (drop rows with NaN).
    config : dict, optional
        Outlier detection configuration.

    Returns
    -------
    tuple
        (cleaned_df, stats_comparison)
    """
    if config is None:
        config = OUTLIER_CONFIG

    if valid_ranges is None:
        valid_ranges = VALID_RANGES

    original_len = len(df)
    df_clean = df.copy()

    # Identify measurement columns
    if measurement_cols is None:
        # Auto-detect numeric columns that look like measurements
        measurement_cols = [
            col for col in df.select_dtypes(include=[np.number]).columns
            if col not in ['year', 'month', 'day', 'latitude', 'longitude']
        ]

    print(f"\nCleaning data...")
    print(f"Original records: {original_len}")
    print(f"Measurement columns: {measurement_cols}")

    # Step 1: Remove invalid values
    for col, (vmin, vmax) in valid_ranges.items():
        if col in df_clean.columns:
            invalid_mask = (df_clean[col] < vmin) | (df_clean[col] > vmax)
            df_clean.loc[invalid_mask, col] = np.nan
            invalid_count = invalid_mask.sum()
            if invalid_count > 0:
                print(f"  Set {invalid_count} invalid values in '{col}' to NaN")

    # Step 2: Detect and remove outliers
    if remove_outliers:
        outlier_flags = detect_outliers(
            df_clean, measurement_cols, outlier_methods, config
        )

        # Combine outlier flags
        for col in measurement_cols:
            if col not in df_clean.columns:
                continue

            # Get all outlier columns for this measurement
            outlier_cols = [c for c in outlier_flags.columns if c.startswith(f'{col}_outlier')]

            if not outlier_cols:
                continue

            if require_all_methods:
                # Only flag if ALL methods agree
                combined_outlier = outlier_flags[outlier_cols].all(axis=1)
            else:
                # Flag if ANY method detects outlier
                combined_outlier = outlier_flags[outlier_cols].any(axis=1)

            # Set outliers to NaN
            outlier_count = combined_outlier.sum()
            if outlier_count > 0:
                df_clean.loc[combined_outlier, col] = np.nan
                print(f"  Removed {outlier_count} outliers from '{col}'")

    # Step 3: Drop rows with NaN in required columns
    if drop_na_subset:
        before_drop = len(df_clean)
        df_clean = df_clean.dropna(subset=drop_na_subset)
        dropped = before_drop - len(df_clean)
        if dropped > 0:
            print(f"  Dropped {dropped} rows with NaN in {drop_na_subset}")

    # Generate statistics comparison
    stats_before = df[measurement_cols].describe()
    stats_after = df_clean[measurement_cols].describe()

    stats_comparison = pd.concat(
        [stats_before, stats_after],
        keys=['Before', 'After'],
        axis=1
    )

    final_len = len(df_clean)
    print(f"\nCleaning complete:")
    print(f"  Records: {original_len} -> {final_len} ({original_len - final_len} removed)")
    print(f"  Retention rate: {final_len / original_len * 100:.1f}%")

    # Preserve metadata
    df_clean.attrs = df.attrs.copy()

    return df_clean, stats_comparison


# =============================================================================
# STATISTICAL ANALYSIS
# =============================================================================

def compute_location_statistics(
    df: pd.DataFrame,
    location_col: Optional[str] = None,
    measurement_cols: Optional[List[str]] = None,
) -> pd.DataFrame:
    """
    Compute comprehensive statistics grouped by location.

    Parameters
    ----------
    df : pd.DataFrame
        Input data.
    location_col : str, optional
        Column containing location identifiers.
    measurement_cols : list, optional
        Columns to compute statistics for.

    Returns
    -------
    pd.DataFrame
        Statistics per location (mean, median, std, min, max, count).
    """
    if location_col is None:
        location_col = df.attrs.get('location_col', 'point_name')

    if measurement_cols is None:
        measurement_cols = [
            col for col in df.select_dtypes(include=[np.number]).columns
            if col not in ['year', 'month', 'latitude', 'longitude']
        ]

    # Compute statistics
    stats_list = []

    for location in df[location_col].unique():
        loc_data = df[df[location_col] == location]

        for col in measurement_cols:
            if col not in loc_data.columns:
                continue

            series = loc_data[col].dropna()

            if len(series) == 0:
                continue

            stats_list.append({
                'location': location,
                'variable': col,
                'count': len(series),
                'mean': series.mean(),
                'median': series.median(),
                'std': series.std(),
                'min': series.min(),
                'max': series.max(),
                'q25': series.quantile(0.25),
                'q75': series.quantile(0.75),
            })

    stats_df = pd.DataFrame(stats_list)

    print("\nLocation Statistics Summary:")
    print(stats_df.to_string(index=False))

    return stats_df


def compute_temporal_trends(
    df: pd.DataFrame,
    location_col: Optional[str] = None,
    time_col: Optional[str] = None,
    measurement_cols: Optional[List[str]] = None,
) -> pd.DataFrame:
    """
    Compute temporal trends (linear regression slopes) per location.

    Parameters
    ----------
    df : pd.DataFrame
        Input data with time dimension.
    location_col : str, optional
        Column containing location identifiers.
    time_col : str, optional
        Column containing time/date values.
    measurement_cols : list, optional
        Columns to analyze trends for.

    Returns
    -------
    pd.DataFrame
        Trend statistics per location (slope, p-value, R²).
    """
    if location_col is None:
        location_col = df.attrs.get('location_col', 'point_name')

    if time_col is None:
        time_col = df.attrs.get('time_col', 'date')

    if measurement_cols is None:
        measurement_cols = [
            col for col in df.select_dtypes(include=[np.number]).columns
            if col not in ['year', 'month', 'latitude', 'longitude']
        ]

    # Convert time to numeric (days since start)
    df_work = df.copy()
    if df_work[time_col].dtype == 'object':
        df_work[time_col] = pd.to_datetime(df_work[time_col])

    if pd.api.types.is_datetime64_any_dtype(df_work[time_col]):
        time_numeric = (df_work[time_col] - df_work[time_col].min()).dt.days
    else:
        time_numeric = df_work[time_col]

    df_work['_time_numeric'] = time_numeric

    # Compute trends
    trends_list = []

    for location in df_work[location_col].unique():
        loc_data = df_work[df_work[location_col] == location]

        for col in measurement_cols:
            if col not in loc_data.columns:
                continue

            # Get valid data pairs
            valid_mask = loc_data[col].notna() & loc_data['_time_numeric'].notna()
            x = loc_data.loc[valid_mask, '_time_numeric'].values
            y = loc_data.loc[valid_mask, col].values

            if len(x) < 3:  # Need at least 3 points for meaningful regression
                continue

            # Linear regression
            slope, intercept, r_value, p_value, std_err = stats.linregress(x, y)

            trends_list.append({
                'location': location,
                'variable': col,
                'n_points': len(x),
                'slope_per_day': slope,
                'slope_per_year': slope * 365.25,
                'r_squared': r_value ** 2,
                'p_value': p_value,
                'significant': p_value < 0.05,
            })

    trends_df = pd.DataFrame(trends_list)

    if len(trends_df) > 0:
        print("\nTemporal Trends Summary:")
        print(trends_df.to_string(index=False))
    else:
        print("\nNo temporal trends could be computed (insufficient data).")

    return trends_df


# =============================================================================
# VISUALIZATION - COMPARATIVE PLOTS
# =============================================================================

def plot_boxplots(
    df: pd.DataFrame,
    measurement_cols: Optional[List[str]] = None,
    location_col: Optional[str] = None,
    output_dir: Optional[Union[str, Path]] = None,
    figsize: Tuple[int, int] = (12, 8),
) -> plt.Figure:
    """
    Create boxplots comparing values across locations.

    Parameters
    ----------
    df : pd.DataFrame
        Input data.
    measurement_cols : list, optional
        Columns to plot.
    location_col : str, optional
        Column containing location identifiers.
    output_dir : str or Path, optional
        Directory to save figures.
    figsize : tuple
        Figure size.

    Returns
    -------
    plt.Figure
        The matplotlib figure object.
    """
    if location_col is None:
        location_col = df.attrs.get('location_col', 'point_name')

    if measurement_cols is None:
        measurement_cols = ['ndti', 'chl_proxy', 'ndwi']
        measurement_cols = [c for c in measurement_cols if c in df.columns]

    n_cols = len(measurement_cols)
    if n_cols == 0:
        print("No measurement columns to plot.")
        return None

    fig, axes = plt.subplots(1, n_cols, figsize=figsize)
    if n_cols == 1:
        axes = [axes]

    for ax, col in zip(axes, measurement_cols):
        # Create boxplot
        sns.boxplot(
            data=df,
            x=location_col,
            y=col,
            ax=ax,
            palette='Set2',
        )

        ax.set_title(f'{col.upper().replace("_", " ")}')
        ax.set_xlabel('Location')
        ax.set_ylabel(col)
        ax.tick_params(axis='x', rotation=45)

    plt.tight_layout()

    # Save if output directory specified
    if output_dir:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        fig.savefig(output_dir / 'boxplot_comparison.png', bbox_inches='tight')
        fig.savefig(output_dir / 'boxplot_comparison.pdf', bbox_inches='tight')
        print(f"Saved boxplots to {output_dir}")

    return fig


def plot_violin(
    df: pd.DataFrame,
    measurement_cols: Optional[List[str]] = None,
    location_col: Optional[str] = None,
    output_dir: Optional[Union[str, Path]] = None,
    figsize: Tuple[int, int] = (14, 10),
) -> plt.Figure:
    """
    Create violin plots comparing value distributions across locations.

    Parameters
    ----------
    df : pd.DataFrame
        Input data.
    measurement_cols : list, optional
        Columns to plot.
    location_col : str, optional
        Column containing location identifiers.
    output_dir : str or Path, optional
        Directory to save figures.
    figsize : tuple
        Figure size.

    Returns
    -------
    plt.Figure
        The matplotlib figure object.
    """
    if location_col is None:
        location_col = df.attrs.get('location_col', 'point_name')

    if measurement_cols is None:
        measurement_cols = ['ndti', 'chl_proxy', 'ndwi']
        measurement_cols = [c for c in measurement_cols if c in df.columns]

    n_cols = len(measurement_cols)
    if n_cols == 0:
        print("No measurement columns to plot.")
        return None

    fig, axes = plt.subplots(1, n_cols, figsize=figsize)
    if n_cols == 1:
        axes = [axes]

    for ax, col in zip(axes, measurement_cols):
        sns.violinplot(
            data=df,
            x=location_col,
            y=col,
            ax=ax,
            palette='muted',
            inner='box',
        )

        ax.set_title(f'{col.upper().replace("_", " ")} Distribution')
        ax.set_xlabel('Location')
        ax.set_ylabel(col)
        ax.tick_params(axis='x', rotation=45)

    plt.tight_layout()

    if output_dir:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        fig.savefig(output_dir / 'violin_comparison.png', bbox_inches='tight')
        fig.savefig(output_dir / 'violin_comparison.pdf', bbox_inches='tight')
        print(f"Saved violin plots to {output_dir}")

    return fig


def plot_timeseries(
    df: pd.DataFrame,
    measurement_col: str,
    location_col: Optional[str] = None,
    time_col: Optional[str] = None,
    style: str = 'combined',
    output_dir: Optional[Union[str, Path]] = None,
    figsize: Tuple[int, int] = (14, 8),
) -> plt.Figure:
    """
    Create time series plots for measurements across locations.

    Parameters
    ----------
    df : pd.DataFrame
        Input data.
    measurement_col : str
        Column containing measurement values.
    location_col : str, optional
        Column containing location identifiers.
    time_col : str, optional
        Column containing time values.
    style : str
        'combined' for all locations on one plot,
        'subplots' for separate subplot per location.
    output_dir : str or Path, optional
        Directory to save figures.
    figsize : tuple
        Figure size.

    Returns
    -------
    plt.Figure
        The matplotlib figure object.
    """
    if location_col is None:
        location_col = df.attrs.get('location_col', 'point_name')

    if time_col is None:
        time_col = df.attrs.get('time_col', 'date')

    if measurement_col not in df.columns:
        print(f"Column '{measurement_col}' not found in data.")
        return None

    # Ensure time column is datetime
    df_work = df.copy()
    try:
        df_work[time_col] = pd.to_datetime(df_work[time_col])
        is_datetime = True
    except Exception:
        is_datetime = False

    locations = df_work[location_col].unique()
    n_locations = len(locations)

    if style == 'combined':
        fig, ax = plt.subplots(figsize=figsize)

        colors = plt.cm.tab10(np.linspace(0, 1, n_locations))

        for i, location in enumerate(locations):
            loc_data = df_work[df_work[location_col] == location].copy()
            loc_data = loc_data.dropna(subset=[measurement_col]).sort_values(time_col)

            if len(loc_data) == 0:
                continue

            # Plot with rolling mean for smoothing
            ax.scatter(
                loc_data[time_col],
                loc_data[measurement_col],
                alpha=0.3,
                s=10,
                color=colors[i],
                label=f'{location} (raw)',
            )

            # Add rolling mean
            if len(loc_data) > 10:
                try:
                    if is_datetime:
                        loc_data = loc_data.set_index(time_col)
                        rolling = loc_data[measurement_col].rolling(
                            window='30D', min_periods=5
                        ).mean()
                    else:
                        # Use integer-based rolling for non-datetime
                        rolling = loc_data.set_index(time_col)[measurement_col].rolling(
                            window=10, min_periods=5
                        ).mean()
                    ax.plot(
                        rolling.index,
                        rolling.values,
                        color=colors[i],
                        linewidth=2,
                        label=f'{location} (rolling mean)',
                    )
                except Exception:
                    pass  # Skip rolling mean if it fails

        ax.set_xlabel('Date')
        ax.set_ylabel(measurement_col)
        ax.set_title(f'{measurement_col.upper()} Time Series by Location')
        ax.legend(bbox_to_anchor=(1.05, 1), loc='upper left')

    else:  # subplots
        fig, axes = plt.subplots(
            n_locations, 1,
            figsize=(figsize[0], figsize[1] * n_locations / 2),
            sharex=True,
        )
        if n_locations == 1:
            axes = [axes]

        for ax, location in zip(axes, locations):
            loc_data = df_work[df_work[location_col] == location].copy()
            loc_data = loc_data.dropna(subset=[measurement_col]).sort_values(time_col)

            if len(loc_data) == 0:
                continue

            ax.scatter(
                loc_data[time_col],
                loc_data[measurement_col],
                alpha=0.5,
                s=15,
            )

            # Add trend line
            if len(loc_data) > 10:
                try:
                    if is_datetime:
                        loc_data = loc_data.set_index(time_col)
                        rolling = loc_data[measurement_col].rolling(
                            window='30D', min_periods=5
                        ).mean()
                    else:
                        rolling = loc_data.set_index(time_col)[measurement_col].rolling(
                            window=10, min_periods=5
                        ).mean()
                    ax.plot(rolling.index, rolling.values, 'r-', linewidth=2)
                except Exception:
                    pass

            ax.set_ylabel(measurement_col)
            ax.set_title(location)

        axes[-1].set_xlabel('Date')

    plt.tight_layout()

    if output_dir:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        fig.savefig(
            output_dir / f'timeseries_{measurement_col}.png',
            bbox_inches='tight'
        )
        fig.savefig(
            output_dir / f'timeseries_{measurement_col}.pdf',
            bbox_inches='tight'
        )
        print(f"Saved time series plot to {output_dir}")

    return fig


def plot_comparisons(
    df: pd.DataFrame,
    measurement_cols: Optional[List[str]] = None,
    output_dir: Optional[Union[str, Path]] = None,
) -> Dict[str, plt.Figure]:
    """
    Generate a comprehensive set of comparison plots.

    Parameters
    ----------
    df : pd.DataFrame
        Input data.
    measurement_cols : list, optional
        Columns to plot.
    output_dir : str or Path, optional
        Directory to save figures.

    Returns
    -------
    dict
        Dictionary of figure names to figure objects.
    """
    figures = {}

    # Boxplots
    fig = plot_boxplots(df, measurement_cols, output_dir=output_dir)
    if fig:
        figures['boxplots'] = fig

    # Violin plots
    fig = plot_violin(df, measurement_cols, output_dir=output_dir)
    if fig:
        figures['violin'] = fig

    # Time series (if time column exists)
    time_col = df.attrs.get('time_col')
    if time_col and time_col in df.columns:
        if measurement_cols is None:
            measurement_cols = ['ndti', 'chl_proxy', 'ndwi']
            measurement_cols = [c for c in measurement_cols if c in df.columns]

        for col in measurement_cols:
            fig = plot_timeseries(
                df, col, style='combined', output_dir=output_dir
            )
            if fig:
                figures[f'timeseries_{col}'] = fig

    return figures


# =============================================================================
# GEOSPATIAL VISUALIZATION (MAP)
# =============================================================================

def create_geodataframe(
    df: pd.DataFrame,
    lat_col: Optional[str] = None,
    lon_col: Optional[str] = None,
    crs: str = 'EPSG:4326',
) -> gpd.GeoDataFrame:
    """
    Convert DataFrame to GeoDataFrame with point geometries.

    Parameters
    ----------
    df : pd.DataFrame
        Input data with coordinate columns.
    lat_col : str, optional
        Latitude column name.
    lon_col : str, optional
        Longitude column name.
    crs : str
        Coordinate reference system.

    Returns
    -------
    gpd.GeoDataFrame
        GeoDataFrame with point geometries.
    """
    if lat_col is None:
        lat_col = df.attrs.get('lat_col', 'latitude')
    if lon_col is None:
        lon_col = df.attrs.get('lon_col', 'longitude')

    # Create geometry
    geometry = [
        Point(xy) for xy in zip(df[lon_col], df[lat_col])
    ]

    gdf = gpd.GeoDataFrame(df, geometry=geometry, crs=crs)

    return gdf


def plot_map(
    df: pd.DataFrame,
    value_col: str,
    location_col: Optional[str] = None,
    lat_col: Optional[str] = None,
    lon_col: Optional[str] = None,
    agg_func: str = 'mean',
    title: Optional[str] = None,
    cmap: str = 'RdYlBu_r',
    marker_scale: float = 100,
    add_basemap: bool = True,
    output_dir: Optional[Union[str, Path]] = None,
    figsize: Tuple[int, int] = (12, 10),
) -> plt.Figure:
    """
    Create a map visualization of monitoring locations.

    Parameters
    ----------
    df : pd.DataFrame
        Input data with coordinates.
    value_col : str
        Column to visualize (color and/or size).
    location_col : str, optional
        Column for location grouping.
    lat_col : str, optional
        Latitude column.
    lon_col : str, optional
        Longitude column.
    agg_func : str
        Aggregation function: 'mean', 'median', 'max', 'min'.
    title : str, optional
        Plot title.
    cmap : str
        Colormap name.
    marker_scale : float
        Scale factor for marker sizes.
    add_basemap : bool
        Whether to add a basemap (requires contextily).
    output_dir : str or Path, optional
        Directory to save figures.
    figsize : tuple
        Figure size.

    Returns
    -------
    plt.Figure
        The matplotlib figure object.
    """
    if location_col is None:
        location_col = df.attrs.get('location_col', 'point_name')
    if lat_col is None:
        lat_col = df.attrs.get('lat_col', 'latitude')
    if lon_col is None:
        lon_col = df.attrs.get('lon_col', 'longitude')

    # Aggregate data by location
    agg_funcs = {
        value_col: agg_func,
        lat_col: 'first',
        lon_col: 'first',
    }

    location_data = df.groupby(location_col).agg(agg_funcs).reset_index()

    # Create GeoDataFrame
    gdf = create_geodataframe(location_data, lat_col, lon_col)

    # Create figure
    fig, ax = plt.subplots(figsize=figsize)

    # Reproject to Web Mercator for basemap compatibility
    if add_basemap and HAS_CONTEXTILY:
        gdf_plot = gdf.to_crs('EPSG:3857')
    else:
        gdf_plot = gdf

    # Normalize values for marker size
    values = gdf_plot[value_col]
    sizes = (values - values.min()) / (values.max() - values.min() + 1e-10)
    sizes = sizes * marker_scale + 50  # Min size of 50

    # Plot points
    scatter = gdf_plot.plot(
        ax=ax,
        column=value_col,
        cmap=cmap,
        markersize=sizes,
        legend=True,
        legend_kwds={
            'label': f'{value_col} ({agg_func})',
            'shrink': 0.6,
        },
        edgecolor='black',
        linewidth=0.5,
        alpha=0.8,
    )

    # Add basemap
    if add_basemap and HAS_CONTEXTILY:
        try:
            ctx.add_basemap(
                ax,
                source=ctx.providers.OpenStreetMap.Mapnik,
                alpha=0.7,
            )
        except Exception as e:
            print(f"Could not add basemap: {e}")

    # Add location labels
    for idx, row in gdf_plot.iterrows():
        ax.annotate(
            row[location_col].replace('_', '\n'),
            xy=(row.geometry.x, row.geometry.y),
            xytext=(5, 5),
            textcoords='offset points',
            fontsize=8,
            fontweight='bold',
            bbox=dict(boxstyle='round,pad=0.3', facecolor='white', alpha=0.7),
        )

    # Styling
    if title is None:
        title = f'{value_col} by Location ({agg_func.capitalize()})'
    ax.set_title(title, fontsize=14, fontweight='bold')
    ax.set_xlabel('Longitude' if not add_basemap else '')
    ax.set_ylabel('Latitude' if not add_basemap else '')

    # Remove axis for cleaner look with basemap
    if add_basemap and HAS_CONTEXTILY:
        ax.set_axis_off()

    plt.tight_layout()

    # Save
    if output_dir:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        fig.savefig(
            output_dir / f'map_{value_col}_{agg_func}.png',
            bbox_inches='tight',
            dpi=300,
        )
        fig.savefig(
            output_dir / f'map_{value_col}_{agg_func}.pdf',
            bbox_inches='tight',
        )
        print(f"Saved map to {output_dir}")

    return fig


def plot_multi_variable_map(
    df: pd.DataFrame,
    value_cols: List[str],
    output_dir: Optional[Union[str, Path]] = None,
    figsize: Tuple[int, int] = (16, 12),
    **kwargs,
) -> plt.Figure:
    """
    Create a multi-panel map showing different variables.

    Parameters
    ----------
    df : pd.DataFrame
        Input data with coordinates.
    value_cols : list
        Columns to visualize.
    output_dir : str or Path, optional
        Directory to save figures.
    figsize : tuple
        Figure size.
    **kwargs
        Additional arguments passed to plot_map.

    Returns
    -------
    plt.Figure
        The matplotlib figure object.
    """
    n_vars = len(value_cols)
    n_cols = min(2, n_vars)
    n_rows = (n_vars + n_cols - 1) // n_cols

    fig, axes = plt.subplots(n_rows, n_cols, figsize=figsize)
    axes = np.array(axes).flatten()

    location_col = df.attrs.get('location_col', 'point_name')
    lat_col = df.attrs.get('lat_col', 'latitude')
    lon_col = df.attrs.get('lon_col', 'longitude')

    for i, (ax, col) in enumerate(zip(axes, value_cols)):
        # Aggregate data by location
        agg_funcs = {col: 'mean', lat_col: 'first', lon_col: 'first'}
        location_data = df.groupby(location_col).agg(agg_funcs).reset_index()

        gdf = create_geodataframe(location_data, lat_col, lon_col)

        # Plot
        gdf.plot(
            ax=ax,
            column=col,
            cmap=kwargs.get('cmap', 'RdYlBu_r'),
            legend=True,
            legend_kwds={'shrink': 0.5},
            markersize=100,
            edgecolor='black',
        )

        ax.set_title(col.upper().replace('_', ' '))
        ax.set_aspect('equal')

    # Hide empty subplots
    for ax in axes[n_vars:]:
        ax.set_visible(False)

    plt.tight_layout()

    if output_dir:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        fig.savefig(output_dir / 'map_multi_variable.png', bbox_inches='tight', dpi=300)
        fig.savefig(output_dir / 'map_multi_variable.pdf', bbox_inches='tight')
        print(f"Saved multi-variable map to {output_dir}")

    return fig


# =============================================================================
# MAIN ANALYSIS PIPELINE
# =============================================================================

def run_analysis_pipeline(
    data_dir: Union[str, Path],
    output_dir: Union[str, Path],
    file_pattern: str = "point_series_*.csv",
    locations: Optional[Dict[str, Dict[str, float]]] = None,
    measurement_cols: Optional[List[str]] = None,
    clean_outliers: bool = True,
) -> Dict:
    """
    Run the complete analysis pipeline.

    Parameters
    ----------
    data_dir : str or Path
        Directory containing input data files.
    output_dir : str or Path
        Directory for output files.
    file_pattern : str
        Pattern for matching input files.
    locations : dict, optional
        Location coordinates.
    measurement_cols : list, optional
        Measurement columns to analyze.
    clean_outliers : bool
        Whether to clean outliers.

    Returns
    -------
    dict
        Dictionary containing all results.
    """
    data_dir = Path(data_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("GEOSPATIAL ENVIRONMENTAL DATA ANALYSIS")
    print("=" * 60)

    # 1. Load data
    print("\n[1/6] Loading data...")
    df = load_multiple_point_series(data_dir, file_pattern, locations)

    # 2. Check data quality
    print("\n[2/6] Checking data quality...")
    missing_summary = check_missing_values(df)
    range_summary = check_valid_ranges(df)

    # 3. Clean data
    print("\n[3/6] Cleaning data...")
    if measurement_cols is None:
        measurement_cols = ['ndti', 'chl_proxy', 'ndwi', 'is_water']
        measurement_cols = [c for c in measurement_cols if c in df.columns]

    df_clean, stats_comparison = clean_data(
        df,
        measurement_cols=measurement_cols,
        remove_outliers=clean_outliers,
    )

    # Save cleaned data
    df_clean.to_csv(output_dir / 'cleaned_data.csv', index=False)
    stats_comparison.to_csv(output_dir / 'cleaning_statistics.csv')
    print(f"Saved cleaned data to {output_dir / 'cleaned_data.csv'}")

    # 4. Statistical analysis
    print("\n[4/6] Computing statistics...")
    location_stats = compute_location_statistics(df_clean, measurement_cols=measurement_cols)
    location_stats.to_csv(output_dir / 'location_statistics.csv', index=False)

    trends = compute_temporal_trends(df_clean, measurement_cols=measurement_cols)
    if len(trends) > 0:
        trends.to_csv(output_dir / 'temporal_trends.csv', index=False)

    # 5. Visualizations
    print("\n[5/6] Creating visualizations...")
    figures = plot_comparisons(df_clean, measurement_cols, output_dir=output_dir)

    # 6. Maps
    print("\n[6/6] Creating maps...")
    for col in measurement_cols:
        if col in df_clean.columns and df_clean[col].notna().any():
            plot_map(df_clean, col, output_dir=output_dir, add_basemap=HAS_CONTEXTILY)

    print("\n" + "=" * 60)
    print("ANALYSIS COMPLETE")
    print(f"Results saved to: {output_dir}")
    print("=" * 60)

    return {
        'data': df_clean,
        'location_stats': location_stats,
        'trends': trends,
        'figures': figures,
        'stats_comparison': stats_comparison,
    }


# =============================================================================
# COMMAND-LINE INTERFACE
# =============================================================================

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Geospatial Environmental Data Analysis"
    )
    parser.add_argument(
        "--data-dir",
        type=str,
        default="outputs/temporal_analysis",
        help="Directory containing input CSV files",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="outputs/analysis_results",
        help="Directory for output files",
    )
    parser.add_argument(
        "--pattern",
        type=str,
        default="point_series_*.csv",
        help="File pattern for input files",
    )
    parser.add_argument(
        "--no-outlier-removal",
        action="store_true",
        help="Skip outlier removal",
    )

    args = parser.parse_args()

    results = run_analysis_pipeline(
        data_dir=args.data_dir,
        output_dir=args.output_dir,
        file_pattern=args.pattern,
        clean_outliers=not args.no_outlier_removal,
    )
