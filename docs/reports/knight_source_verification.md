# KNIGHT · Northern Lakes — data-source verification (Phase 0)

Date: 2026-12-19. Scope: build spec §5 / §0.5, for Manzala, Burullus, Idku, Maryut and (optional)
Bardawil. Plan: `docs/design/KNIGHT_NORTHERN_LAKES_PLAN.md`.

Method: **local** checks read files and APIs directly from this machine (CLMS caches and mirror,
Google Flood API, GEE). **Web** checks read provider files, catalogues and APIs (lake masks, station
lists, Overpass, ASF search). Anything not confirmed from a primary source is marked
**unverified**. Lake boxes used for coverage tests (W, S, E, N): Manzala 31.78, 31.08, 32.30, 31.45 ·
Burullus 30.35, 31.40, 31.00, 31.62 · Idku 30.08, 31.16, 30.36, 31.34 · Maryut 29.82, 31.05, 30.05,
31.20 · Bardawil 32.65, 31.00, 33.50, 31.25.

## Headline

1. **Only Manzala is in any global lake product** (Lakes_cci, CLMS LSWT, CLMS LWQ). Burullus, Idku,
   Maryut and Bardawil need in-house Sentinel-2 / Landsat processing for water quality and temperature.
2. **No altimetry water-level series exists for any of the five lagoons.** DAHITI has no targets there;
   Hydroweb is unverified. This matches the existing design decision that level is not the signal for
   these shallow lagoons.
3. **InSAR is viable**: COMET LiCSAR frames cover the whole coast, but no ready-made LiCSBAS velocities
   were found, so KNIGHT runs LiCSBAS itself (or ASF HyP3).
4. **Sea level is available** (Copernicus Marine, free account), but at ~6–7 km it is coarse at the inlets.
5. **The named drains are mostly not mapped in OSM.** Outfalls need digitising.

## Per-source results

