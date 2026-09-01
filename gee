import ee
import geemap  # For visualization, optional but recommended
import folium  # If using geemap with folium
import numpy as np
from shapely.geometry import Polygon  # For handling geometry if needed

# Authenticate and initialize Earth Engine (run this once)
# ee.Authenticate()  # Uncomment if not authenticated
ee.Initialize()

# Define the Area of Interest (AOI) as a polygon
aoi_coords = [
    [31.23329969802593, 31.73487798289153],
    [31.16901585075926, 31.35694823889927],
    [32.57440047248624, 31.07184299687893],
    [32.71324438469522, 31.42652799895258],
    [31.23329969802593, 31.73487798289153]  # Closing the polygon
]
aoi = ee.Geometry.Polygon(aoi_coords)

# Define epochs for analysis (e.g., every 5 years from 1990 to 2025)
epochs = [
    ('1990-01-01', '1990-12-31'),
    ('1995-01-01', '1995-12-31'),
    ('2000-01-01', '2000-12-31'),
    ('2005-01-01', '2005-12-31'),
    ('2010-01-01', '2010-12-31'),
    ('2015-01-01', '2015-12-31'),
    ('2020-01-01', '2020-12-31'),
    ('2025-01-01', '2025-12-31')  # Adjust if data not available yet
]

# Function to compute NDWI (McFeeters: (Green - NIR) / (Green + NIR))
def compute_ndwi(image):
    ndwi = image.normalizedDifference(['green', 'nir']).rename('NDWI')
    return image.addBands(ndwi)

# Function to apply cloud masking for Landsat
def mask_landsat_clouds(image):
    qa = image.select('pixel_qa')
    cloud_bit_mask = 1 << 5
    cirrus_bit_mask = 1 << 3  # For Landsat 8/9, adjust for others if needed
    mask = qa.bitwiseAnd(cloud_bit_mask).eq(0).And(qa.bitwiseAnd(cirrus_bit_mask).eq(0))
    return image.updateMask(mask)

# Function to apply cloud masking for Sentinel-2
def mask_s2_clouds(image):
    qa = image.select('QA60')
    cloud_bit_mask = 1 << 10
    cirrus_bit_mask = 1 << 11
    mask = qa.bitwiseAnd(cloud_bit_mask).eq(0).And(qa.bitwiseAnd(cirrus_bit_mask).eq(0))
    return image.updateMask(mask).divide(10000)  # Scale reflectance

# Function to get composite for an epoch, with options for dataset
def get_composite(start_date, end_date, dataset='landsat'):
    if dataset == 'landsat':
        collection = ee.ImageCollection('LANDSAT/LC08/C02/T1_L2')  # Landsat 8/9, adjust for older
        # For older Landsat, use 'LANDSAT/LT05/C02/T1_L2' etc., but for simplicity use Landsat 8
        filtered = collection.filterBounds(aoi).filterDate(start_date, end_date).filter(ee.Filter.lt('CLOUD_COVER', 20))
        masked = filtered.map(mask_landsat_clouds)
        composite = masked.median().select(['SR_B3', 'SR_B5']).rename(['green', 'nir'])  # Green B3, NIR B5 for L8
    elif dataset == 'sentinel2':
        collection = ee.ImageCollection('COPERNICUS/S2_SR')
        filtered = collection.filterBounds(aoi).filterDate(start_date, end_date).filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', 20))
        masked = filtered.map(mask_s2_clouds)
        composite = masked.median().select(['B3', 'B8']).rename(['green', 'nir'])  # Green B3, NIR B8
    else:
        raise ValueError("Dataset must be 'landsat' or 'sentinel2'")
    
    return compute_ndwi(composite)

# Function to create water mask (NDWI > threshold for water)
def get_water_mask(ndwi_image, threshold=0.0):
    water = ndwi_image.select('NDWI').gt(threshold)
    return water

# Function to extract shoreline as vector (simplified; uses reduceToVectors)
def extract_shoreline(water_mask):
    # Reduce to vectors; scale depends on dataset (10m for S2, 30m for Landsat)
    vectors = water_mask.Not().reduceToVectors(
        geometry=aoi,
        scale=10,  # Adjust based on dataset
        eightConnected=True,
        labelProperty='shoreline',
        maxPixels=1e9
    )
    return vectors

# Main processing: Collect shorelines for each epoch
shorelines = {}
for start, end in epochs:
    # Use Sentinel-2 for recent years (post-2017), Landsat for earlier
    dataset = 'sentinel2' if int(start[:4]) >= 2017 else 'landsat'
    composite = get_composite(start, end, dataset)
    water_mask = get_water_mask(composite)
    shoreline = extract_shoreline(water_mask)
    shorelines[f'{start[:4]}'] = shoreline
    print(f"Processed epoch: {start[:4]}")

# To calculate change: Example comparing two epochs (extend for all)
def calculate_change(shoreline1, shoreline2):
    # Simple difference: Use distance or intersection
    # For erosion/accretion, one way is to compute distance between lines
    # This is a placeholder; implement DSAS-like transects if needed
    diff = shoreline1.distance(shoreline2, maxError=10)
    return diff

# Example: Change between 2020 and 2025
if '2020' in shorelines and '2025' in shorelines:
    change = calculate_change(shorelines['2020'], shorelines['2025'])
    print("Change calculated")

# Visualization using geemap (optional)
map = geemap.Map()
map.centerObject(aoi, zoom=10)

# Add layers
for year, shoreline in shorelines.items():
    map.addLayer(shoreline, {'color': 'red'}, f'Shoreline {year}')

# If change calculated
# map.addLayer(change, {'min': -100, 'max': 100, 'palette': ['red', 'white', 'green']}, 'Change')

map.addLayerControl()
map  # Display in Jupyter, or map.to_html('map.html') for file

# Export example: Export shoreline to Drive
for year, shoreline in shorelines.items():
    task = ee.batch.Export.table.toDrive(
        collection=shoreline,
        description=f'Shoreline_{year}',
        fileFormat='GeoJSON'
    )
    task.start()

# For turbid water, option to use MNDWI: (Green - SWIR) / (Green + SWIR)
# Adjust bands accordingly: For S2, SWIR=B11 or B12; Landsat B6 or B7
# Modify compute_ndwi to use MNDWI if needed
def compute_mndwi(image):
    mndwi = image.normalizedDifference(['green', 'swir']).rename('MNDWI')
    return image.addBands(mndwi)

# To mitigate tidal variability, use specific seasons, e.g., filterDate to dry season
# Add to filtered: .filter(ee.Filter.calendarRange(6, 8, 'month')) for June-Aug