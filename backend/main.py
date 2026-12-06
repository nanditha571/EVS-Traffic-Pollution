import asyncio
import io
import json
import logging
import sqlite3
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone

import pandas as pd
from fastapi import FastAPI, UploadFile, File, Query, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, PlainTextResponse
from pydantic import BaseModel

from .config import CORS_ORIGINS, settings
from .database import initialize_database, get_connection
from .services.correlation import calculate
from .services.preprocessing import clean_traffic, clean_pollution
from .services.data_alignment import process_uploaded
from .services.seed_demo import seed
from .services.openaq_service import OpenAQClient, latest_record, measurement_record
from .services.provider_http import ProviderAPIError
from .services.station_history import IST, MIN_HOURS, history, latest_catalog_date
from .services.road_counts import survey
from .services import city_comparison, local_study
from .services.weather import daily_weather
from .services.provider_storage import (
    finish_sync,
    insert_openaq_observation,
    list_sensors,
    start_sync,
    store_discovery,
    utc_now,
)

logger = logging.getLogger(__name__)
ANALYSIS_MODES = {"real", "demonstration"}
MIN_DAILY_HOURLY_OBSERVATIONS = MIN_HOURS


class OpenAQSyncRequest(BaseModel):
    start: date
    end: date
    sensor_ids: list[int] | None = None


@asynccontextmanager
async def lifespan(app):
    initialize_database()
    conn = get_connection()
    try:
        count = conn.execute("SELECT COUNT(*) AS n FROM locations").fetchone()["n"]
    finally:
        conn.close()
    if count == 0:
        seed()
    task = None
    if settings.auto_collection_enabled:
        task = asyncio.create_task(_provider_collection_loop())
    app.state.provider_collector_task = task
    try:
        yield
    finally:
        if task:
            task.cancel()
        try:
            if task:
                await task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="EcoTraffic API",
    description="Traffic and air pollution analytics",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

initialize_database()


def _require_provider(provider, api_key):
    if not settings.provider_api_requests_enabled:
        raise HTTPException(
            503,
            "Provider API requests are disabled. Configure credentials in the project-root .env, "
            "then set PROVIDER_API_REQUESTS_ENABLED=true to opt in.",
        )
    if not api_key:
        raise HTTPException(503, f"{provider} API key is not configured in the project-root .env")


def _require_local_provider_request(request):
    client = request.client
    if client is None or client.host not in {"127.0.0.1", "::1", "testclient", "testserver"}:
        raise HTTPException(403, "Provider operations are available only from the local application host")


def _record_sync_start(provider, operation):
    conn = get_connection()
    try:
        return start_sync(conn, provider, operation)
    finally:
        conn.close()


def _record_sync_finish(sync_id, status, received=0, inserted=0, error=None):
    conn = get_connection()
    try:
        finish_sync(conn, sync_id, status, received, inserted, error)
    finally:
        conn.close()


def _sync_openaq_sensors(client, sensors, start, end):
    received = 0
    inserted = 0
    retrieved_at = utc_now()
    conn = get_connection()
    try:
        for sensor in sensors:
            results = client.get_hourly_measurements(
                sensor["provider_sensor_id"], start, end
            )
            received += len(results)
            for result in results:
                record = measurement_record(result, sensor, retrieved_at)
                if record:
                    inserted += insert_openaq_observation(conn, record, "hourly")
            conn.commit()
    finally:
        conn.close()
    return received, inserted


def _auto_collection_cycle():
    if not settings.provider_api_requests_enabled:
        logger.warning("Scheduled provider collection skipped: provider requests are disabled")
        return
    if settings.openaq_api_key:
        client = OpenAQClient(settings.openaq_api_key, app_timezone=settings.app_timezone)
        conn = get_connection()
        try:
            sensor_count = conn.execute(
                "SELECT COUNT(*) AS n FROM openaq_sensors"
            ).fetchone()["n"]
        finally:
            conn.close()
        if sensor_count == 0:
            run_id = _record_sync_start("openaq", "scheduled_discovery")
            try:
                stations = client.discover_bengaluru()
                conn = get_connection()
                try:
                    counts = store_discovery(conn, stations)
                finally:
                    conn.close()
                _record_sync_finish(run_id, "completed", counts["sensors"], counts["sensors"])
            except ProviderAPIError as error:
                _record_sync_finish(run_id, "failed", error=str(error))
                logger.error("Scheduled OpenAQ discovery failed: %s", error)
        conn = get_connection()
        try:
            sensors = list_sensors(conn)
        finally:
            conn.close()
        if sensors:
            now = datetime.now(timezone.utc)
            run_id = _record_sync_start("openaq", "scheduled_hourly")
            try:
                received, inserted = _sync_openaq_sensors(
                    client, sensors, now - timedelta(hours=48), now
                )
                _record_sync_finish(run_id, "completed", received, inserted)
            except ProviderAPIError as error:
                _record_sync_finish(run_id, "failed", error=str(error))
                logger.error("Scheduled OpenAQ collection failed: %s", error)
