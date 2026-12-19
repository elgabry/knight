"""Main entry point for Shoreline Change Detection."""

import argparse
from pathlib import Path

from src import config
from src.analysis import generate_summary_report, load_shorelines
from src.auth import initialize_gee
from src.export import export_to_geojson, export_to_shapefile
from src.imagery import create_yearly_composite
from src.ndwi import get_water_mask
from src.shoreline import extract_water_polygons


def process_epoch(year: int, aoi, output_format: str = "geojson") -> Path:
    """
    Process a single epoch: create composite, extract shoreline, export.

    Args:
        year: Target year.
        aoi: Area of interest geometry.
        output_format: Export format ('geojson' or 'shapefile').

    Returns:
        Path to exported file.
    """
    print(f"\nProcessing {year}...")

    # Create yearly composite
    print(f"  Creating composite for {year}...")
    composite = create_yearly_composite(year, aoi)

    # Calculate water mask
    print(f"  Calculating NDWI and water mask...")
    water_mask = get_water_mask(composite)

    # Extract shoreline (water polygons)
    print(f"  Extracting shoreline vectors...")
    shoreline = extract_water_polygons(water_mask, aoi)

    # Add year as property
    shoreline = shoreline.map(lambda f: f.set("year", year))

    # Export
    print(f"  Exporting to {output_format}...")
    filename = f"shoreline_{year}"

    if output_format == "shapefile":
        return export_to_shapefile(shoreline, filename)
    else:
        return export_to_geojson(shoreline, filename)


def main():
    """Main function to run shoreline change detection."""
    parser = argparse.ArgumentParser(
        description="Shoreline Change Detection using Google Earth Engine"
    )
    parser.add_argument(
        "--project",
        type=str,
        default=None,
        help="Google Earth Engine project ID",
    )
    parser.add_argument(
        "--epochs",
        type=int,
        nargs="+",
        default=config.EPOCHS,
        help="Years to process (default: 1990 1995 2000 2005 2010 2015 2020 2025)",
    )
    parser.add_argument(
        "--format",
        type=str,
        choices=["geojson", "shapefile"],
        default="geojson",
        help="Output format (default: geojson)",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default=config.OUTPUT_DIR,
        help="Output directory for shapefiles",
    )
    parser.add_argument(
        "--report",
        action="store_true",
        help="Generate summary report after processing",
    )

    args = parser.parse_args()

    # Initialize Earth Engine
    print("Initializing Google Earth Engine...")
    initialize_gee(args.project)

    # Get AOI
    aoi = config.get_aoi()
    print(f"Area of Interest: Nile Delta coastal region")
    print(f"Epochs to process: {args.epochs}")

    # Process each epoch
    exported_files = []
    for year in args.epochs:
        try:
            path = process_epoch(year, aoi, args.format)
            exported_files.append(path)
        except Exception as e:
            print(f"  Error processing {year}: {e}")

    print(f"\n{'='*50}")
    print(f"Processing complete!")
    print(f"Exported {len(exported_files)} shoreline files to: {args.output_dir}/")

    # Generate report if requested
    if args.report and len(exported_files) > 1:
        print("\nGenerating summary report...")
        shorelines = load_shorelines(args.output_dir, args.epochs)
        report = generate_summary_report(
            shorelines,
            output_path=Path(args.output_dir) / "shoreline_change_report.csv",
        )
        print("\nShoreline Change Summary:")
        print(report.to_string(index=False))


if __name__ == "__main__":
    main()
