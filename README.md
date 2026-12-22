# KNIGHT · Egypt Northern Lakes Observatory

**KNIGHT** (Knowledge-base for NIle Geo-Hazards Tackling) is an Italy–Egypt cooperation project,
"Strengthening resilience to geo-hazards and climate challenges along the Nile corridor" (24 months from
January 2025). It is coordinated by OGS (National Institute of Oceanography and Applied Geophysics,
Italy) with NRIAG/ADMiR, Damietta University, DIA – University of Trieste, Shoreline soc. coop. and the
Municipality of Lignano Sabbiadoro, with the support of the Regione Autonoma Friuli Venezia Giulia.

This repository holds the **Egypt Northern Lakes Observatory**, NRIAG/ADMiR's contribution to KNIGHT's
wetland and lagoon monitoring: a monitoring and knowledge platform for Egypt's northern coastal lakes. It turns open satellite, climate and in-situ data into
maps, time series, alerts and bulletins on:

- lake shrinkage and change (reclamation, fish farms, vegetation, dredging)
- water quality and pollution from agricultural and municipal drains
- coastal geohazards: land subsidence, sea-level rise, shoreline change, storm surge
- hydro-meteorological extremes affecting the lakes

Lakes: **Manzala** (phase 1), **Burullus, Idku, Maryut** (phase 2), **Bardawil** (optional, phase 3).

> Status: **Phase 0** (prerequisites and data-source verification). No observatory app code yet.
> See [`docs/design/KNIGHT_NORTHERN_LAKES_PLAN.md`](docs/design/KNIGHT_NORTHERN_LAKES_PLAN.md) and
> [`docs/reports/knight_source_verification.md`](docs/reports/knight_source_verification.md).

## Analytics engine

KNIGHT runs on the open-source **HAPI (حابي)** water-observatory engine
([elgabry/hapi](https://github.com/elgabry/hapi)): its lake analytics, ingestion clients and
Earth Engine access. The engine is used as a shared library, not copied. The exact engine commit is
pinned in [`engine.lock`](engine.lock), and KNIGHT keeps its own database, outputs and branding.

## Data principles

- **Real observations only.** No synthetic or simulated data anywhere in the pipeline or the UI.
- Satellite water-quality indices are **relative indicators** until calibrated against in-situ data.
- Gaps stay gaps; every map and chart states its source, date range and processing version.
- Lake boundaries are versioned and approved before any area is computed from them.

## Repository layout

```
docs/          plan, verification reports, methods
config/        lake registry, versioned AOIs (config/aoi/northern_lakes/)
assets/logos/  KNIGHT, NRIAG, Damietta and funder logos
engine.lock    pinned HAPI engine commit
legacy/        the earlier KNIGHT shoreline / water-quality toolkit (Jan 2026), kept for reference
```

## Licence

- **Software** (this repository): MIT. See [LICENSE](LICENSE).
- **Published data products** (maps, time series, CSV downloads): © NRIAG / ADMiR, KNIGHT project,
  [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Commercial use needs written
  permission from ADMiR (admir@africa-admir.org).
- **Source satellite data** keep their own terms, and their notices must travel with the products:
  "Contains modified Copernicus Sentinel data 2015–<year>" (Copernicus data policy, free, full and
  open) and "Landsat Collection 2 Level-2 data courtesy of the U.S. Geological Survey" (public domain).

The full bilingual terms are served by the site at `terms.html`
([apps/northern_lakes/static/terms.html](apps/northern_lakes/static/terms.html)).

## Running the observatory (Phase 1: Lake Manzala)

```bash
scripts/fetch_engine.sh                                   # HAPI engine at the commit in engine.lock -> engine/hapi
python scripts/build_knight_db.py --source <HAPI>/data/inwo_observatory.sqlite   # -> data/knight_lakes.sqlite
python scripts/render_knight_maps.py                      # -> data/maps/ (web overlays + manifest + boundary)
KNIGHT_PASSWORD=... uvicorn apps.northern_lakes.app:app --port 8090
python -m pytest tests -q
```

`build_knight_db.py` copies the governed HAPI Manzala records verbatim (foreign-key and integrity
checked; nothing computed or infilled). The processing ledger is kept schema-only. Map rendering
needs GDAL/rasterio and runs on-prem; the web server only serves the rendered files.

Product rules shown on the dashboard: indices are relative indicators, not laboratory
concentrations; months under 90% valid pixels are drawn hollow and never used as headline values;
months without a valid observation are gaps; Landsat and Sentinel-2 areas are separate records.
