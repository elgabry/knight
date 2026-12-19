# KNIGHT · Egypt Northern Lakes Observatory — implementation plan

Status: **APPROVED IN PART** (2026-12-19). Decided: **separate KNIGHT DB**; **shared site password (no accounts)**; **served at hapi.africa-admir.org/knight**; **keep the existing HAPI
`northern_lakes.html` tab** (HAPI nav unchanged); **Phase 0 started**. Remaining questions in §4
(items 3–7) are still open. No KNIGHT app code written yet.
> **Repository note (2026-12-19):** KNIGHT now lives in its own repository (`elgabry/knight`). The
> `apps/northern_lakes/`, `config/` and `data/northern_lakes/` paths in §2 are relative to this repository,
> and the HAPI engine is consumed as a pinned dependency (`engine.lock`), not copied. §1 describes what
> exists in the HAPI engine repository.

Spec: "KNIGHT · Egypt Northern Lakes Observatory — Build Spec" (§0.1 asks for this plan first).

## 1. What already exists in this repo

The spec assumes a fresh build. In fact a governed Manzala engine has been running since
August 2026, and most of phase 1's data layer exists.

| Area | Existing | Where |
|---|---|---|
| Lake registry | Manzala only (`enabled: true`); Burullus/Idku/Maryut not configured | `config/northern_lakes.yaml`, `lake_zones.yaml`, `lake_drain_outlets.yaml` |
| Geometry governance | Query AOI (`QUERY_AOI_ONLY`, analytics prohibited) → provisional monitoring boundary v1 (2017–2025 multi-year water/wetland envelope, checksummed, with uncertainty raster) → authoritative boundary `PENDING_EXTERNAL_APPROVAL` | `build_manzala_provisional_boundary.py`, `build_manzala_boundary_qc.py`, `data/lakes/manzala/boundaries/` |
| Schema | 10 `lake_*` tables (observation, zone, zone metric, field station/sample, raster asset, alert, processing run…) | `core/db/schema.sql` |
| Analytics | boundary, indices (NDCI/FAI/turbidity/vegetation), comparisons, processor | `core/analytics/lakes/`, `core/lakes/` |
| Manzala data (in the Nile DB) | Landsat open-water area + WST 1984-04→2026-11 (498 months); S2 NDCI/FAI/turbidity/open-water/vegetation-candidate 2015-08→2026-12 (139 months); S1 open water 2026-07→; ERA5 forcing (4 months); 620 raster assets (74 current) | `data/inwo_observatory.sqlite` `lake_*` |
| API | 17 read endpoints incl. tiles, identify, field samples, drains | `core/api/lakes.py` |
| UI | `northern_lakes.html` — a **tab inside the HAPI Nile dashboard**, partly bilingual | `core/api/static/` |
| Daily production | systemd `inwo-manzala-daily.timer` 06:00 Cairo | `scripts/run_manzala_daily_production.sh` |
| Four-lake research | Landsat annual turbidity 2000→, S2 monthly, interventions timeline (study package — reference only, not wired into services) | `docs/studies/nile_delta/`, `scripts/study_delta_*.py` |
| Bloom logic (spec §6.3) | Sediment-screened bloom fraction + hotspots (Nasser/Wadi Halfa work) | `scripts/build_water_quality.py`, `core/api/quality.py` |
| Logos | NRIAG, ADMiR present; KNIGHT, Damietta, funder missing | `assets/` |

**Live problem to fix first:** Manzala daily production has been blocked since 2026-12-07
(the 03:25 basin update holds the shared lock past 06:00; the basin run also fails daily on a
GERD SAR timeout; the Nile GEE project hit its non-commercial quota today). Newest
Manzala data is from 2026-12-06.

## 2. How the spec maps onto the real structure

The stack is **FastAPI + dependency-free static HTML/SVG + MapLibre**, SQLite, GEE builders writing
committed CSVs/COGs. No React, no Dash. The KNIGHT app follows the same pattern.

```
apps/northern_lakes/
  app.py               # own FastAPI app; own port (proposed :8010); no HAPI routers mounted
  static/              # KNIGHT pages: home, atlas, quality, drains, hazards, hydromet, field, bulletins, knowledge
  theme/knight.css     # own palette/fonts; logos served from assets/knight/
  i18n/en.json, ar.json  # all labels; dir="rtl" switch; no hard-coded strings
config/knight_lakes.yaml        # branding flags (HAPI credit on/off, cross-link off), lakes list, thresholds
config/aoi/northern_lakes/<lake>_{current,max1984,hazard_buffer}_v<N>.geojson
core/lakes/, core/analytics/lakes/   # existing engine, made basin-agnostic (DB path parameter) — no import-path breaks
core/ingestion/{copernicus_marine,licsar}.py   # new clients, phase 2
pipelines/northern_lakes/       # → scripts/knight_*.py, matching repo convention
data/northern_lakes/            # gitignored: knight_lakes.sqlite, rasters, bulletins
```

- **Separation:** own process, own systemd unit, own DB. Reuses `core/` as a library; imports
  nothing from `core/api/app.py`. A KNIGHT crash cannot affect :8002 and vice versa.
- **Storage namespace:** new `data/northern_lakes/knight_lakes.sqlite` with the existing `lake_*`
  schema, selected by a `KNIGHT_DB` env var through the same resolver pattern as `core/basin.py`.
  Manzala's existing rows are copied in once (read-only source); the daily job is then repointed.