async def _provider_collection_loop():
    while True:
        await asyncio.sleep(settings.data_collection_interval_minutes * 60)
        try:
            await asyncio.to_thread(_auto_collection_cycle)
        except sqlite3.Error:
            logger.exception("Scheduled provider collection failed due to a database error")

def mode_clause(mode):
    if mode not in ANALYSIS_MODES:
        raise HTTPException(400, "Mode must be 'real' or 'demonstration'")
    if mode == "real":
        return "td.data_classification='verified_measured' AND pd.data_classification='verified_measured'"
    return "(td.data_classification!='verified_measured' OR pd.data_classification!='verified_measured')"

def filters(location=None, start=None, end=None, mode="real"):
    clauses, params = [mode_clause(mode)], []
    if location:
        clauses.append("l.location_name=?"); params.append(location)
    if start:
        clauses.append("m.timestamp>=?")
        params.append(start)
    if end:
        clauses.append("m.timestamp<=?")
        params.append(end)
    where = " AND ".join(clauses)
    return " WHERE " + where, params

def merged(location=None, start=None, end=None, mode="real"):
    conn = get_connection()
    try:
        where, params = filters(location, start, end, mode)
        rows = conn.execute(f"""SELECT m.*,l.location_name,l.latitude,l.longitude,
                                       td.road_intersection_name,
                                       td.data_classification AS traffic_classification,
                                       pd.data_classification AS pollution_classification
                                FROM merged_data m
                                JOIN locations l ON l.location_id=m.location_id
                                JOIN traffic_data td ON td.traffic_id=m.traffic_id
                                JOIN pollution_data pd ON pd.pollution_id=m.pollution_id
                                {where}
                                ORDER BY m.timestamp,m.record_id""", params).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def _validated_date_bounds(start, end):
    try:
        start_date = date.fromisoformat(str(start)[:10]) if start else None
        end_date = date.fromisoformat(str(end)[:10]) if end else None
    except ValueError as error:
        raise HTTPException(400, "Dates must use YYYY-MM-DD format") from error
    if start_date and end_date and end_date < start_date:
        raise HTTPException(400, "end must be on or after start")
    return start_date, end_date


def _date_conditions(column, start_date, end_date):
    clauses, params = [], []
    if start_date:
        clauses.append(f"date({column}) >= date(?)")
        params.append(start_date.isoformat())
    if end_date:
        clauses.append(f"date({column}) <= date(?)")
        params.append(end_date.isoformat())
    return clauses, params


def _aggregate_openaq_daily(conn, start_date, end_date):
    clauses = [
        "o.record_kind='hourly'",
        "o.observed_from_local IS NOT NULL",
    ]
    params = []
    date_clauses, date_params = _date_conditions(
        "substr(o.observed_from_local, 1, 10)", start_date, end_date
    )
    clauses.extend(date_clauses)
    params.extend(date_params)
    rows = conn.execute(
        f"""WITH daily AS (
                SELECT o.provider_sensor_id, o.parameter,
                       substr(o.observed_from_local, 1, 10) AS local_date,
                       AVG(o.value) AS daily_mean,
                       COUNT(DISTINCT substr(o.observed_from_local, 12, 2)) AS hourly_count
                FROM openaq_observations o
                WHERE {' AND '.join(clauses)}
                GROUP BY o.provider_sensor_id, o.parameter,
                         substr(o.observed_from_local, 1, 10)
                HAVING hourly_count >= ?
            )
            SELECT parameter, AVG(daily_mean) AS mean_value, COUNT(*) AS daily_sensor_count,
                   MIN(local_date) AS coverage_start, MAX(local_date) AS coverage_end
            FROM daily GROUP BY parameter""",
        [*params, MIN_DAILY_HOURLY_OBSERVATIONS],
    ).fetchall()
    return {row["parameter"]: dict(row) for row in rows}


@app.get("/api/health")
def health():
    return {"status": "ok", "timestamp": datetime.now().isoformat()}

@app.get("/api/locations")
def locations(mode: str = "real"):
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM locations ORDER BY location_name"
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]

