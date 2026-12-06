# Project Progress

## Phase 1 - Dataset research
- Inspected the empty workspace.
- Identified public Bengaluru traffic and pollution source candidates.
- Established that matching verified vehicle counts and compatible pollution measurements require manual acquisition or CSV upload.
- Blocker: OpenCity rejected automatic download with HTTP 403.

## Phase 2 - Initial project
- Created backend, frontend, database schema and documentation structure.
- Added a public Kaggle traffic sample and a clearly-labelled synthetic pollution fallback.

## Phase 3 onward
- Implemented cleaning, database initialization, REST APIs, correlation, hotspots, uploads, exports and dashboard pages.
- Added focused preprocessing and correlation tests.
- Validated the FastAPI health endpoint, summary, correlation, data-quality and dataset-label endpoints.
- Built the React frontend successfully; Vite development server is running.
- Remaining: verify browser rendering, add optional PDF export and MySQL deployment credentials if available.

## Provider integration
- Added authenticated OpenAQ v3 station/sensor discovery, hourly history and latest-reading clients with pagination, timeout and rate-limit retries.
- Added source-separated SQLite storage and idempotent ingestion for OpenAQ records; added a separate TomTom Flow client and modelled speed/travel-time persistence.
- Added Dataset Management controls and configurable interval collection, disabled by default.
- The project has a prior warning that an OpenAQ credential was exposed; rotation of the currently configured credential was not verified. This task used the configured value through the existing OpenAQ service without exposing it.
- Real-data matching remains blocked: the legacy traffic source is unverified, road-segment coordinates and station mappings are not established, and TomTom Flow does not return vehicle counts.
- See `docs/data_accuracy_audit.md` and `docs/provider_integration.md` for evidence, limitations and setup.

## TomTom MOVE Area Analytics
- Added a separate TomTom MOVE key setting; the existing Traffic Flow key and service remain separate.
- Added report pricing, asynchronous report creation/status polling, hourly/daily aggregation retrieval, UTC/local interval validation, SQLite report caching, duplicate prevention, filtered local observations and a separate CSV export.
- Added a separate MOVE/OpenAQ matching endpoint. It requires a point-contained approved ward, exact UTC hourly intervals (or daily station means with at least 18 hours), and never uses names, interpolation or volume conversion. MOVE associations remain separate from legacy vehicle-volume analytics.
- Spatially checked locality anchors against the GBA 2025 ward layer published by OpenCity/Greater Bengaluru Authority (CC0-1.0). Hebbal ward 56, Whitefield ward 38 and Yeshwanthpura ward 64 are enabled. The user explicitly approved Indiranagar/Hoysala Nagara Central ward 9, Jayanagar/Byrasandra ward 7, Koramangala/Kormangala East ward 28 and M.G. Road/Ashokanagar ward 25 as proxies. Electronic City and Silk Board remain listed study locations but have no approved MOVE report boundary.
- The target-period MOVE price check returned HTTP 403. No report was created, no MOVE tokens were consumed and no traffic coverage was verified. The user confirms an active trial and retention permission, but remaining token allowance and API product entitlement are still unverified. Report creation remains gated on a successful quote and explicit balance confirmation.
- Added provider-neutral draft filters and an explicit Analyze Data action, with automatic/hourly/daily/monthly/yearly local MOVE analysis. Monthly/yearly summaries use retrieved daily records without imputing missing dates. The survey is now confined to Dataset Management, and MOVE coverage is summarized by location/month/interval.
- A fresh quote for the Stage 1 one-day Hebbal request (2026-11-01, hourly) also returned HTTP 403. No report or tokens were used; automatic collection is intentionally not allowed to bypass balance and entitlement gates.
- Existing OpenAQ services imported 228 hourly Hebbal records for the target week (114 PM2.5, 114 PM10). Raw interval counts per day were 5, 9, 13, 16, 24, 24 and 23 for each parameter. Existing station history reports five daily dates of PM2.5 and PM10 coverage via OpenAQ/XKDR de-duplication.
- The Hebbal CPCB/KSPCB monitor point is in GBA ward 57 (Bhoopasandra), outside ward 56. No traffic–pollution match was created. No alternative period with verified MOVE coverage could be established.
- Active project-root `evs.db` integrity is `ok`; 26 OpenAQ locations, 57 sensors, 284 OpenAQ observations, zero MOVE reports and zero MOVE observations are currently stored. Existing traffic, pollution and matched records were preserved.
