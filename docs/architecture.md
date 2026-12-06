# Architecture

- React/Vite frontend communicates with REST endpoints served by FastAPI.
- FastAPI uses SQLite (`evs.db`) at runtime; `database/schema.sql` documents the SQLite schema. MySQL is not implemented.
- Provider API credentials are server-side only. OpenAQ source metadata/hourly readings and TomTom current-flow estimates use separate SQLite tables and import history.
- Provider acquisition is disabled by default; background collection requires explicit opt-in and defaults off.
- Provider observations are not joined to the legacy analytics tables without verified road coordinates and station mappings.
- Pandas performs cleaning and aggregation.
- SciPy calculates correlation coefficients and p-values.
- Recharts renders trends and comparisons.
- Leaflet/OpenStreetMap supplies geographic context.
