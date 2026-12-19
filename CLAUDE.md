# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repository is

The **KNIGHT · Egypt Northern Lakes Observatory**: a standalone, KNIGHT-branded monitoring app for
Egypt's northern coastal lakes (Manzala → Burullus, Idku, Maryut → optional Bardawil). The current
phase is **Phase 0**, so no app code exists yet. The plan, with its phases, decisions and open
questions, is `docs/design/KNIGHT_NORTHERN_LAKES_PLAN.md`. Source availability per lake is in
`docs/reports/knight_source_verification.md`; check it before relying on any external product.

`legacy/shoreline_toolkit/` is an earlier, separate KNIGHT shoreline/water-quality toolkit
(January 2026, GEE project `knight-484710`). It is reference material only; do not build on it or
wire it into the observatory.

## Relationship to HAPI (binding)

- KNIGHT **reuses the HAPI engine** ([elgabry/hapi](https://github.com/elgabry/hapi)) as a **shared library, pinned in `engine.lock`**.
  Do not copy engine modules into this repo. If engine code needs changing, change it in HAPI
  (keeping its old import paths working and its tests green), then bump `engine.lock`.
- KNIGHT is **not** part of the HAPI Nile interface. It has its own app, port, systemd unit,
  **separate database** (under `data/`, gitignored) and branding. HAPI keeps its own
  `northern_lakes.html` tab unchanged.
- **Address: `https://hapi.africa-admir.org/knight`**, served by its own service behind the HAPI VPS's Caddy (`handle_path /knight*`). All URLs in pages must be relative or prefix-aware (`root_path="/knight"`); never assume the app is at `/`.
- **Access: one shared site password, no accounts** (HTTP Basic over the whole site, any username; `KNIGHT_PASSWORD`), same pattern as HAPI's `HAPI_LIGHT_PASSWORD`. A separate `KNIGHT_ADMIN_PASSWORD` gates admin pages and uploads and fails closed. No page or API route may serve data without the gate.
- HAPI is credited only as "Analytics engine: HAPI (حابي)" in a configurable footer.

## Rules carried over from the HAPI observatory

- **No synthetic data**, ever: no simulated points, fabricated reference samples or infilled months.
  Accuracy assessment and calibration need real reference/field data.
- **Lake geometry governance**: a query AOI is for catalogue discovery only and must never yield an
  analytical area. Areas come from versioned, approved boundaries (current lake, 1984 maximum extent,
  coastal-hazard buffer), and each new boundary is shown to the PI for approval first.
- Water-quality indices are **relative indicators** until calibrated in situ. On these
  sediment-rich lagoons, raw NDCI responds to turbidity, so screen blooms for sediment.
- **Only Manzala** is in Lakes_cci / CLMS LSWT / CLMS LWQ. The other lakes need in-house S2/Landsat
  processing, and none of the lagoons has an altimetry level series.
- **No heavy Earth Engine work on page load**: pages serve pre-computed products only.
- **Secrets** (`GEE_PROJECT_ID`, Copernicus Marine, Earthdata, API keys) live in untracked env
  files or `~/.netrc`. Never print, log or commit them.

## Conventions

- Bilingual EN/AR with full RTL; every label goes in `i18n/*.json`, never hard-coded.
- Branding: KNIGHT primary; NRIAG, University of Damietta and funder logos in `assets/logos/`.