@app.get("/api/dashboard/summary")
def summary(location: str | None = None, start: str | None = None, end: str | None = None,
            mode: str = "real"):
    rows = merged(location, start, end, mode)
    df = pd.DataFrame(rows)
    if df.empty:
        return {"average_vehicle_count": None, "average_pm25": None, "average_pm10": None,
                "pearson": None, "spearman": None, "matched_observations": 0,
                "locations": 0, "hotspots": 0, "mode": mode,
                "data_status": "No verified measured matches" if mode == "real" else "No demonstration observations"}
    corr25 = calculate(df["vehicle_count"].tolist(), df["pm25"].dropna().reindex(df.index).tolist())
    corr10 = calculate(df["vehicle_count"].tolist(), df["pm10"].dropna().reindex(df.index).tolist())
    vehicle_q = df["vehicle_count"].quantile(.75)
    pollutant_q = df["pm25"].quantile(.75)
    hotspots = int(((df["vehicle_count"] >= vehicle_q) & (df["pm25"] >= pollutant_q)).sum())
    return {"average_vehicle_count": round(float(df["vehicle_count"].mean()), 2),
            "average_pm25": round(float(df["pm25"].mean()), 2),
            "average_pm10": round(float(df["pm10"].mean()), 2),
            "pearson": corr25["pearson"], "spearman": corr25["spearman"],
            "matched_observations": len(df), "locations": int(df["location_name"].nunique()),
            "hotspots": hotspots, "mode": mode,
            "data_status": "Calculated from available records; demonstration mode" if mode == "demonstration"
                           else "Calculated from verified measured records"}


@app.get("/api/traffic/survey")
def road_survey(location: str | None = None, start: str | None = None, end: str | None = None):
    return survey(location, *_validated_date_bounds(start, end))


@app.get("/api/dashboard/independent")
def independent_summary(
    location: str | None = None,
    start: str | None = None,
    end: str | None = None,
    mode: str = "real",
):
    if mode not in ANALYSIS_MODES:
        raise HTTPException(400, "Mode must be 'real' or 'demonstration'")
    start_date, end_date = _validated_date_bounds(start, end)
    traffic_class_clause = (
        "td.data_classification='verified_measured'"
        if mode == "real"
        else "td.data_classification IN ('unverified_public', 'demonstration')"
    )
    pollution_class_clause = (
        "pd.data_classification='verified_measured'"
        if mode == "real"
        else "pd.data_classification IN ('unverified_public', 'demonstration')"
    )
    traffic_dates, traffic_date_params = _date_conditions(
        "td.timestamp", start_date, end_date
    )
    pollution_dates, pollution_date_params = _date_conditions(
        "pd.timestamp", start_date, end_date
    )
    traffic_clauses = [traffic_class_clause, *traffic_dates]
    pollution_clauses = [pollution_class_clause, *pollution_dates]
    traffic_params, pollution_params = list(traffic_date_params), list(pollution_date_params)
    if location:
        traffic_clauses.append("l.location_name=?")
        pollution_clauses.append("l.location_name=?")
        traffic_params.append(location)
        pollution_params.append(location)
    conn = get_connection()
    try:
        traffic = conn.execute(
            f"""SELECT AVG(td.vehicle_count) AS mean_volume,
                       COUNT(td.vehicle_count) AS observations,
                       MIN(date(td.timestamp)) AS coverage_start,
                       MAX(date(td.timestamp)) AS coverage_end
                FROM traffic_data td
                JOIN locations l ON l.location_id=td.location_id
                WHERE {' AND '.join(traffic_clauses)}""",
            traffic_params,
        ).fetchone()
        pollution = conn.execute(
            f"""SELECT AVG(pd.pm25) AS mean_pm25, COUNT(pd.pm25) AS pm25_observations,
                       AVG(pd.pm10) AS mean_pm10, COUNT(pd.pm10) AS pm10_observations,
                       MIN(date(pd.timestamp)) AS coverage_start,
                       MAX(date(pd.timestamp)) AS coverage_end
                FROM pollution_data pd
                JOIN locations l ON l.location_id=pd.location_id
                WHERE {' AND '.join(pollution_clauses)}""",
            pollution_params,
        ).fetchone()
        openaq = {}
        if mode == "real" and not location:
            openaq = _aggregate_openaq_daily(conn, start_date, end_date)
    finally:
        conn.close()

    traffic_result = dict(traffic)
    pollution_result = dict(pollution)
    if openaq:
        pm25 = openaq.get("pm25", {})
        pm10 = openaq.get("pm10", {})
        coverage_dates = [
            result[key]
            for result in openaq.values()
            for key in ("coverage_start", "coverage_end")
            if result.get(key)
        ]
        pollution_result = {
            "mean_pm25": pm25.get("mean_value"),
            "pm25_observations": pm25.get("daily_sensor_count", 0),
            "mean_pm10": pm10.get("mean_value"),
            "pm10_observations": pm10.get("daily_sensor_count", 0),
            "coverage_start": min(coverage_dates) if coverage_dates else None,
            "coverage_end": max(coverage_dates) if coverage_dates else None,
        }
        pollution_source = "OpenAQ · Bengaluru-area daily station-sensor means"
    elif mode == "real":
        pollution_source = "Verified measured pollution records"
    else:
        pollution_source = "Demonstration/unverified pollution records"

    if mode == "real" and location and not pollution_result["pm25_observations"] and not pollution_result["pm10_observations"]:
        pollution_note = (
            "No verified PM records are available for this location and date range. OpenAQ station "
            "observations are not assigned to study locations until a verified geographic mapping is reviewed."
        )
    elif mode == "real" and not location and not openaq and not pollution_result["pm25_observations"] and not pollution_result["pm10_observations"]:
        pollution_note = "No verified pollution observations are stored for the selected date range."
    else:
        pollution_note = None
    if not traffic_result["observations"]:
        traffic_note = (
            "No verified measured vehicle-volume records are available for the selected location and dates. "
            "Unverified public traffic rows are excluded from Real Data mode."
            if mode == "real"
            else "No non-verified vehicle-volume records are available for the selected location and dates."
        )
    else:
        traffic_note = None
    return {
        "mode": mode,
        "location": location,
        "traffic": traffic_result,
        "survey": survey(location, start_date, end_date) if mode == "real" else None,
        "pollution": pollution_result,
        "pollution_source": pollution_source,
        "pollution_note": pollution_note,
        "traffic_note": traffic_note,
        "openaq_area_unassigned": bool(openaq and not location),
        "openaq_daily_completeness_hours": MIN_DAILY_HOURLY_OBSERVATIONS,
    }


