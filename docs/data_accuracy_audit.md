# EcoTraffic data accuracy and integration audit

## Executive summary

EcoTraffic runs on React/Vite, FastAPI, Pandas, SciPy and SQLite. MySQL is not the active database. The legacy analytics read from `merged_data`; those records are not a validated real-world match and must not be interpreted as measured traffic–pollution evidence. Real Data mode correctly has no eligible verified measured matches.

The provider integrations keep OpenAQ, TomTom Flow and TomTom MOVE data source-separated from the legacy traffic, pollution and matched tables. The active root SQLite database contains 228 Hebbal hourly PM observations for 2026-11-01 through 2026-11-07 (114 each for PM2.5 and PM10), 26 OpenAQ locations, 57 sensors and 284 total hourly/latest observations. TomTom MOVE has zero reports and zero observations. Its target Hebbal report-price request returned HTTP 403, so no report was created and no MOVE tokens were consumed. The root database passes SQLite integrity checking and remains backed up alongside the separate legacy database.

## Existing project and feature findings

| Area | Classification | Evidence and finding |
|---|---|---|
| Database | Verified and working | Runtime storage is SQLite at `evs.db`; initialization and additive schema changes are in `backend/database.py`. The MySQL mention in project documentation describes a possible deployment, not the current runtime. |
| Traffic import | Incorrect historical behavior; correction present | The original import path capped the source at 1,500 rows. The supplied traffic CSV has 8,936 records; 7,436 records were omitted by the cap, not rejected as invalid. The database still contains the original 1,500 traffic rows; a full import was not run. |
| Traffic provenance | Unable to verify | Source is the Kaggle Bengaluru traffic dataset and a GitHub mirror. Collection methodology, whether values are measured or estimated, exact units, licence, and representativeness are not established by the available source files. Values are labelled as source units and unverified. |
| Traffic coverage | Verified from the source file | The CSV contains dates from 2022-01-01 through 2024-08-09 and names eight areas and 16 road/intersection locations. This differs from the shorter study date previously displayed. |
| Pollution data | Demonstration only | The existing 38,880 `synthetic_demo.csv`-derived records are synthetic demonstration data, not ambient measurements. They remain preserved and classified as demonstration data. |
| Legacy matching | Incorrect for research use | Existing merged records were not established using verified station-to-road distances and compatible measurement intervals. `POST /api/process-data` remains disabled with HTTP 409 rather than recreating location-name-only matches. |
| Correlation and summaries | Partially implemented | Pearson/Spearman and matched-data charts calculate from selected `merged_data` rows. New independent summaries read eligible traffic and pollution records without requiring a match; OpenAQ discovered-area daily means require at least 18 distinct hourly observations per sensor-day and are not assigned to a study locality. No machine-learning prediction model exists. |
| Frontend | Partially implemented | React pages use FastAPI responses; provider status, staged Sync Data, draft/applied analysis filters, an explicit Analyze Data action, a location/month coverage view, and hourly/daily/monthly/yearly MOVE analyses are available. The August 2024 survey is now a supplementary dataset in Dataset Management. Existing branding and themes are retained. |
| OpenAQ | Implemented, selected live history verified | Discovery, PM sensor metadata, hourly history, latest observations, pagination, retries, secure server-side credentials and persistence are implemented. The target Hebbal week added 114 provider hourly intervals per PM parameter; daily counts were 5, 9, 13, 16, 24, 24 and 23 for each parameter. Incomplete intervals remain missing. |
| TomTom Flow | Partially implemented | The Traffic Flow client stores current speed/travel-time estimates separately. TomTom Flow does not return vehicle counts or a provider observation timestamp. Collection is blocked until storage terms are confirmed and verified road-segment coordinates are available. |
| TomTom MOVE | Implemented, entitlement blocked | Area Analytics pricing, asynchronous report lifecycle, token guards, dedicated storage, multi-interval local analysis, coverage summaries, a separate CSV export, and geometry/time matching are implemented. A fresh one-day Hebbal quote returned HTTP 403; the earlier seven-day quote did also. No report was created and no tokens were consumed. Account entitlement, Bengaluru coverage, remaining allowance and retention terms remain unverified. |
| Geographical matching | Partial and explicitly gated | GBA 2025 polygons were spatially checked against stored project anchors. Hebbal ward 56, Whitefield ward 38 and Yeshwanthpura ward 64 are enabled; the user explicitly approved Indiranagar/Hoysala Nagara Central ward 9, Jayanagar/Byrasandra ward 7, Koramangala/Kormangala East ward 28 and M.G. Road/Ashokanagar ward 25 as proxies. Electronic City Phase 1 and Silk Board have no approved MOVE report boundary. The Hebbal CPCB station is in Bhoopasandra ward 57, outside Hebbal ward 56; it is not matched. |
| Time alignment | Implemented for eligible MOVE data, no present pairs | MOVE and OpenAQ intervals retain local/UTC time. Hourly matching requires exact UTC interval starts and one-hour OpenAQ periods. Daily matches use local calendar dates and require at least 18 distinct hourly observations per station-day. No matching occurs by locality name or interpolation. |
| Reports and exports | Split by source | Historical MOVE exports preserve provider metrics and selected analysis intervals. Legacy vehicle-volume exports are retained for demonstration-mode data only; no MOVE/pollution report is generated without compatible stored observations. |

