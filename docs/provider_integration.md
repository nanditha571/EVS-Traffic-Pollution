# Provider integration

## Configuration

Store provider credentials in the project-root `.env` file; it is ignored by Git. Do not overwrite an existing credentials file with `.env.example`. The provider client also accepts process environment variables, which take precedence over values in the project-root `.env`.

```dotenv
OPENAQ_API_KEY=
TOMTOM_API_KEY=
TOMTOM_STORAGE_ENABLED=false
TOMTOM_MOVE_PORTAL_KEY=
TOMTOM_MOVE_STORAGE_ENABLED=false
TOMTOM_MOVE_TRIAL_CONFIRMED=false
PROVIDER_API_REQUESTS_ENABLED=false
DATA_COLLECTION_INTERVAL_MINUTES=60
AUTO_COLLECTION_ENABLED=false
APP_TIMEZONE=Asia/Kolkata
```

The previously exposed OpenAQ key must be rotated before it is used again. The integration reads provider values from the project-root `.env`. Once safe credentials are stored, set `PROVIDER_API_REQUESTS_ENABLED=true` to allow outbound provider requests. Leave `AUTO_COLLECTION_ENABLED=false` until manual synchronization succeeds. SQLite URLs with relative paths resolve from the project root, regardless of the backend's current working directory.

Manual provider operations accept requests only from the local application host. This prototype does not implement remote-user authentication for provider controls.

TomTom Flow responses are persisted only when the account terms have been checked and `TOMTOM_STORAGE_ENABLED=true` is set. This setting does not establish that a specific account licence permits retention.

## OpenAQ

Dataset Management provides:

1. **Test OpenAQ** — checks authenticated API access without returning credentials.
2. **Discover Bengaluru stations** — searches the API's 25 km discovery radius, then retrieves PM2.5/PM10 sensors and source metadata.
3. **Fetch latest readings** — stores provider timestamps and a separate retrieval timestamp.
4. **Import selected hourly dates** — imports all discovered PM sensors for a local-calendar range of at most 366 days. The backend paginates results and stores provider intervals, units, IDs, and coordinates when present.
5. **Sync Data** — runs authentication, discovery, latest retrieval and selected-range hourly import in sequence, showing stage progress and received/inserted counts. TomTom collection is attempted only when storage is enabled and verified road-segment coordinates exist; incomplete steps report their error and stop the sequence.

The corresponding API routes are under `/api/providers/openaq/`. Raw provider observations are stored in `openaq_observations`, not `pollution_data` or `merged_data`. Repeated requests are idempotent by sensor, interval and record kind.

Station metadata coverage is not a guarantee of complete measurements. Independent summaries of the discovered Bengaluru-area stations use a daily mean only when at least 18 distinct local hourly observations are present for a sensor-day. Discovery is limited to a 25 km radius around central Bengaluru; these values are explicitly unassigned and are not used in location-specific comparisons or correlations.

## TomTom

`TomTomClient` calls the official Flow Segment Data API v4 on the backend. It records current speed/free-flow speed and travel-time estimates, confidence, road-closure status and segment geometry. It does not create vehicle counts and it does not fabricate a provider observation timestamp.

Collection requires rows in `study_road_segments` with source-cited WGS84 coordinates and a verified coordinate description. No coordinates are seeded because the existing locality coordinates are not exact road locations. Until verified road segments are supplied, `/api/providers/tomtom/collect` returns HTTP 409 without making a provider request. There is intentionally no automatic station-to-road distance threshold; candidate matches require a reviewed spatial policy and site-specific context.

The separate dashboard Congestion Analysis metric uses `clamp(100 × (1 − current_speed / free_flow_speed), 0, 100)` when free-flow speed is positive, and displays speed in km/h. It is based on stored current-flow snapshots and never reports vehicle counts or historical traffic.

The separate TomTom Traffic Stats product is not enabled. Historical route statistics require an entitled account, verified route geometry, and confirmation of Bengaluru product coverage; they are not interchangeable with historical vehicle counts.

### TomTom MOVE Area Analytics

The separate `TomTomMoveClient` uses `TOMTOM_MOVE_PORTAL_KEY` (with `TOMTOM_MOVE_API_KEY` as an alternate setting) and the official `https://api.tomtom.com/areaanalytics` endpoints. It does not reuse or replace the existing `TOMTOM_API_KEY` Flow credential.

Dataset Management exposes a quote, report creation, report-status polling, and aggregated result retrieval. Quotes use `POST /reports/price`; report creation uses `POST /reports`; status is read from `GET /reports/{id}`; results are retrieved from `/reports/{id}/results` and `/results/{featureId}/aggregated`. Hourly and daily result intervals preserve TomTom's local calendar timestamp and a derived UTC timestamp. Stored observations are unique by location, boundary, aggregation, and UTC interval. MOVE congestion remains TomTom's percentage increase in travel time against the lowest completely fluid travel times; it is not converted into vehicle counts or equated with the Flow speed-based index.

