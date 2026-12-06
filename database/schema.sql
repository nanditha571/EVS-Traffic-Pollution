CREATE TABLE locations (
  location_id INTEGER PRIMARY KEY AUTOINCREMENT,
  location_name TEXT NOT NULL UNIQUE,
  latitude REAL,
  longitude REAL,
  description TEXT
);

CREATE TABLE traffic_data (
  traffic_id INTEGER PRIMARY KEY AUTOINCREMENT,
  location_id INTEGER NOT NULL REFERENCES locations(location_id),
  timestamp TEXT NOT NULL,
  vehicle_count REAL,
  measurement_duration INTEGER,
  vehicle_type TEXT,
  source TEXT,
  road_intersection_name TEXT,
  data_classification TEXT NOT NULL DEFAULT 'unverified_public'
    CHECK(data_classification IN ('verified_measured', 'unverified_public', 'estimated_modelled', 'demonstration'))
);

CREATE TABLE pollution_data (
  pollution_id INTEGER PRIMARY KEY AUTOINCREMENT,
  location_id INTEGER NOT NULL REFERENCES locations(location_id),
  timestamp TEXT NOT NULL,
  pm25 DOUBLE,
  pm10 DOUBLE,
  temperature DOUBLE,
  humidity DOUBLE,
  wind_speed DOUBLE,
  source TEXT,
  data_classification TEXT NOT NULL DEFAULT 'unverified_public'
    CHECK(data_classification IN ('verified_measured', 'unverified_public', 'estimated_modelled', 'demonstration'))
);

CREATE TABLE merged_data (
  record_id INTEGER PRIMARY KEY AUTOINCREMENT,
  location_id INTEGER NOT NULL REFERENCES locations(location_id),
  traffic_id INTEGER,
  pollution_id INTEGER,
  timestamp TEXT NOT NULL,
  vehicle_count REAL,
  pm25 DOUBLE,
  pm10 DOUBLE
);

CREATE TABLE data_imports (
  import_id INTEGER PRIMARY KEY AUTOINCREMENT,
  filename TEXT,
  dataset_type TEXT,
  imported_at TEXT,
  total_records INTEGER,
  valid_records INTEGER,
  rejected_records INTEGER,
  source TEXT,
  data_type TEXT,
  invalid_records INTEGER NOT NULL DEFAULT 0,
  duplicate_records INTEGER NOT NULL DEFAULT 0,
  excluded_records INTEGER NOT NULL DEFAULT 0,
  source_hash TEXT,
  notes TEXT
);

CREATE TABLE openaq_locations (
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

CREATE TABLE openaq_sensors (
  provider_sensor_id INTEGER PRIMARY KEY,
  provider_location_id INTEGER NOT NULL REFERENCES openaq_locations(provider_location_id),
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
  updated_at_utc TEXT NOT NULL
);

CREATE TABLE openaq_observations (
  observation_id INTEGER PRIMARY KEY AUTOINCREMENT,
  provider_measurement_id TEXT,
  provider_location_id INTEGER NOT NULL REFERENCES openaq_locations(provider_location_id),
  provider_sensor_id INTEGER NOT NULL REFERENCES openaq_sensors(provider_sensor_id),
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
  UNIQUE(provider_sensor_id, observed_from_utc, record_kind)
);

CREATE TABLE provider_sync_runs (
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

CREATE INDEX idx_traffic_location_timestamp ON traffic_data(location_id, timestamp);
CREATE INDEX idx_traffic_classification_timestamp ON traffic_data(data_classification, timestamp);
CREATE INDEX idx_pollution_location_timestamp ON pollution_data(location_id, timestamp);
CREATE INDEX idx_pollution_classification_timestamp ON pollution_data(data_classification, timestamp);
CREATE INDEX idx_merged_location_timestamp ON merged_data(location_id, timestamp);
CREATE INDEX idx_merged_traffic ON merged_data(traffic_id);
CREATE INDEX idx_merged_pollution ON merged_data(pollution_id);
CREATE INDEX idx_openaq_sensor_parameter ON openaq_sensors(parameter, provider_location_id);
CREATE INDEX idx_openaq_observation_sensor_time ON openaq_observations(provider_sensor_id, observed_from_utc);
CREATE INDEX idx_provider_sync_provider_time ON provider_sync_runs(provider, started_at_utc);
CREATE UNIQUE INDEX ux_traffic_source_location_date_road
  ON traffic_data(source, location_id, timestamp, road_intersection_name);
CREATE UNIQUE INDEX ux_synthetic_pollution_observation
  ON pollution_data(source, location_id, timestamp)
  WHERE source='SYNTHETIC DEMONSTRATION DATA';
CREATE UNIQUE INDEX ux_data_import_source_hash
  ON data_imports(source_hash)
  WHERE source_hash IS NOT NULL;
