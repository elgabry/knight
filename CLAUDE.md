# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Multi-hazard coastal assessment system using Google Earth Engine to analyze:
- **Shoreline Change Detection**: Coastal erosion and accretion in the Nile Delta region (Egypt) from 1990-2025
- **Water Quality Analysis**: Turbidity and chlorophyll trends in Lake Manzala/Damietta region

## Commands

```bash
# Initialize environment (activates ai-gpu venv, installs dependencies)
./init

# Run shoreline analysis (all epochs)
python main.py --project knight-484710

# Run specific epochs with report
python main.py --project knight-484710 --epochs 2020 2025 --report

# Export as shapefile instead of GeoJSON
python main.py --project knight-484710 --format shapefile

# Run water quality analysis
python water_quality_analysis.py

# Run temporal water quality analysis
python water_quality_temporal.py

# Run geospatial statistical analysis pipeline
python geospatial_analysis.py --data-dir outputs/temporal_analysis --output-dir outputs/analysis_results

# Run raster-based water quality processing (GEE)
python water_quality_gee.py --start-date 2020-01-01 --end-date 2024-12-31 --sensors LANDSAT8 SENTINEL2
```

## Architecture

```
shoreline/
├── init                         # Setup script (activates ~/venvs/ai-gpu)
├── main.py                      # Shoreline CLI entry point
├── water_quality_analysis.py    # Water quality spatial analysis
├── water_quality_temporal.py    # Water quality time series analysis
├── geospatial_analysis.py       # Statistical analysis & visualization module
├── water_quality_gee.py         # Raster-based WQ processing (multi-sensor)
├── Gee_auth.py                  # GEE auth (project: knight-484710)
├── src/
│   ├── config.py                # AOI coordinates, epochs, thresholds
│   ├── auth.py                  # GEE authentication
│   ├── imagery.py               # Landsat collection filtering, compositing
│   ├── cloud_mask.py            # QA_PIXEL-based cloud masking
│   ├── ndwi.py                  # NDWI calculation, water classification
│   ├── shoreline.py             # Raster-to-vector shoreline extraction
│   ├── export.py                # GeoJSON/Shapefile export
│   └── analysis.py              # Erosion/accretion area calculations
└── outputs/
    ├── shoreline_YYYY.geojson   # Water polygons per epoch
    ├── shoreline_change_report.csv
    ├── temporal_analysis/       # Water quality time series
    └── analysis_results/        # Statistical analysis outputs
```

## Data Flow

1. **imagery.py** filters Landsat collections by year/AOI, applies cloud mask, creates median composite
2. **ndwi.py** calculates NDWI = (Green - NIR) / (Green + NIR), thresholds at 0 for water mask
3. **shoreline.py** converts water mask to vectors using `reduceToVectors()`
4. **export.py** downloads vectors locally via geemap or exports to Google Drive
5. **analysis.py** compares epochs to calculate area change (erosion/accretion)

## Key Configuration (config.py)

- **EPOCHS**: [1990, 1995, 2000, 2005, 2010, 2015, 2020, 2025]
- **SENSOR_BY_YEAR**: Maps each epoch to appropriate Landsat sensor (L5/L7/L8/L9)
- **NDWI_THRESHOLD**: 0.0 (water > 0, land <= 0)
- **SCALE**: 30 meters (Landsat resolution)

## GEE Authentication

Requires authenticated Google Earth Engine account. Project ID: `knight-484710`. First run will prompt for authentication via `ee.Authenticate()`.

## Output Files

### Shoreline Change Detection
| File | Description |
|------|-------------|
| `shoreline_YYYY.geojson` | Water body polygons for each epoch (30-45 MB, ~40k features) |
| `shoreline_change_report.csv` | Area change summary between epochs |

### Water Quality Analysis
| File | Description |
|------|-------------|
| `water_quality_yearly.csv` | Annual NDTI, chlorophyll, water area stats |
| `point_series_*.csv` | Time series for 4 monitoring locations |
| `point_comparison.png` | Multi-point comparison chart |
| `yearly_trends.png` | Annual trend visualization |
| `water_quality_map.html` | Interactive web map |

### Geospatial Statistical Analysis (`outputs/analysis_results/`)
| File | Description |
|------|-------------|
| `cleaned_data.csv` | Preprocessed data with outliers removed |
| `location_statistics.csv` | Per-location mean, median, std, min, max |
| `temporal_trends.csv` | Linear regression slopes and significance |
| `boxplot_comparison.png/pdf` | Boxplots comparing variables across locations |
| `violin_comparison.png/pdf` | Violin plots showing distributions |
| `timeseries_*.png/pdf` | Time series with rolling means |
| `map_*_mean.png/pdf` | Geospatial maps with basemap |

