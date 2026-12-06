import sqlite3
from pathlib import Path

from .config import DATABASE_URL


_SQLITE_URL_PREFIX = "sqlite:///"
if not DATABASE_URL.startswith(_SQLITE_URL_PREFIX):
    raise ValueError("DATABASE_URL must use SQLite")
_database_path = DATABASE_URL[len(_SQLITE_URL_PREFIX):]
DB_PATH = Path(_database_path)

def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def _ensure_column(conn, table, column, definition):
    columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
    if column not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def initialize_database():
    conn = get_connection()
    try:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS locations (
          location_id INTEGER PRIMARY KEY AUTOINCREMENT,
          location_name TEXT NOT NULL UNIQUE,
          latitude REAL,
          longitude REAL,
          description TEXT
        );
        CREATE TABLE IF NOT EXISTS traffic_data (
          traffic_id INTEGER PRIMARY KEY AUTOINCREMENT,
          location_id INTEGER NOT NULL,
          timestamp TEXT NOT NULL,
          vehicle_count REAL,
          measurement_duration INTEGER,
          vehicle_type TEXT,
          source TEXT,
          road_intersection_name TEXT,
          data_classification TEXT NOT NULL DEFAULT 'unverified_public'
            CHECK(data_classification IN ('verified_measured', 'unverified_public', 'estimated_modelled', 'demonstration')),
          FOREIGN KEY(location_id) REFERENCES locations(location_id)
        );
        CREATE TABLE IF NOT EXISTS pollution_data (
          pollution_id INTEGER PRIMARY KEY AUTOINCREMENT,
          location_id INTEGER NOT NULL,
          timestamp TEXT NOT NULL,
          pm25 REAL,
          pm10 REAL,
          temperature REAL,
          humidity REAL,
          wind_speed REAL,
          source TEXT,
          data_classification TEXT NOT NULL DEFAULT 'unverified_public'
            CHECK(data_classification IN ('verified_measured', 'unverified_public', 'estimated_modelled', 'demonstration')),
          FOREIGN KEY(location_id) REFERENCES locations(location_id)
        );
        CREATE TABLE IF NOT EXISTS merged_data (
          record_id INTEGER PRIMARY KEY AUTOINCREMENT,
          location_id INTEGER NOT NULL,
          traffic_id INTEGER,
          pollution_id INTEGER,
          timestamp TEXT NOT NULL,
          vehicle_count REAL,
          pm25 REAL,
          pm10 REAL,
          FOREIGN KEY(location_id) REFERENCES locations(location_id)
        );
        CREATE TABLE IF NOT EXISTS data_imports (
          import_id INTEGER PRIMARY KEY AUTOINCREMENT,
          filename TEXT,
          dataset_type TEXT,
          imported_at TEXT,
          total_records INTEGER,
          valid_records INTEGER,
          rejected_records INTEGER,
          source TEXT,
          data_type TEXT
        );
        CREATE TABLE IF NOT EXISTS openaq_locations (
          provider_location_id INTEGER PRIMARY KEY,
          name TEXT NOT NULL,
          provider_name TEXT,
          latitude REAL,
          longitude REAL,
          is_monitor INTEGER,
          source_url TEXT NOT NULL,
          license_metadata_json TEXT,
          discovered_at_utc TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS openaq_sensors (
          provider_sensor_id INTEGER PRIMARY KEY,
          provider_location_id INTEGER NOT NULL,
          name TEXT,
          parameter TEXT NOT NULL CHECK(parameter IN ('pm25', 'pm10')),
          parameter_name TEXT NOT NULL,
          unit TEXT,
          first_available_utc TEXT,
          last_available_utc TEXT,
          reported_percent_coverage REAL,
          reported_percent_complete REAL,
          expected_count INTEGER,
          observed_count INTEGER,
          latest_value REAL,
          latest_at_utc TEXT,
          latitude REAL,
          longitude REAL,
          updated_at_utc TEXT NOT NULL,
          FOREIGN KEY(provider_location_id) REFERENCES openaq_locations(provider_location_id)
        );
        CREATE TABLE IF NOT EXISTS openaq_observations (
          observation_id INTEGER PRIMARY KEY AUTOINCREMENT,
          provider_measurement_id TEXT,
          provider_location_id INTEGER NOT NULL,
          provider_sensor_id INTEGER NOT NULL,
          parameter TEXT NOT NULL CHECK(parameter IN ('pm25', 'pm10')),
          record_kind TEXT NOT NULL CHECK(record_kind IN ('hourly', 'latest')),
          observed_from_utc TEXT NOT NULL,
          observed_to_utc TEXT NOT NULL,
          observed_from_local TEXT,
          value REAL NOT NULL,
          unit TEXT NOT NULL,
          latitude REAL,
          longitude REAL,
          retrieved_at_utc TEXT NOT NULL,
          source_url TEXT NOT NULL,
          data_classification TEXT NOT NULL DEFAULT 'provider_reported_measured'
            CHECK(data_classification='provider_reported_measured'),
          UNIQUE(provider_sensor_id, observed_from_utc, record_kind),
          FOREIGN KEY(provider_location_id) REFERENCES openaq_locations(provider_location_id),
          FOREIGN KEY(provider_sensor_id) REFERENCES openaq_sensors(provider_sensor_id)
        );
        CREATE TABLE IF NOT EXISTS provider_sync_runs (
          sync_id INTEGER PRIMARY KEY AUTOINCREMENT,
          provider TEXT NOT NULL,
          operation TEXT NOT NULL,
          status TEXT NOT NULL CHECK(status IN ('running', 'completed', 'failed')),
          started_at_utc TEXT NOT NULL,
          completed_at_utc TEXT,
          records_received INTEGER NOT NULL DEFAULT 0,
          records_inserted INTEGER NOT NULL DEFAULT 0,
          error_summary TEXT
        );
        """)
        _ensure_column(conn, "traffic_data", "road_intersection_name", "TEXT")
        _ensure_column(conn, "traffic_data", "data_classification", "TEXT NOT NULL DEFAULT 'unverified_public'")
        _ensure_column(conn, "pollution_data", "data_classification", "TEXT NOT NULL DEFAULT 'unverified_public'")
        _ensure_column(conn, "data_imports", "invalid_records", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "data_imports", "duplicate_records", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "data_imports", "excluded_records", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "data_imports", "source_hash", "TEXT")
        _ensure_column(conn, "data_imports", "notes", "TEXT")
        _ensure_column(conn, "openaq_sensors", "reported_percent_coverage", "REAL")
        _ensure_column(conn, "openaq_sensors", "reported_percent_complete", "REAL")
        _ensure_column(conn, "openaq_sensors", "expected_count", "INTEGER")
        _ensure_column(conn, "openaq_sensors", "observed_count", "INTEGER")
        conn.execute("""UPDATE pollution_data SET data_classification='demonstration'
                        WHERE UPPER(COALESCE(source, '')) LIKE '%SYNTHETIC%'""")
        conn.execute("""UPDATE data_imports SET data_type='unverified_public'
                        WHERE dataset_type='traffic' AND COALESCE(data_type, '') IN ('', 'real')""")
        conn.executescript("""
        CREATE INDEX IF NOT EXISTS idx_traffic_location_timestamp
          ON traffic_data(location_id, timestamp);
        CREATE INDEX IF NOT EXISTS idx_traffic_classification_timestamp
          ON traffic_data(data_classification, timestamp);
        CREATE INDEX IF NOT EXISTS idx_pollution_location_timestamp
          ON pollution_data(location_id, timestamp);
        CREATE INDEX IF NOT EXISTS idx_pollution_classification_timestamp
          ON pollution_data(data_classification, timestamp);
        CREATE INDEX IF NOT EXISTS idx_merged_location_timestamp
          ON merged_data(location_id, timestamp);
        CREATE INDEX IF NOT EXISTS idx_merged_traffic
          ON merged_data(traffic_id);
        CREATE INDEX IF NOT EXISTS idx_merged_pollution
          ON merged_data(pollution_id);
        CREATE INDEX IF NOT EXISTS idx_openaq_sensor_parameter
          ON openaq_sensors(parameter, provider_location_id);
        CREATE INDEX IF NOT EXISTS idx_openaq_observation_sensor_time
          ON openaq_observations(provider_sensor_id, observed_from_utc);
        CREATE INDEX IF NOT EXISTS idx_provider_sync_provider_time
          ON provider_sync_runs(provider, started_at_utc);
        CREATE UNIQUE INDEX IF NOT EXISTS ux_traffic_source_location_date_road
          ON traffic_data(source, location_id, timestamp, road_intersection_name);
        CREATE UNIQUE INDEX IF NOT EXISTS ux_synthetic_pollution_observation
          ON pollution_data(source, location_id, timestamp)
          WHERE source='SYNTHETIC DEMONSTRATION DATA';
        CREATE UNIQUE INDEX IF NOT EXISTS ux_data_import_source_hash
          ON data_imports(source_hash)
          WHERE source_hash IS NOT NULL;
        """)
        conn.commit()
    finally:
        conn.close()