@app.get("/api/providers/coverage")
def provider_coverage():
    conn = get_connection()
    try:
        rows = []
        locations = conn.execute(
            "SELECT location_id, location_name FROM locations ORDER BY location_name"
        ).fetchall()
        for location in locations:
            location_name = location["location_name"]
            location_id = location["location_id"]
            traffic = conn.execute(
                """SELECT COUNT(vehicle_count) AS records,
                          MIN(date(timestamp)) AS coverage_start,
                          MAX(date(timestamp)) AS coverage_end,
                          MAX(timestamp) AS latest_observation
                   FROM traffic_data
                   WHERE location_id=? AND data_classification='verified_measured'""",
                (location_id,),
            ).fetchone()
            pollution = conn.execute(
                """SELECT COUNT(pm25) AS pm25_records, COUNT(pm10) AS pm10_records,
                          MIN(date(timestamp)) AS coverage_start,
                          MAX(date(timestamp)) AS coverage_end,
                          MAX(timestamp) AS latest_observation
                   FROM pollution_data
                   WHERE location_id=? AND data_classification='verified_measured'""",
                (location_id,),
            ).fetchone()
            matched = conn.execute(
                """SELECT COUNT(*) AS n FROM merged_data m
                   JOIN traffic_data td ON td.traffic_id=m.traffic_id
                   JOIN pollution_data pd ON pd.pollution_id=m.pollution_id
                   WHERE m.location_id=?
                     AND td.data_classification='verified_measured'
                     AND pd.data_classification='verified_measured'""",
                (location_id,),
            ).fetchone()["n"]
            rows.append({
                "location_name": location_name,
                "mapped_openaq_stations": 0,
                "traffic_records": traffic["records"],
                "pm25_records": pollution["pm25_records"],
                "pm10_records": pollution["pm10_records"],
                "traffic_coverage_start": traffic["coverage_start"],
                "traffic_coverage_end": traffic["coverage_end"],
                "latest_traffic_observation": traffic["latest_observation"],
                "pollution_coverage_start": pollution["coverage_start"],
                "pollution_coverage_end": pollution["coverage_end"],
                "latest_pm_observation": pollution["latest_observation"],
                "matched_observations": matched,
                "mapping_status": "No verified OpenAQ station-to-road mapping",
            })
        bengaluru_area_openaq = conn.execute(
            """SELECT COUNT(*) AS observations, COUNT(DISTINCT provider_location_id) AS stations,
                      SUM(CASE WHEN parameter='pm25' THEN 1 ELSE 0 END) AS pm25_observations,
                      SUM(CASE WHEN parameter='pm10' THEN 1 ELSE 0 END) AS pm10_observations,
                      MIN(observed_from_utc) AS coverage_start,
                      MAX(observed_from_utc) AS coverage_end,
                      (SELECT MAX(observed_from_utc) FROM openaq_observations) AS latest_observation
               FROM openaq_observations WHERE record_kind='hourly'"""
        ).fetchone()
    finally:
        conn.close()
    return {
        "locations": rows,
        "bengaluru_area_openaq_unassigned": dict(bengaluru_area_openaq),
        "note": (
            "OpenAQ readings within the configured Bengaluru-area discovery radius remain unassigned until a verified station-to-road "
            "mapping exists."
        ),
    }

