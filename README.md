# EcoTraffic – Traffic & Air Pollution Analytics

A complete EVS academic project for exploring associations between Bengaluru traffic and air pollution.

## Quick start on Windows

Install Python, Node.js, Git and Git LFS. In PowerShell run

```powershell
git lfs install
git clone https://github.com/nanditha571/EVS-Traffic-Pollution.git
cd EVS-Traffic-Pollution
git lfs pull
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Set your own OpenAQ and XKDR provider keys in the root `.env` for station history and comparisons. Keep them out of frontend files. Git LFS downloads the large undated route dataset used by Traffic.

Start the backend from the project root.

```powershell
python -m uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

Open a second terminal in the project root.

```powershell
cd frontend
npm ci
npm run dev
```

Open [EcoTraffic](http://localhost:5173/) and keep both terminals running. On subsequent runs activate the virtual environment and repeat the two server commands.

## Important data notice

The system does not fabricate real-world findings. Public traffic samples are source-labelled. Pollution fallback records are explicitly synthetic. Real measurements can be uploaded through the Dataset Management page.

## Prerequisites

- Python 3.10+
- Node.js 18+
- Windows CMD
- SQLite is used by the current runtime; no MySQL service is required.

## Windows setup

```bat
cd C:\Users\nandi\OneDrive\Desktop\evs\EVS-Traffic-Pollution
py -m venv .venv
.venv\Scripts\activate
pip install -r backend\requirements.txt
pip install pytest httpx pytest-cov

cd frontend
npm install
```

## Provider configuration

Store provider credentials in the project-root `.env` file (the existing file is ignored by Git). Rotate the OpenAQ credential that was previously exposed before using it again. Provider API requests are disabled by default; set `PROVIDER_API_REQUESTS_ENABLED=true` only after adding safe credentials. Keep `AUTO_COLLECTION_ENABLED=false` until manual synchronization succeeds.

The backend reads provider values from process environment or the project-root `.env`. Relative SQLite URLs are resolved from the project root, independent of the current working directory.

## Run

Terminal 1:

```bat
cd C:\Users\nandi\OneDrive\Desktop\evs\EVS-Traffic-Pollution
.venv\Scripts\activate
python -m uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

Use the Dataset Management page to test OpenAQ authentication, discover Bengaluru PM sensors and request a selected date range. OpenAQ daily data is not automatically joined to the existing traffic dataset.

Terminal 2:

```bat
cd C:\Users\nandi\OneDrive\Desktop\evs\EVS-Traffic-Pollution\frontend
npm run dev
```

- Frontend: http://localhost:5173
- Swagger: http://localhost:8000/docs

If the dashboard shows `Network Error`, check that the Swagger page opens and both terminals are still running. The frontend defaults to `http://localhost:8000`. If the browser is requesting another port, remove the stale `VITE_API_BASE_URL` override from the frontend's `.env*` files or shell, restart `npm run dev`, and refresh the page.

## Historical station readings

On Home or Air Quality, choose Real Data and both dates (inclusive, Bengaluru local time, up to 366 days). Try Hebbal · Oct–Dec 2023 for an example. Changing dates or locality fetches independent PM2.5 and PM10 history. Expand the daily table to see missing dates and sources. The green map points show reporting stations.

The local backend requires `PROVIDER_API_REQUESTS_ENABLED=true` and `OPENAQ_API_KEY` or `XKDR_API_KEY` in the project-root `.env`. Restart the backend after changing credentials. Use [XKDR Forum](https://airquality.xkdr.org/) to obtain a personal key for regular use. Public demo access has limits. Never put credentials in Vite variables.

OpenAQ station discovery runs on first use if the catalog is empty. Refresh it on Datasets when monitors change. The dashboard queries [OpenAQ daily means](https://docs.openaq.org/resources/measurements) for CPCB-network sensors and fills gaps from the India Air Quality Database. Station names and coordinates rounded to four decimal places must agree before merging. Each station contributes at most one value per pollutant per day, with at least 18 hourly readings. Missing values remain blank. Provider responses are cached in backend memory for up to one hour.

For a locality, the dashboard selects the nearest station with overlapping catalog coverage within 10 km, shows its distance and keeps it separate from the study point. All locations weights reporting stations equally each day. Period averages weight available days equally. Without coordinates, use All locations. These preliminary readings do not enter traffic matches, correlations, hotspots or matched exports.

Archive credit goes to A. Patnaik (2026), [India Air Quality Database, XKDR Forum](https://doi.org/10.5281/zenodo.24869180), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The database compiles CPCB CAAQM and US Department of State AirNow data. This dashboard filters and averages only CPCB network data.

## Relative PM2.5 hotspots

Home, Air Quality and Hotspots show the request cutoff (today in Bengaluru) and the last usable PM date in the selection. Before a search, the saved OpenAQ catalog can show its latest individual reading. Refresh discovery on Datasets to update that snapshot. A recent reading does not guarantee a complete day. No future concentrations are predicted.

In Real Data, Hotspots compares Bengaluru stations citywide even if a locality is selected. Home shows the same flags under All locations. A station needs usable PM2.5 averages on at least 75% of selected days. At least four such stations must share at least half of the selected days. Only shared dates contribute to the comparison means, rounded to 0.01 µg/m³. The threshold is the linearly interpolated 75th percentile. A flag requires meeting the threshold and exceeding the median. These are project criteria, independent of traffic and official alerts. Joint traffic and pollution hotspots retain their separate matched-record calculation.

## Measured road-count survey

Home and Traffic offer the August 2024 [BBMP / Rodic North–South tunnel survey](https://data.opencity.in/dataset/c56973c8-fe30-45e8-a0cf-b97d954f6db4/resource/0f8973ae-bd3a-4d73-967e-bb8c3d7c7c0d/download/volume-i-main-report-2.pdf#page=143), tables 52 and 54. The local `GET /api/traffic/survey` serves nine transcribed sites offline. Each site counts both directions over 24 hours in vehicles, including non-motorised traffic. The dashboard weights sites equally. Routes match localities only where the published direction names an endpoint. Road names and spellings are shortened or normalised for display.

The report gives the month only. Leave dates blank or include the entire month to see the reference counts. They never enter daily matches, correlations or hotspot calculations. Dated verified records take precedence on Home. A daily mean for late 2023 still requires dated counter records for the selected roads.

## Weather comparison and download

On Home or Air Quality, load station readings for a single locality and choose Compare wet and dry days. The local backend queries [Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api) for ECMWF ERA5 regional rainfall and wind, in Bengaluru local time. The keyless service is for non-commercial use. The comparison requires both PM2.5 and rainfall on the same day. Wet days have at least 1 mm of rain. Missing days remain missing. Grid estimates cannot establish traffic effects.

Download study data saves a JSON file of the independent station results, daily values, coverage, attribution, and weather if loaded. Survey counts are deliberately kept separate.

## Tests

```bat
cd C:\Users\nandi\OneDrive\Desktop\evs\EVS-Traffic-Pollution
.venv\Scripts\activate
python -m pytest -q backend\tests
npm --prefix frontend run build
```

## CSV formats

Traffic: Date, Area Name, Road/Intersection Name, Traffic Volume.

Pollution: timestamp/date plus pm25, pm10, temperature, humidity and wind_speed columns.