- **No GEE on page load:** pages read pre-computed DB rows and COG tiles only (same rule as Hapi LIGHT).
- **Geometries (spec §2):** "current lake" = the existing approved provisional boundary v1 for
  Manzala; "historical max 1984" and "coastal-hazard buffer" are new, built from JRC GSW +
  manual review, versioned, and **shown for your approval before any analytics use them**. The
  existing rule stays: analytics never run on a query AOI.
- **Data honesty:** existing project rules apply — no synthetic data, uncalibrated indices labelled
  as relative indicators, gaps shown as gaps, every chart carries source/date range/version.

## 3. Phases

**Phase 0 — prerequisites (before KNIGHT code)**
1. Unblock Manzala daily production (lock wait/reschedule; GERD SAR timeout; GEE quota).
   Recommend a **separate GEE project for KNIGHT** so it doesn't compete with the Nile quota.
2. Verify data sources (spec §5 / §0.5) and record results in `docs/reports/knight_source_verification.md`:
   Lakes_cci and CLMS LWQ/LSWT mask coverage per lake; LiCSAR frames over the Delta coast;
   Copernicus Marine access (needs an account/credential — not in the env file yet); DAHITI/SWOT
   coverage (likely none for <2 m lagoons — level is not the signal here); OLCI in GEE is L1
   radiance only, so OLCI water quality would come from CLMS LWQ instead; Google Flood gauges near
   the Delta (likely none → panel hidden); OSM drain coverage.

**Phase 1 — Manzala MVP** (accept: open app, switch EN/AR, browse 1984→now change, see current WQ)
1. App shell: `apps/northern_lakes/app.py`, theme, EN/AR with RTL, header language switch, logo slots
   with placeholders, configurable HAPI footer credit. HAPI nav untouched.
2. KNIGHT DB + one-time Manzala copy; `core.lakes` repository takes a DB path.
3. Home (status card: area, Δ vs 1984 and last year, latest WQ, alerts).
4. Water Quality: the existing S2 series/maps + anomaly vs multi-year monthly baseline; bloom
   alert reusing the sediment-screened logic; thresholds per lake in config.
5. Lake Change Atlas, first cut: **open-water area 1984→now** (already in the DB) and annual
   water/non-water maps with year swipe. The full 6-class map (fish ponds, vegetation, reclaimed,
   urban) needs a classifier **and real reference points** for the accuracy assessment — see open
   question 7. It lands at the end of phase 1 or early phase 2, depending on reference data.
6. Events timeline from `interventions_research.json` (sourced), moved into config.

**Phase 2 — Burullus, Idku, Maryut + hazards**
Add lakes by config only (requires generalising the Manzala-named boundary/QC scripts to
`--lake`); provisional boundaries for each, for your approval. Drains & pollution (outfall list
is currently empty and pending approval), coastal geohazards (LiCSAR/HyP3 velocity, Copernicus
Marine sea level, relative SLR, shoreline/inlets, low-elevation exposure with DEM caveats),
hydro-met.

**Phase 3 — field data, bulletins, knowledge**
Upload (login required) into the existing `lake_field_*` tables, match-ups ±1–3 days with R²/RMSE/n,
IoT stub endpoint, bilingual monthly PDF bulletin, downloads (COG/CSV/GeoJSON), read-only JSON API,
story maps; optional Bardawil.

## 4. Decisions needed from you

1. **Existing HAPI tab** `northern_lakes.html`: leave it as-is in HAPI (nav unchanged, recommended
   for now), or retire it once KNIGHT is live (that changes HAPI's nav)?
2. **Separate DB** (recommended, per spec §4) vs KNIGHT reading the Nile DB read-only (faster, but
   mixes namespaces). If separate: OK to repoint the Manzala daily job to it after the copy?
3. **Refactor:** OK to make `core/lakes` + `core/analytics/lakes` take a DB path and lake id
   instead of assuming Manzala (old imports kept working, HAPI tests run before/after)?
4. **Address — DECIDED 2026-12-19: `https://hapi.africa-admir.org/knight`** (a path on the HAPI domain, not a subdomain). Deployment: KNIGHT runs as its OWN service on the HAPI VPS, bound to localhost on its own port (proposed 8090; 8010 for local dev); the existing Caddy site adds a `handle_path /knight*` → `reverse_proxy 127.0.0.1:8090` block ahead of HAPI's catch-all. The app must be prefix-safe (FastAPI `root_path="/knight"`, relative asset/API URLs) and carries its own password gate, independent of HAPI's. A KNIGHT crash leaves HAPI untouched, and vice versa. **Access: DECIDED 2026-12-19 — one shared site password, no accounts**, the same pattern as HAPI's public site: HTTP Basic auth over the whole site (any username, only the password checked), set via an env var (`KNIGHT_PASSWORD`), plus a separate operator password (`KNIGHT_ADMIN_PASSWORD`) for admin pages and field-data uploads (spec §6.7). Both live in the untracked env file, never in the repo.
5. **GEE project** for KNIGHT (separate from the Nile project?) and a Copernicus Marine account.
6. Spec open questions 2–6 (logos/colours, Arabic name, Bardawil, Damietta contact, HAPI credit).
7. **Reference points** for classification accuracy: will the Damietta team or NRIAG label them, or
   should I build a labelling tool for you to label from high-res imagery? (No synthetic points.)