@app.get("/api/correlation")
def correlation(location: str | None = None, start: str | None = None,
                end: str | None = None, pollutant: str = "pm25", mode: str = "real"):
    rows = merged(location, start, end, mode)
    df = pd.DataFrame(rows)
    if pollutant not in ("pm25", "pm10") or df.empty:
        return {"pearson": None, "spearman": None, "observations": 0,
                "interpretation": "Insufficient observations", "selected_location": location,
                "start": start, "end": end, "pollutant": pollutant, "mode": mode}
    result = calculate(df["vehicle_count"].tolist(), df[pollutant].tolist())
    result.update({"selected_location": location, "start": start, "end": end, "pollutant": pollutant})
    return result

@app.get("/api/correlation/matrix")
def correlation_matrix(location: str | None = None, start: str | None = None,
                       end: str | None = None, mode: str = "real"):
    df = pd.DataFrame(merged(location, start, end, mode))
    if df.empty:
        return {}
    cols = [c for c in ["vehicle_count", "pm25", "pm10"] if c in df]
    return df[cols].corr(method="pearson").round(4).where(lambda x: pd.notna(x), None).to_dict()

@app.get("/api/trends/hourly")
def hourly(location: str | None = None, start: str | None = None, end: str | None = None,
           mode: str = "real"):
    df = pd.DataFrame(merged(location, start, end, mode))
    if df.empty:
        return []
    df["hour"] = pd.to_datetime(df["timestamp"]).dt.hour
    return df.groupby("hour")[["vehicle_count","pm25","pm10"]].mean().reset_index().round(2).to_dict("records")

@app.get("/api/trends/daily")
def daily(location: str | None = None, start: str | None = None, end: str | None = None,
          mode: str = "real"):
    df = pd.DataFrame(merged(location, start, end, mode))
    if df.empty:
        return []
    df["date"] = pd.to_datetime(df["timestamp"]).dt.strftime("%Y-%m-%d")
    return df.groupby("date")[["vehicle_count","pm25","pm10"]].mean().reset_index().round(2).to_dict("records")

@app.get("/api/comparison/locations")
def location_comparison(start: str | None = None, end: str | None = None, mode: str = "real"):
    df = pd.DataFrame(merged(None, start, end, mode))
    if df.empty:
        return []
    result = df.groupby("location_name").agg(
        vehicle_count=("vehicle_count","mean"), pm25=("pm25","mean"), pm10=("pm10","mean"),
        observations=("record_id","count")).reset_index()
    return result.round(2).to_dict("records")

@app.get("/api/comparison/peak-hours")
def peak_hours(location: str | None = None, start: str | None = None, end: str | None = None,
               mode: str = "real"):
    df = pd.DataFrame(merged(location, start, end, mode))
    if df.empty:
        return []
    df["hour"] = pd.to_datetime(df["timestamp"]).dt.hour
    df["period"] = df["hour"].isin([7,8,9,16,17,18,19]).map(lambda v: "Peak" if v else "Non-peak")
    result = df.groupby("period")[["vehicle_count","pm25","pm10"]].mean().reset_index()
    return result.round(2).to_dict("records")

@app.get("/api/hotspots")
def hotspots(location: str | None = None, start: str | None = None, end: str | None = None,
             traffic_threshold: float = .75, pollutant_threshold: float = .75,
             mode: str = "real"):
    df = pd.DataFrame(merged(location, start, end, mode))
    if df.empty:
        return []
    tq = df["vehicle_count"].quantile(traffic_threshold)
    pq = df["pm25"].quantile(pollutant_threshold)
    result = df[(df["vehicle_count"] >= tq) & (df["pm25"] >= pq)].copy()
    result["intensity"] = ((result["vehicle_count"]/tq + result["pm25"]/pq)/2).round(3)
    return result[["location_name","timestamp","vehicle_count","pm25","pm10","intensity","latitude","longitude"]].to_dict("records")

@app.get("/api/datasets")
def datasets():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM data_imports ORDER BY imported_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]

@app.get("/api/data-quality")
def data_quality():
    conn = get_connection()
    traffic = conn.execute("SELECT COUNT(*) n FROM traffic_data").fetchone()["n"]
    pollution = conn.execute("SELECT COUNT(*) n FROM pollution_data").fetchone()["n"]
    matched = conn.execute("SELECT COUNT(*) n FROM merged_data").fetchone()["n"]
    conn.close()
    return {"traffic_records": traffic, "pollution_records": pollution, "matched_records": matched,
            "unmatched_records": traffic - matched}


