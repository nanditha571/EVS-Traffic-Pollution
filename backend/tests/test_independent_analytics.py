from datetime import datetime, timedelta, timezone

from backend import database, main
from backend.services.provider_storage import insert_openaq_observation


def _initialize_test_database(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "analytics-test.db")
    database.initialize_database()
    conn = database.get_connection()
    conn.execute(
        """INSERT INTO locations(location_name, latitude, longitude)
           VALUES ('Hebbal', 13.0358, 77.597)"""
    )
    conn.commit()
    return conn


def test_independent_summary_separates_area_openaq_from_location(monkeypatch, tmp_path):
    conn = _initialize_test_database(monkeypatch, tmp_path)
    try:
        conn.execute(
            """INSERT INTO traffic_data(
                   location_id, timestamp, vehicle_count, source, data_classification
               ) VALUES (1, '2024-01-01', 120, 'verified source', 'verified_measured')"""
        )
        conn.execute(
            """INSERT INTO openaq_locations(
                   provider_location_id, name, source_url, discovered_at_utc
               ) VALUES (101, 'Bengaluru station', 'https://example.test/101', '2024-01-01T00:00:00Z')"""
        )
        conn.execute(
            """INSERT INTO openaq_sensors(
                   provider_sensor_id, provider_location_id, parameter, parameter_name,
                   unit, updated_at_utc
               ) VALUES (202, 101, 'pm25', 'PM2.5', 'µg/m³', '2024-01-01T00:00:00Z')"""
        )
        for hour in range(18):
            local = f"2024-01-01T{hour:02d}:00:00+05:30"
            observed = datetime(2023, 12, 31, 18, tzinfo=timezone.utc) + timedelta(hours=hour)
            insert_openaq_observation(conn, {
                "provider_location_id": 101,
                "provider_sensor_id": 202,
                "parameter": "pm25",
                "observed_from_utc": observed.isoformat().replace("+00:00", "Z"),
                "observed_to_utc": (observed + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
                "observed_from_local": local,
                "value": hour + 1,
                "unit": "µg/m³",
                "retrieved_at_utc": "2024-01-02T00:00:00Z",
                "source_url": "https://example.test/101",
            }, "hourly")
        conn.commit()
    finally:
        conn.close()

    area_summary = main.independent_summary(start="2024-01-01", end="2024-01-01")
    assert area_summary["traffic"]["mean_volume"] == 120
    assert area_summary["pollution"]["mean_pm25"] == 9.5
    assert area_summary["pollution"]["pm25_observations"] == 1
    assert area_summary["openaq_area_unassigned"] is True

    hebbal = main.independent_summary(
        location="Hebbal", start="2024-01-01", end="2024-01-01"
    )
    assert hebbal["pollution"]["mean_pm25"] is None
    assert "geographic mapping" in hebbal["pollution_note"]


def test_independent_summary_excludes_incomplete_openaq_days(monkeypatch, tmp_path):
    conn = _initialize_test_database(monkeypatch, tmp_path)
    try:
        conn.execute(
            """INSERT INTO openaq_locations(
                   provider_location_id, name, source_url, discovered_at_utc
               ) VALUES (101, 'Bengaluru station', 'https://example.test/101', '2024-01-01T00:00:00Z')"""
        )
        conn.execute(
            """INSERT INTO openaq_sensors(
                   provider_sensor_id, provider_location_id, parameter, parameter_name,
                   unit, updated_at_utc
               ) VALUES (202, 101, 'pm10', 'PM10', 'µg/m³', '2024-01-01T00:00:00Z')"""
        )
        for hour in range(17):
            local = f"2024-01-01T{hour:02d}:00:00+05:30"
            observed = datetime(2023, 12, 31, 18, tzinfo=timezone.utc) + timedelta(hours=hour)
            insert_openaq_observation(conn, {
                "provider_location_id": 101,
                "provider_sensor_id": 202,
                "parameter": "pm10",
                "observed_from_utc": observed.isoformat().replace("+00:00", "Z"),
                "observed_to_utc": (observed + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
                "observed_from_local": local,
                "value": 20,
                "unit": "µg/m³",
                "retrieved_at_utc": "2024-01-02T00:00:00Z",
                "source_url": "https://example.test/101",
            }, "hourly")
        conn.commit()
    finally:
        conn.close()

    result = main.independent_summary(start="2024-01-01", end="2024-01-01")
    assert result["pollution"]["mean_pm10"] is None
    assert result["pollution"]["pm10_observations"] == 0




def test_locations_remain_selectable_without_matched_observations(monkeypatch, tmp_path):
    conn = _initialize_test_database(monkeypatch, tmp_path)
    conn.close()
    rows = main.locations()
    assert [row["location_name"] for row in rows] == ["Hebbal"]