## Latest Results (2020-2025)

### Shoreline Change
- **Area change**: +1.07 km² (accretion/land gain)
- **Annual rate**: +0.21 km²/year
- **Interpretation**: Coastline advanced seaward

### Water Quality Trends (1990-2024)
| Period | NDTI (Turbidity) | Chlorophyll Proxy | Data Source |
|--------|------------------|-------------------|-------------|
| 1990-2012 | -0.30 | 3.31 | Landsat 5 |
| 1999-2003 | -0.10 | 1.12 | Landsat 7 |
| 2013-2024 | +0.01 | 1.90 | Landsat 8 |

- **Water area**: ~3,000-3,450 km² (Lake Manzala region)
- **Images processed**: 3,353 scenes across 4 sensors

## Geospatial Analysis Module (`geospatial_analysis.py`)

Modular Python module for environmental data analysis with reusable functions:

| Function | Description |
|----------|-------------|
| `load_data()` | Load CSV with auto-detection of location/time columns |
| `load_multiple_point_series()` | Combine multiple location CSVs |
| `clean_data()` | Preprocessing with outlier removal (IQR, MAD methods) |
| `detect_outliers()` | Multi-method outlier detection |
| `compute_location_statistics()` | Per-location summary stats |
| `compute_temporal_trends()` | Linear regression trends with p-values |
| `plot_boxplots()` / `plot_violin()` | Distribution comparisons |
| `plot_timeseries()` | Time series with rolling means |
| `plot_map()` | Geospatial visualization with basemap |
| `run_analysis_pipeline()` | Complete automated analysis |

### Significant Trends Detected
| Location | Variable | Trend/Year | p-value |
|----------|----------|------------|---------|
| Nile Delta Outlet | NDWI | -0.0096 | <0.001 |
| Damietta Coast | NDTI | -0.0066 | 0.030 |
| Damietta Coast | Chlorophyll | -0.017 | 0.002 |
| Lake Manzala | Chlorophyll | +0.035 | 0.001 |

## Raster-Based Water Quality Module (`water_quality_gee.py`)

GEE-based raster-first processing for multi-sensor water quality analysis (1984-present).

### Supported Sensors
| Sensor | Collection | Period | Resolution | Thermal |
|--------|------------|--------|------------|---------|
| Sentinel-2 | S2_SR_HARMONIZED | 2015-present | 10m | No |
| Landsat 9 | LC09/C02/T1_L2 | 2022-present | 30m | Yes |
| Landsat 8 | LC08/C02/T1_L2 | 2013-present | 30m | Yes |
| Landsat 7 | LE07/C02/T1_L2 | 1999-2022 | 30m | Yes |
| Landsat 5 | LT05/C02/T1_L2 | 1984-2012 | 30m | Yes |

### Water Quality Parameters
**Common (all sensors):**
- NDWI (water extent), NDTI (turbidity), TSM proxy, Chlorophyll-a basic
- CDOM proxy, Water clarity, Floating biomass, Suspended matter

**Sentinel-2 specific:**
- Enhanced chlorophyll (red-edge), FAI (Floating Algae Index), Phytoplankton proxy

**Landsat specific:**
- Water surface temperature (thermal), Heat-bloom coupling

### Key Functions
| Function | Description |
|----------|-------------|
| `load_gee_collection()` | Load filtered image collection for sensor |
| `load_multi_sensor_collection()` | Load from multiple sensors automatically |
| `compute_ndwi()` | Normalized Difference Water Index |
| `generate_water_mask()` | Binary water/land classification |
| `compute_water_quality_indices()` | All WQ parameters for an image |
| `process_time_series()` | Batch processing across dates |
| `create_temporal_composite()` | Mean/median/std composites |
| `create_seasonal_composites()` | Winter/Spring/Summer/Autumn |
| `clip_outliers()` | Percentile-based raster clipping |
| `export_raster()` | GeoTIFF export (local/Drive) |
| `plot_raster()` | Publication-quality visualization |
| `sample_points()` | Extract values at locations |
| `run_water_quality_pipeline()` | Complete automated pipeline |

### Usage Example
```python
import water_quality_gee as wq

wq.initialize_gee('knight-484710')

results = wq.run_water_quality_pipeline(
    aoi=wq.DEFAULT_AOI,
    start_date='2020-01-01',
    end_date='2024-12-31',
    sensors=['LANDSAT8', 'SENTINEL2'],
    export_to='drive',
)
```