The public API documents report pricing but not the account's remaining token balance. An operator must check the MOVE Portal and enter the remaining trial tokens before report creation; the backend refuses a request whose fresh quote exceeds that entered balance. `TOMTOM_MOVE_TRIAL_CONFIRMED=true` and `TOMTOM_MOVE_STORAGE_ENABLED=true` are separate, explicit gates. Set neither until an active trial, sufficient allowance, and the account-specific data-retention terms have been verified. This integration never subscribes to a paid plan or enables scheduled MOVE reports.

The GBA 2025 ward layer published by OpenCity (source: Greater Bengaluru Authority; CC0-1.0) is used only where the stored locality anchor is spatially contained by the selected ward and the proxy has been approved. Hebbal ward 56, Whitefield ward 38, and Yeshwanthpura ward 64 are enabled. The user explicitly approved these point-contained proxies: Indiranagar → Hoysala Nagara Central ward 9 (not the exact-named Indiranagar ward), Jayanagar → Byrasandra ward 7, Koramangala → Kormangala East ward 28, and M.G. Road → Ashokanagar ward 25. Electronic City and Silk Board have stored study points but no verified, approved MOVE report boundary. A report's inclusion of a locality is not, by itself, a validated CPCB-station match.

Local report-operation routes: `POST /api/providers/tomtom-move/price`, `POST /api/providers/tomtom-move/reports`, `GET /api/providers/tomtom-move/reports/{id}`, and `GET /api/providers/tomtom-move/reports/{id}/observations`. Stored observations are filterable by location, local dates, and analysis interval at `GET /api/providers/tomtom-move/observations`, exportable from `/api/export/tomtom-move.csv`, and summarized by location/month/interval at `GET /api/providers/tomtom-move/coverage`. The dashboard keeps draft filters separate until Analyze Data is clicked. Analysis reads local records; provider report creation remains a separate, explicitly quoted and balance-gated action in Dataset Management.

The shared analysis interval supports automatic, hourly, daily, monthly, and yearly views. Automatic mode uses hourly records for ranges of up to seven days and daily records for longer ranges. Monthly and yearly MOVE values are means of retrieved daily observations; missing days are not imputed. Monthly/yearly traffic-pollution correlations first require daily matches, where each station-day needs at least 18 distinct hourly observations.

The separate `GET /api/providers/tomtom-move/matches` analysis requires a single enabled area boundary. It uses point-in-polygon containment of stored OpenAQ monitor coordinates and exact UTC hourly interval joins; daily matching aggregates complete hourly station-days only when at least 18 distinct local hours are present. It never uses locality-name matching, interpolation or volume conversion. The output is kept separate from legacy `merged_data` and its vehicle-volume correlations. The existing XKDR station-history service de-duplicates OpenAQ before producing citywide daily summaries, but XKDR station-level hourly records are not persisted in the active database; they are therefore not included in this spatial match.

## Scheduled collection

With `AUTO_COLLECTION_ENABLED=true` and `PROVIDER_API_REQUESTS_ENABLED=true`, the backend starts an interval task using `DATA_COLLECTION_INTERVAL_MINUTES`. OpenAQ is discovered if no PM sensors are cached, then a rolling 48-hour hourly window is refreshed idempotently. TomTom collection runs only when a key, storage opt-in and verified road segments exist. Provider errors are recorded in `provider_sync_runs` without exposing keys.

## Matching status

Provider records are deliberately not included in the legacy vehicle-volume analytics: the current traffic sample has unverified values and undocumented units, and TomTom Flow has speed/travel time rather than volume. MOVE is now the primary historical traffic view, with speed and congestion kept as separate variables. No MOVE observations are stored, so historical MOVE correlations and hotspots remain unavailable. The August 2024 road survey is presented only as a supplementary vehicle-count dataset in Dataset Management and is never used as a fallback for other dates.

## Provider references

- [OpenAQ API v3](https://docs.openaq.org/api)
- [OpenAQ terms of use](https://docs.openaq.org/about/terms)
- [TomTom Flow Segment Data](https://docs.tomtom.com/traffic-api/documentation/tomtom-maps/v1/traffic-flow/flow-segment-data)
- [TomTom Traffic Stats market coverage](https://docs.tomtom.com/traffic-stats/documentation/product-information/market-coverage)
- [TomTom Area Analytics report creation](https://docs.tomtom.com/area-analytics/documentation/api/analysis-creation)
- [TomTom Area Analytics price check](https://docs.tomtom.com/area-analytics/documentation/api/analysis-price)
- [TomTom Area Analytics report details](https://docs.tomtom.com/area-analytics/documentation/api/analysis-details)
- [TomTom Area Analytics result aggregation](https://docs.tomtom.com/area-analytics/documentation/api/analysis-aggregation)
- [OpenCity / GBA 2025 ward-boundary dataset](https://data.opencity.in/dataset/gba-wards-delimitation-2025)
