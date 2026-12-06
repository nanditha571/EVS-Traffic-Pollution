# Data Sources

## Traffic

- **Public Kaggle Bengaluru traffic sample**
- Page: https://www.kaggle.com/datasets/preethamgouda/banglore-city-traffic-dataset
- Mirror/raw file used during development: https://github.com/anjana-anu/bangalore-traffic-analysis/blob/main/Banglore_traffic_Dataset_raw.csv
- Geographic coverage: named Bengaluru areas and intersections
- Variables used: date, area name, road/intersection name, traffic volume
- The repository copy is not the official Bengaluru Traffic Police database and may contain estimated or transformed values. It must be verified before publication or grading claims.

## Air quality

- **OpenAQ API v3**
- Documentation: https://docs.openaq.org/api
- Station metadata and PM2.5/PM10 hourly/latest readings are acquired through authenticated API endpoints and stored separately from synthetic demonstration records.
- OpenAQ requires attribution; review each upstream provider's terms. API date-range coverage metadata does not guarantee complete observations. No live observations have been imported by the current integration.
- Terms: https://docs.openaq.org/about/terms
- **OpenCity/KSPCB record available for investigation**
- https://data.opencity.in/dataset/bengaluru-hourly-air-quality-reports
- CPCB source: https://airquality.cpcber.in/ccr/#/caaqm-dashboard-all/caaqm-landing/caaqm-data-repository
- The automatic download URL returned HTTP 403 in this environment, so no real pollution measurements were fabricated or committed as fallback data.
- OpenAQ station pages:
  - Silk Board, Bengaluru - KSPCB: https://explore.openaq.org/locations/6975
  - Jigani, Bengaluru - KSPCB: https://explore.openaq.org/locations/3409434
  - Hombegowda Nagar, Bengaluru - KSPCB: https://explore.openaq.org/locations/6983
- XKDR India Air Quality Database: https://airquality.xkdr.org/

## Demonstration data

The application generates an internally clearly labelled synthetic hourly pollution dataset when its database is empty. The generator is only for testing interface and analysis logic. It must not be cited as observed Bengaluru air quality. It is tagged `demonstration` in import history and the source column.

## Traffic provider

- **TomTom Traffic Flow API v4** can return current speed and travel-time estimates for a road point. These are stored separately as modelled flow information, not vehicle counts.
- Exact road-segment coordinates have not been verified/configured. TomTom collection is therefore unavailable until a source-cited road mapping is reviewed.
- Persistent TomTom storage is opt-in and must be checked against the account's licence terms.
- Documentation: https://docs.tomtom.com/traffic-api/documentation/tomtom-maps/v1/traffic-flow/flow-segment-data