@app.get("/api/providers/status")
def provider_status():
    conn = get_connection()
    try:
        counts = {
            "openaq_stations": conn.execute(
                "SELECT COUNT(*) AS n FROM openaq_locations"
            ).fetchone()["n"],
            "openaq_sensors": conn.execute(
                "SELECT COUNT(*) AS n FROM openaq_sensors"
            ).fetchone()["n"],
            "openaq_observations": conn.execute(
                "SELECT COUNT(*) AS n FROM openaq_observations"
            ).fetchone()["n"],
        }
        sync_rows = conn.execute(
            """SELECT provider, operation, status, started_at_utc, completed_at_utc,
                      records_received, records_inserted, error_summary
               FROM provider_sync_runs ORDER BY sync_id DESC LIMIT 10"""
        ).fetchall()
    finally:
        conn.close()
    return {
        "openaq": {
            "configured": bool(settings.openaq_api_key),
            "requests_enabled": settings.provider_api_requests_enabled,
            "ready": bool(settings.openaq_api_key and settings.provider_api_requests_enabled),
        },
        "auto_collection_enabled": settings.auto_collection_enabled,
        "collection_interval_minutes": settings.data_collection_interval_minutes,
        "app_timezone": settings.app_timezone,
        "counts": counts,
        "analysis_matching": {
            "ready": False,
            "reason": (
                "No verified OpenAQ station-to-road mappings are configured; traffic-pollution "
                "matching requires compatible, validated locations and dates."
            ),
        },
        "recent_syncs": [dict(row) for row in sync_rows],
    }


@app.get("/api/providers/openaq/stations")
def openaq_stations():
    conn = get_connection()
    try:
        stations = conn.execute(
            """SELECT provider_location_id, name, provider_name, latitude, longitude,
                      is_monitor, source_url, license_metadata_json, discovered_at_utc
               FROM openaq_locations ORDER BY name"""
        ).fetchall()
        sensors = conn.execute(
            """SELECT provider_sensor_id, provider_location_id, name, parameter,
                      parameter_name, unit, first_available_utc, last_available_utc,
                      reported_percent_coverage, reported_percent_complete,
                      expected_count, observed_count, latest_value, latest_at_utc,
                      latitude, longitude
               FROM openaq_sensors ORDER BY provider_sensor_id"""
        ).fetchall()
    finally:
        conn.close()
    sensors_by_location = {}
    for row in sensors:
        sensors_by_location.setdefault(row["provider_location_id"], []).append(dict(row))
    return [
        {**dict(station), "sensors": sensors_by_location.get(station["provider_location_id"], [])}
        for station in stations
    ]


@app.post("/api/providers/weather")
def station_weather(request: Request, start: date, end: date,
                    latitude: float = Query(ge=12.6, le=13.4),
                    longitude: float = Query(ge=77.2, le=78.0)):
    _require_local_provider_request(request)
    if not settings.provider_api_requests_enabled:
        raise HTTPException(503, "Provider requests are disabled")
    today = datetime.now(IST).date()
    if not 0 <= (end - start).days < 366 or end > today:
        raise HTTPException(400, "Choose up to 366 historical dates.")
    try:
        return daily_weather(latitude, longitude, start, end, today)
    except ProviderAPIError as exc:
        raise HTTPException(502, str(exc)) from None


@app.get("/api/providers/station-dates")
def station_dates():
    return {"through": datetime.now(IST).date(),
            "catalog_latest": latest_catalog_date(openaq_stations())}


class StationHistoryRequest(BaseModel):
    start: date
    end: date
    location: str = ""


@app.get("/api/local/routes")
def route_patterns():
    return local_study.routes()


@app.post("/api/local/study")
def local_road_study(payload: StationHistoryRequest, request: Request, road: str = "",
                     metric: str = "volume", pm: str = "pm25", compare: bool = True):
    _require_local_provider_request(request)
    if metric not in local_study.METRICS or pm not in {"pm25", "pm10"}:
        raise HTTPException(400, "Unknown study measure.")
    if not 0 <= (payload.end - payload.start).days < 366:
        raise HTTPException(400, "Choose an ordered date range of up to 366 days.")
    study = local_study.traffic(payload.location, payload.start, payload.end, road)
    pollution = dict(daily=[], stations=[], warnings=[])
    if compare and study["rows"]:
        try:
            pollution = station_history(payload, request)
        except HTTPException as exc:
            pollution["warnings"].append(str(exc.detail))
    study.update(stations=pollution["stations"], warnings=pollution["warnings"],
                 stats=local_study.pair(study["rows"], pollution["daily"], metric, pm))
    return study


@app.post("/api/providers/city-comparison")
def city_study(request: Request, start: date, end: date, pollutant: str = "pm25"):
    _require_local_provider_request(request)
    if (pollutant not in {"pm25", "pm10"} or not 0 <= (end-start).days < 366
            or start < date(2019, 12, 30) or end > date(2023, 2, 14)):
        raise HTTPException(400, "Choose up to 366 days within the city archive and a PM measure.")
    _require_provider("XKDR", settings.xkdr_api_key)
    try:
        return city_comparison.compare(settings.xkdr_api_key, start, end, pollutant)
    except (ProviderAPIError, OSError, ValueError):
        raise HTTPException(502, "Unable to load the city archive.") from None