## Traffic-source findings

- Source attribution in the repository: Kaggle's “Bangalore City Traffic Dataset” and the GitHub mirror noted in `docs/data_sources.md`.
- The existing 1,500-row count is the result of a cap, not a validated acceptance/rejection process. The remaining 7,436 source rows were not proven invalid.
- The source CSV spans 2022-01-01 to 2024-08-09. It contains daily dates, area names, road/intersection names and a traffic-volume field. It does not document a reliable physical unit or collection interval beyond the dated records.
- The eight retained study areas are Hebbal, Indiranagar, Jayanagar, Koramangala, M.G. Road, Whitefield, Yeshwanthpur and Electronic City. Their road labels are preserved; the current locality coordinates are not treated as exact segment coordinates.
- Same-area/same-date rows with different road names are distinct observations and must not be collapsed as duplicates.
- Whether values represent actual counts, estimates or transformed data, the original collection process, the licence, outliers, and completeness require confirmation from the dataset publisher before research claims.
- The corrected ingestion helper can import road-level rows idempotently; the complete 8,936-row import was deliberately not run and existing rows were not replaced.

## OpenAQ integration and limitations

- The client uses official API v3 endpoints: station discovery, sensors by location, hourly sensor observations and latest observations by location.
- Discovery searches up to 25 km from central Bengaluru to find candidate locations. This search radius is discovery scope only; it is not an approved match radius for traffic correlation.
- PM2.5/PM10 sensor IDs, provider, coordinates, units, reported first/latest dates and API coverage metadata are stored. Coverage percentages are exposed as provider metadata, not treated as proof of continuous daily coverage.
- Hourly observations are provider precomputed hourly values. The observation interval, UTC/local timestamps and retrieval timestamp are stored separately. Latest readings use the provider's observation timestamp; retrieval time is not substituted.
- The OpenAQ API does not expose a measurement ID for every hourly result; the database field remains nullable. Idempotency uses sensor ID, provider interval start and record kind.
- OpenAQ requires attribution and users must review the underlying data provider's licence terms. OpenAQ's terms disclaim completeness/accuracy guarantees. Sources: [OpenAQ API documentation](https://docs.openaq.org/api), [OpenAQ terms](https://docs.openaq.org/about/terms).
- A prior live discovery in this project found 26 Bengaluru-area locations and 57 PM sensors (29 PM2.5, 28 PM10). These metadata results do not establish continuous measurements or traffic-location matches. A previous OpenAQ credential was exposed in an earlier tool result; whether the credential currently configured in `.env` is a rotated replacement was not verified. The authorized import in this task used the currently configured credential through the existing service and did not reveal its value.
- The target-period data was imported through the existing OpenAQ hourly service for the Hebbal KSPCB PM2.5/PM10 sensors. Missing intervals are retained as gaps rather than filled. The station-history daily response covered 2026-11-03 through 2026-11-07 for both PM parameters, with OpenAQ and XKDR sources and existing same-station de-duplication.
- The stored OpenAQ catalog has 26 geolocated locations, 28 PM10 sensors across 18 stations and 29 PM2.5 sensors across 22 stations. Sensor metadata spans 2016-03-21 through 2026-12-05 for PM10 and 2017-02-12 through 2026-12-05 for PM2.5; metadata availability does not prove complete observed coverage. The database has 28 latest records per pollutant plus the 114 hourly observations per pollutant imported for the target week. No verified road-segment mappings exist.

## TomTom integration and limitations

- Traffic Flow API v4 returns speed, free-flow speed, travel time, confidence and closure status for the road fragment nearest a WGS84 point. It does not return a vehicle count and cannot be substituted for `vehicle_count`.
- The response does not provide a provider observation timestamp. The implementation stores the request/retrieval timestamp in its own field and leaves provider-observed time unset.
- TomTom values are classified `estimated_modelled`, kept in a dedicated table, and excluded from existing measured-count analyses.
- No verified road coordinates are configured. The collector refuses to make a request until such coordinates are recorded.
- TomTom storage is disabled by default. Confirm the terms attached to the user's account/API plan before enabling persistent storage; `TOMTOM_STORAGE_ENABLED=true` is an explicit opt-in, not a legal determination.
- Traffic Stats offers separate historical analysis products, but no Traffic Stats entitlement, route definition, Bengaluru coverage, or compatible count metric was verified for this project. No historical vehicle counts are claimed.
- Area Analytics documentation uses a MOVE Portal API key as a query parameter and provides report-price, report-create, report-details, GeoJSON-results and hourly/daily aggregation endpoints. It documents global historical data from 2018-01-01 through two days before the current date and a maximum 100,000 tokens per report. The price endpoint does not expose remaining account allowance.
- The authorized MOVE price check for Hebbal ward 56 and 2026-11-01–2026-11-07 returned HTTP 403. No quote, report or observations were returned; no report tokens were consumed and no paid plan was activated. The user confirms an active trial and permitted retention, but the account's remaining token allowance and API product entitlement could not be verified.
- The GBA 2025 ward 56 polygon is published by OpenCity with source attribution to the Greater Bengaluru Authority and CC0-1.0 terms. The Hebbal KSPCB monitor at 13.029152, 77.585901 is contained by GBA ward 57 (Bhoopasandra), not ward 56. Consequently, the 228 Hebbal hourly PM observations are not spatially compatible with this MOVE report area and were not matched.
- Local result filters support location, local dates, aggregation and provider metric; the shared frontend filters do not trigger upstream report creation. A separate MOVE CSV preserves the provider fields and source classification.
- Source: [TomTom Flow Segment Data](https://docs.tomtom.com/traffic-api/documentation/tomtom-maps/v1/traffic-flow/flow-segment-data), [TomTom Traffic Stats market coverage](https://docs.tomtom.com/traffic-stats/documentation/product-information/market-coverage).

## Nine-location MOVE and pollution coverage

Coverage was checked against the active project-root `evs.db` and OpenCity-published GBA 2025 ward polygons. The locality anchors are the existing study-map coordinates, except Electronic City, where an OpenStreetMap Electronics City Phase 1 place point was used only to test whether the GBA layer contains that point. The point-in-polygon check found zero OpenAQ station locations inside each of the seven approved ward polygons.

| Study location | GBA ward candidate | Boundary decision | OpenAQ station locations inside candidate | Target-week hourly PM rows inside candidate | MOVE reports / observations | Coverage outcome |
|---|---|---|---:|---:|---:|---|
| Hebbal | Hebbal, ward 56 | Enabled; anchor contained | 0 | 0 | 0 / 0 | The only imported hourly station is in ward 57, Bhoopasandra; MOVE price check returned HTTP 403. |
| Indiranagar | Hoysala Nagara Central, ward 9 | User-approved proxy; stored anchor is not in the exact-named Indiranagar ward | 0 | 0 | 0 / 0 | Proxy approved for coverage; MOVE access is unverified. |
| Jayanagar | Byrasandra, ward 7 | User-approved proxy | 0 | 0 | 0 / 0 | Proxy is based on containment of the stored locality anchor; MOVE access is unverified. |
| Koramangala | Kormangala East, ward 28 | User-approved proxy | 0 | 0 | 0 / 0 | Proxy is based on containment of the stored locality anchor; MOVE access is unverified. |
| M.G. Road | Ashokanagar, ward 25 | User-approved proxy | 0 | 0 | 0 / 0 | Proxy is based on containment of the stored locality anchor; MOVE access is unverified. |
| Whitefield | Whitefield, ward 38 | Enabled; anchor contained | 0 | 0 | 0 / 0 | No OpenAQ monitor point is inside the selected polygon; MOVE access is unverified. |
| Yeshwanthpur | Yeshwanthpura, ward 64 | Enabled; anchor contained | 0 | 0 | 0 / 0 | No OpenAQ monitor point is inside the selected polygon; MOVE access is unverified. |
| Electronic City | None | No verified boundary in the GBA 2025 ward layer | Not assessed | Not assessed | 0 / 0 | The Phase 1 OSM place point is outside all contained GBA wards; user requested it remain disabled. |
| Silk Board | None | No verified, approved study boundary configured | Not assessed | Not assessed | 0 / 0 | The stored study point is retained, but is not used to infer a ward polygon or request MOVE data. |

Across the Hebbal target period (2026-11-01 through 2026-11-07), OpenAQ has 114 hourly values for each of PM2.5 and PM10 (228 combined); per-pollutant daily counts are 5, 9, 13, 16, 24, 24 and 23. The station-history service's OpenAQ/XKDR daily view has coverage on 2026-11-03 through 2026-11-07, but it is not a station-in-polygon match. The Hebbal station's coordinates are outside ward 56, so neither series can be paired to hypothetical ward-56 MOVE traffic. No alternative period with retrieved MOVE traffic was available. All nine MOVE report counts and observation counts therefore remain zero; the target maximum of 168 hourly intervals is theoretical and none were retrieved.

## Database and matching design

The existing tables (`traffic_data`, `pollution_data`, `merged_data`, `locations`, `data_imports`) remain intact. Additive tables store OpenAQ locations, sensors, observations, source sync history, source-cited road-segment coordinates, TomTom Flow responses, MOVE report metadata and MOVE aggregated observations. Unique keys prevent duplicate OpenAQ and MOVE interval records. No existing records are deleted or reclassified by provider import.

Provider readings are not yet matched because:

1. The source traffic values are unverified and lack documented units.
2. Existing location coordinates are demonstration area points, not verified road-segment positions.
3. There is no approved station-to-road distance mapping.
4. TomTom Flow supplies modelled speed/travel time rather than vehicle counts.

Consequently, no provider data currently feeds legacy dashboard correlations or hotspots. The separate MOVE association endpoint only accepts OpenAQ station coordinates contained by an enabled report polygon and matching time intervals; it returns no result until genuine MOVE observations and compatible pollution intervals exist. The system reports this limitation rather than generating substitute matches.

No automatic station-to-road distance threshold is currently applied. A distance-only match would be misleading without verified road-segment and monitor-site coordinates and local exposure context. Until a documented, reviewed mapping policy is approved, candidate pairs remain unmatched rather than being assigned by name or broad city radius.

## Root cause of empty Real Data dashboard

The reported Real Data selection (Hebbal, 2026-10-22 through 2026-11-22) was investigated against the current SQLite database and provider configuration. The result is not a chart-rendering failure:

1. `backend/config.py` reads provider credentials from process environment or the project-root `.env`. Both OpenAQ and MOVE credentials are configured without exposing their values; outbound provider requests are enabled. MOVE storage and trial-confirmation gates remain false.
2. The active database is the project-root `evs.db`, not `backend/evs.db`. It contains 26 OpenAQ locations, 57 sensors and 284 observations (228 hourly target-week records and 56 latest records). It contains no TomTom MOVE reports or observations, no verified TomTom road segments and no TomTom Flow observations.
3. `/api/dashboard/summary` reads `merged_data`. In Real Data mode, `mode_clause()` requires both linked source records to have `data_classification='verified_measured'`. The database has 1,500 unverified traffic rows, 38,880 demonstration pollution rows and 1,500 legacy merged rows; none qualify as a verified measured match.
4. Legacy traffic spans 2022-01-01–2022-06-10 and synthetic pollution spans 2024-01-01–2024-06-28. The separately stored OpenAQ target-week observations do not populate the legacy matched tables.
5. The Hebbal monitor's coordinates are outside ward 56. Seven locations have point-contained, enabled ward boundaries (including four explicitly approved proxies); Electronic City and Silk Board remain unconfigured. No locality-name-only match is permitted.

The dashboard uses TomTom MOVE as its primary historical traffic view, separates editable draft filters from applied analysis filters, and supports automatic/hourly/daily/monthly/yearly local analysis intervals. The August 2024 survey is available only in Dataset Management as a supplementary vehicle-count dataset. The MOVE coverage endpoint reports locally stored observations and distinguishes locations not yet requested from locations without a verified boundary; it does not infer provider availability from missing local records. The one-day Hebbal price check returned HTTP 403, so no MOVE report or token use occurred.

**MOVE authentication/product access remains unverified.** A prior OpenAQ credential exposure was documented; the current credential was used through the existing OpenAQ service without revealing it. The MOVE key is loaded from the project-root `.env`, but the one-day Hebbal price request received HTTP 403. No token balance lookup, report creation, or allowance-expanding request was made.

## Backups and modified files

A verified backup of both SQLite files was created at `backups/move-pre-followup-20261206-134915`; the active root database and separate legacy database were preserved. The active database currently passes `PRAGMA integrity_check` with `ok`. The application changes are additive; no database observations were deleted or rewritten.

Modified or added implementation files:

- `backend/config.py`, `backend/database.py`, `backend/main.py`
- `backend/services/provider_http.py`, `backend/services/openaq_service.py`, `backend/services/tomtom_service.py`, `backend/services/tomtom_move_service.py`, `backend/services/tomtom_move_matching.py`, `backend/services/provider_storage.py`
- `backend/tests/test_provider_services.py`, `.env.example`
- `frontend/src/main.jsx`
- `README.md`, `docs/provider_integration.md`, `docs/data_accuracy_audit.md`, `docs/project_progress.md`

## Setup and verification

Provider credentials are read from process environment or the project-root `.env`. Do not overwrite an existing credentials file with `.env.example`. Automatic collection defaults off. Manual report operations are restricted to local-host requests; remote-user authentication is not implemented. MOVE report creation additionally requires explicit storage and trial gates and a fresh quote that does not exceed the operator-confirmed trial balance. See `README.md` and `docs/provider_integration.md` for the setup and endpoint workflow.

Validation: the full backend suite passes (53 tests), the frontend production build succeeds, and Python compilation succeeds. OpenAQ hourly target-week retrieval completed through the existing client. TomTom MOVE quote/access remains blocked by HTTP 403; TomTom Flow collection remains unavailable without verified road-segment coordinates and account retention review.