| Source (spec §5) | Status | Manzala | Burullus | Idku | Maryut | Bardawil | Notes |
|---|---|---|---|---|---|---|---|
| Landsat 5/7/8/9 C2 L2 (GEE) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | L8 → 2026-12-10, L9 → 2026-12-16. Manzala open-water area + WST 1984→2026-11 already in the observatory |
| Sentinel-2 L2A (GEE) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | Manzala NDCI/FAI/turbidity 2015-08→ already built; four-lake study CSVs exist (`docs/studies/nile_delta/`) |
| Sentinel-3 OLCI (GEE) | ⚠️ partial | — | — | — | — | — | `COPERNICUS/S3/OLCI` is **L1 EFR radiance only** (2016-10→2026-12-18): needs our own atmospheric correction (C2RCC/Acolite via CDSE/openEO). For Manzala use CLMS LWQ instead |
| JRC GSW (GEE) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | Latest `JRC/GSW1_4`, record 1984-03 → 2021-12 (no newer version in the catalogue). Fine for the 1984 maximum extent; not for current extent |
| ESA Lakes_cci v3.0.0 | ⚠️ Manzala only | ✅ id 300015220 | ❌ | ❌ | ❌ | ❌ | Mask checked locally (v3.0 `ESA_CCI_static_lake_mask.nc`, v2 CSV). 1992–2023, ~1 km, daily. Which variables Manzala has is **unverified**: metadata codes lwl=2 lwe=2 lswt=0 lic=0 lwlr=0 with no legend found; likely LSWT + LWLR/chl-a/turbidity, but not LWL/LWE. CEDA HTTPS, open, citation required |
| CLMS LSWT (dekadal) | ⚠️ Manzala only | ✅ | ❌ | ❌ | ❌ | ❌ | **Local check** over 9 cached global files: Manzala up to 69 pixels at quality ≥4 in 6/9 dekads, **only in v1.2.1 files** (2023 v1.1.1 files have none); the other four have 0 pixels |
| CLMS LWQ 300 m (NRT, DE Africa mirror) | ⚠️ Manzala only | ✅ | ❌ | ❌ | ❌ | ❌ | **Local check**, tile x021/y011, dekad 2026-08-01: Manzala 2,694 lake pixels (~240 km²), the others 0. Dekad 2026-10-11 not yet on the mirror (normal lag) |
| Sentinel-1 GRD (GEE) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | Manzala S1 open water from 2026-07 already built |
| COMET LiCSAR / LiCSBAS | ⚠️ frames yes, velocities no | ✅ | ✅ | ✅ | ✅ | ✅ | Frames: **058A_05951_141412** (Maryut→Manzala, 2,252 ifgs, 2014-10→2025-06), **167D_05927_101111** (Burullus→Bardawil, →2023-08), 065D_05935_131108 and 131A_05957_110910 (west Delta), 160A_06057_252325 (Manzala E/Bardawil). Only epochs/interferograms/metadata are published; **no LiCSBAS velocity products found** (portal velocity page unverified). UK OGL v3 + Copernicus terms. JASMIN public HTTPS |
| ASF HyP3 InSAR | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | Free Earthdata Login; 8,000 credits/month; 10 credits/job at 80 m, 15 at 40 m |
| Copernicus Marine sea level | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | `SEALEVEL_EUR_PHY_L4_NRT_008_060` (0.0625°, daily, 2022-10→now), `SEALEVEL_EUR_PHY_L4_MY_008_068` (1993→2026-05), `MEDSEA_MULTIYEAR_PHY_006_004` (1/24°, 1987→2026-11). **Free account needed** (not yet in the env file). Coastal cells at the inlets not checked point by point |
| Tide gauges (PSMSL) | ⚠️ historical | Port Said 253: 1923–1946 | — | — | Alexandria 503: 1944–2006 | — | Alexandria II (2088): 2009–2015, not research quality → UHSLC 807. CMEMS in-situ holdings unverified |
| DAHITI | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | Full Africa target list parsed (2,359 rows): **0 targets** in 30.5–31.8°N, 29.3–34°E. Target request possible |
| Hydroweb.next | ❓ unverified | | | | | | STAC/KML connections reset from here; no Delta-lagoon series in searches |
| GPM IMERG V07 (GEE) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 1998-01 → 2026-12-17 |
| CHIRPS v2 / v3 (GEE) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | → 2026-11-30 (v2 ends in 2026, see the open-data roadmap) |
| ERA5-Land (GEE) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | Daily → 2026-12-12, monthly → 2026-11 |
| Google Flood Forecasting API | ⚠️ marginal | 1 gauge | 2 gauges | 0 | 0 | 0 | **Local check** (bbox ±0.1°): Manzala `subhybas_1120034470`; Burullus `subhybas_1120034260`, `subhybas_1121682650`. All are HydroBASINS **virtual** gauges, not quality-verified, in m³/s on drainage sub-basins. Recommend the panel stays **hidden** (spec §6.6) unless verified |
| OpenStreetMap drains | ⚠️ poor | ❌ named drains | ❌ No. 7/8/9, Gharbia | ✅ Edko drain | ✅ Qabrit, Kom el-Kebir, Hod el-Hagar | — | Overpass 2026-12-19: Manzala box has 4,305 waterway ways but only 13 named. Bahr El-Baqar, Hadous, Ramses, Faraskur and El-Serw appear only as locality/road names. **Outfalls must be digitised** |
| GNSS | ⚠️ one station | — | — | — | ✅ ALX2 Alexandria (2001-10→2024-12) | — | NGL open data; the only station in the coastal box |
| Published subsidence (validation) | ✅ | ✅ up to −17 mm/yr (Port Said/Damietta/Manzala, PSI 2015–20) | ❓ | ❓ | ✅ up to −20 mm/yr margins (2021) | — | Gebremichael et al. 2018 (doi:10.1002/2017JB015084): N Delta mean −2.4, up to −8.9 mm/yr. No Burullus/Idku-specific rate found |
| In-situ (Damietta, ADMiR IoT) | pending | | | | | | Needs the field-team contact and data format (spec Q5) |
| GAFRD / MWRI-NWRC | pending | | | | | | Partnership; manual import later |

## Consequences for the plan

- **Phase 1 (Manzala) is unaffected**: every Phase 1 source is available, and Manzala is the one lake
  with external validation (Lakes_cci, CLMS LSWT and LWQ).
- **Phase 2 must not assume external products** for Burullus, Idku and Maryut. Water quality and
  temperature come from in-house Sentinel-2 / Landsat processing (the method already runs for Manzala).
  Without external validation, these lakes stay labelled as relative indicators until Damietta field
  data arrives.
- **Geohazards**: add a LiCSBAS processing step (frames 058A_05951 and 167D_05927 first), validated
  against Gebremichael 2018, the PSI rates and GNSS ALX2. **Credentials needed**: a Copernicus Marine
  account; Earthdata Login (already in `~/.netrc` for PO.DAAC/ATL13, reusable for HyP3).
- **Drains**: a curated outfall list digitised from imagery is required. OSM supports only Idku/Maryut.
- **Water level**: show nothing by default. Optionally file DAHITI target requests and check SWOT
  LakeSP PLD lake ids for the lagoons later.

## Unverified items to close

1. Which Lakes_cci v3 variables exist for Manzala (read one daily file).
2. Whether the COMET portal publishes LiCSBAS velocities for 058A_05951 / 167D_05927.
3. Hydroweb.next coverage (retry from another network).
4. CMEMS in-situ tide-gauge holdings at Port Said / Alexandria.
5. Google Flood gauge thresholds and whether any gauge sits on a channel actually feeding a lake.
