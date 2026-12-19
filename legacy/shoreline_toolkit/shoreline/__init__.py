"""
Shoreline and Water Quality Analysis Package
============================================

Multi-hazard assessment system for analyzing:
- Coastal erosion and accretion (shoreline changes)
- Water quality dynamics (turbidity, chlorophyll)
- Water extent changes over time

Location: Damietta region, Egypt (Near Lake Manzala)
Platform: Google Earth Engine

Modules:
--------
- Gee_auth: Google Earth Engine authentication (project: knight-484710)
- shoreline_analysis: Multi-epoch shoreline change detection
- water_quality_analysis: Water quality and extent dynamics

Usage:
------
    # Run shoreline analysis
    from shoreline_analysis import main as shoreline_main
    shoreline_results = shoreline_main()

    # Run water quality analysis
    from water_quality_analysis import main as water_quality_main
    wq_results = water_quality_main()

    # Access individual components
    from shoreline_analysis import process_epoch, calculate_shoreline_change
    from water_quality_analysis import calculate_ndti, calculate_chlorophyll_proxy_s2

Project: knight-484710
AOI: Damietta, Egypt (Lake Manzala region)
Time Period: 1990-2024
Sensors: Landsat 5/7/8/9, Sentinel-2
"""

__version__ = "1.1.0"
__author__ = "Multi-Hazard Assessment Project"
__project_id__ = "knight-484710"

# Package-level imports for convenience
from .Gee_auth import *

# Shoreline analysis imports
from .shoreline_analysis import (
    main as shoreline_main,
    process_epoch,
    run_multi_epoch_analysis,
    calculate_shoreline_change,
    calculate_area_change,
    export_all_results as export_shoreline_results,
    create_interactive_map as create_shoreline_map,
    AOI_COORDINATES,
    EPOCHS,
    EPOCH_DATE_RANGES,
    SENSOR_BY_EPOCH,
)

# Water quality analysis imports
from .water_quality_analysis import (
    main as water_quality_main,
    run_water_quality_analysis,
    calculate_ndti,
    calculate_chlorophyll_proxy_s2,
    calculate_chlorophyll_proxy_landsat,
    create_water_mask,
    calculate_water_area,
    compute_summary_statistics,
    export_all_results as export_water_quality_results,
    create_water_quality_map,
    NDWI_WATER_THRESHOLD,
    SEASONS,
)