@app.post("/api/providers/station-history")
def station_history(payload: StationHistoryRequest, request: Request):
    _require_local_provider_request(request)
    _require_provider("OpenAQ or XKDR", settings.openaq_api_key or settings.xkdr_api_key)
    if not (0 <= (payload.end - payload.start).days < 366):
        raise HTTPException(400, "Choose an ordered date range of up to 366 days.")
    if payload.end > datetime.now(IST).date():
        raise HTTPException(400, "Choose dates up to today in Bengaluru.")
    point = None
    if payload.location:
        conn = get_connection()
        try:
            point = conn.execute("SELECT latitude, longitude FROM locations WHERE location_name=?",
                                 (payload.location,)).fetchone()
        finally:
            conn.close()
        if point is None or point["latitude"] is None or point["longitude"] is None:
            raise HTTPException(400, "This locality has no stored coordinates. Select All locations to see stations.")
    warnings = []
    stations = []
    if settings.openaq_api_key:
        stations = openaq_stations()
        if not stations:
            try:
                discover_openaq_stations(request)
                stations = openaq_stations()
            except HTTPException as exc:
                warnings.append(str(exc.detail))
    return history(settings, stations, point, payload.start, payload.end, warnings)


@app.get("/api/providers/openaq/measurements")
def openaq_measurements(
    start: str | None = None,
    end: str | None = None,
    sensor_id: int | None = None,
    parameter: str | None = None,
    limit: int = Query(500, ge=1, le=5000),
):
    clauses, params = [], []
    if start:
        clauses.append("o.observed_from_utc>=?")
        params.append(start)
    if end:
        clauses.append("o.observed_from_utc<=?")
        params.append(end)
    if sensor_id is not None:
        clauses.append("o.provider_sensor_id=?")
        params.append(sensor_id)
    if parameter is not None:
        if parameter not in {"pm25", "pm10"}:
            raise HTTPException(400, "parameter must be 'pm25' or 'pm10'")
        clauses.append("o.parameter=?")
        params.append(parameter)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    conn = get_connection()
    try:
        rows = conn.execute(
            f"""SELECT o.*, l.name AS station_name, s.name AS sensor_name
                FROM openaq_observations o
                JOIN openaq_locations l USING(provider_location_id)
                JOIN openaq_sensors s USING(provider_sensor_id)
                {where}
                ORDER BY o.observed_from_utc DESC, o.observation_id DESC LIMIT ?""",
            [*params, limit],
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


@app.post("/api/providers/openaq/test")
def test_openaq_connection(request: Request):
    _require_local_provider_request(request)
    _require_provider("OpenAQ", settings.openaq_api_key)
    try:
        OpenAQClient(
            settings.openaq_api_key, app_timezone=settings.app_timezone
        ).test_authentication()
    except ProviderAPIError as error:
        raise HTTPException(502, str(error)) from error
    return {"status": "authenticated"}


@app.post("/api/providers/openaq/discover")
def discover_openaq_stations(request: Request):
    _require_local_provider_request(request)
    _require_provider("OpenAQ", settings.openaq_api_key)
    sync_id = _record_sync_start("openaq", "station_discovery")
    try:
        stations = OpenAQClient(
            settings.openaq_api_key, app_timezone=settings.app_timezone
        ).discover_bengaluru()
        conn = get_connection()
        try:
            counts = store_discovery(conn, stations)
        finally:
            conn.close()
        _record_sync_finish(sync_id, "completed", counts["sensors"], counts["sensors"])
    except ProviderAPIError as error:
        _record_sync_finish(sync_id, "failed", error=str(error))
        raise HTTPException(502, str(error)) from error
    return {"status": "completed", **counts, "stations": stations}


@app.post("/api/providers/openaq/sync")
def sync_openaq_history(payload: OpenAQSyncRequest, web_request: Request):
    _require_local_provider_request(web_request)
    _require_provider("OpenAQ", settings.openaq_api_key)
    if payload.end < payload.start:
        raise HTTPException(400, "end must be on or after start")
    if (payload.end - payload.start).days + 1 > 366:
        raise HTTPException(400, "Request at most 366 days per sync")
    requested_ids = sorted(set(payload.sensor_ids)) if payload.sensor_ids is not None else None
    conn = get_connection()
    try:
        sensors = list_sensors(conn, requested_ids)
    finally:
        conn.close()
    if requested_ids is not None and len(sensors) != len(requested_ids):
        found = {sensor["provider_sensor_id"] for sensor in sensors}
        missing = sorted(set(requested_ids) - found)
        raise HTTPException(400, f"Unknown or undiscovered PM sensor IDs: {missing}")
    if not sensors:
        raise HTTPException(409, "Discover OpenAQ stations before requesting sensor measurements")
    sync_id = _record_sync_start("openaq", "historical_hourly")
    try:
        received, inserted = _sync_openaq_sensors(
            OpenAQClient(
                settings.openaq_api_key, app_timezone=settings.app_timezone
            ),
            sensors,
            payload.start,
            payload.end,
        )
        _record_sync_finish(sync_id, "completed", received, inserted)
    except ProviderAPIError as error:
        _record_sync_finish(sync_id, "failed", error=str(error))
        raise HTTPException(502, str(error)) from error
    return {
        "status": "completed",
        "records_received": received,
        "records_inserted": inserted,
        "analysis_note": (
            "Measurements were stored separately. They are not matched to traffic until verified "
            "road coordinates and a scientifically justified station mapping are configured."
        ),
    }


@app.post("/api/providers/openaq/latest")
def sync_openaq_latest(request: Request):
    _require_local_provider_request(request)
    _require_provider("OpenAQ", settings.openaq_api_key)
    conn = get_connection()
    try:
        sensors = list_sensors(conn)
    finally:
        conn.close()
    if not sensors:
        raise HTTPException(409, "Discover OpenAQ stations before requesting latest measurements")
    sensors_by_id = {sensor["provider_sensor_id"]: sensor for sensor in sensors}
    location_ids = sorted({sensor["provider_location_id"] for sensor in sensors})
    client = OpenAQClient(settings.openaq_api_key, app_timezone=settings.app_timezone)
    sync_id = _record_sync_start("openaq", "latest_measurements")
    received = 0
    inserted = 0
    retrieved_at = utc_now()
    conn = get_connection()
    try:
        for location_id in location_ids:
            results = client.get_latest(location_id)
            received += len(results)
            for result in results:
                sensor_id = result.get("sensorsId")
                sensor = sensors_by_id.get(sensor_id)
                if sensor is None:
                    continue
                record = latest_record(result, sensor, retrieved_at)
                if record:
                    inserted += insert_openaq_observation(conn, record, "latest")
            conn.commit()
        finish_sync(conn, sync_id, "completed", received, inserted)
    except ProviderAPIError as error:
        conn.rollback()
        finish_sync(conn, sync_id, "failed", received, inserted, str(error))
        raise HTTPException(502, str(error)) from error
    finally:
        conn.close()
    return {
        "status": "completed",
        "records_received": received,
        "records_inserted": inserted,
        "note": "Observation timestamps are provider supplied; retrieval times are stored separately.",
    }


@app.get("/api/traffic")
def traffic(location: str | None = None, start: str | None = None, end: str | None = None,
            mode: str = "real"):
    df = pd.DataFrame(merged(location, start, end, mode))
    columns = ["timestamp", "location_name", "road_intersection_name", "vehicle_count", "pm25", "pm10"]
    return [] if df.empty else df[columns].to_dict("records")

@app.get("/api/pollution")
def pollution(location: str | None = None, start: str | None = None, end: str | None = None,
              mode: str = "real"):
    df = pd.DataFrame(merged(location, start, end, mode))
    return [] if df.empty else df[["timestamp","location_name","pm25","pm10"]].to_dict("records")

@app.post("/api/upload/traffic")
async def upload_traffic(file: UploadFile = File(...), source: str = "User upload"):
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(400, "Only CSV files are accepted")
    frame = pd.read_csv(io.BytesIO(await file.read()))
    conn = get_connection()
    try:
        with conn:
            quality = process_uploaded(conn, frame, "traffic", file.filename, source)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    finally:
        conn.close()
    return {"status": "processed", "quality": quality}

@app.post("/api/upload/pollution")
async def upload_pollution(file: UploadFile = File(...), source: str = "User upload"):
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(400, "Only CSV files are accepted")
    frame = pd.read_csv(io.BytesIO(await file.read()))
    conn = get_connection()
    try:
        with conn:
            quality = process_uploaded(conn, frame, "pollution", file.filename, source)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    finally:
        conn.close()
    return {"status": "processed", "quality": quality}

@app.post("/api/process-data")
def process_data():
    raise HTTPException(
        409,
        "No validated traffic-to-pollution alignment is configured. Existing matched records were preserved; "
        "processing will be enabled after geographic, date, and completeness validation is implemented.",
    )

@app.get("/api/export/csv")
def export_csv(location: str | None = None, start: str | None = None,
               end: str | None = None, mode: str = "real"):
    df = pd.DataFrame(merged(location, start, end, mode))
    text = df.to_csv(index=False) if not df.empty else "No matched observations\n"
    return StreamingResponse(io.StringIO(text), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=ecotraffic-export.csv"})
