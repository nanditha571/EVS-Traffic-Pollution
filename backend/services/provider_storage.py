import json
from datetime import datetime, timezone


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def start_sync(conn, provider, operation):
    cursor = conn.execute(
        """INSERT INTO provider_sync_runs(provider, operation, status, started_at_utc)
           VALUES (?, ?, 'running', ?)""",
        (provider, operation, utc_now()),
    )
    conn.commit()
    return cursor.lastrowid


def finish_sync(conn, sync_id, status, received=0, inserted=0, error=None):
    conn.execute(
        """UPDATE provider_sync_runs
           SET status=?, completed_at_utc=?, records_received=?, records_inserted=?, error_summary=?
           WHERE sync_id=?""",
        (status, utc_now(), received, inserted, error, sync_id),
    )
    conn.commit()


def store_discovery(conn, stations):
    now = utc_now()
    sensor_count = 0
    for station in stations:
        conn.execute(
            """INSERT INTO openaq_locations(
                   provider_location_id, name, provider_name, latitude, longitude, is_monitor,
                   source_url, license_metadata_json, discovered_at_utc
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(provider_location_id) DO UPDATE SET
                   name=excluded.name, provider_name=excluded.provider_name,
                   latitude=excluded.latitude, longitude=excluded.longitude,
                   is_monitor=excluded.is_monitor, source_url=excluded.source_url,
                   license_metadata_json=excluded.license_metadata_json,
                   discovered_at_utc=excluded.discovered_at_utc""",
            (
                station["location_id"],
                station.get("name") or f"OpenAQ location {station['location_id']}",
                station.get("provider_name"),
                station.get("latitude"),
                station.get("longitude"),
                None if station.get("is_monitor") is None else int(bool(station["is_monitor"])),
                station["source_url"],
                json.dumps(station.get("license_metadata"), separators=(",", ":")),
                now,
            ),
        )
        for sensor in station["sensors"]:
            sensor_id = sensor.get("sensor_id")
            if sensor_id is None:
                continue
            conn.execute(
                """INSERT INTO openaq_sensors(
                       provider_sensor_id, provider_location_id, name, parameter, parameter_name,
                       unit, first_available_utc, last_available_utc, reported_percent_coverage,
                       reported_percent_complete, expected_count, observed_count, latest_value,
                       latest_at_utc, latitude, longitude, updated_at_utc
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(provider_sensor_id) DO UPDATE SET
                       provider_location_id=excluded.provider_location_id,
                       name=excluded.name, parameter=excluded.parameter,
                       parameter_name=excluded.parameter_name, unit=excluded.unit,
                       first_available_utc=excluded.first_available_utc,
                       last_available_utc=excluded.last_available_utc,
                       reported_percent_coverage=excluded.reported_percent_coverage,
                       reported_percent_complete=excluded.reported_percent_complete,
                       expected_count=excluded.expected_count,
                       observed_count=excluded.observed_count,
                       latest_value=excluded.latest_value, latest_at_utc=excluded.latest_at_utc,
                       latitude=excluded.latitude, longitude=excluded.longitude,
                       updated_at_utc=excluded.updated_at_utc""",
                (
                    sensor_id,
                    station["location_id"],
                    sensor.get("name"),
                    sensor["parameter"],
                    sensor.get("parameter_name") or sensor["parameter"],
                    sensor.get("unit") or "",
                    sensor.get("first_available_utc"),
                    sensor.get("last_available_utc"),
                    sensor.get("reported_percent_coverage"),
                    sensor.get("reported_percent_complete"),
                    sensor.get("expected_count"),
                    sensor.get("observed_count"),
                    sensor.get("latest_value"),
                    sensor.get("latest_at_utc"),
                    sensor.get("latitude"),
                    sensor.get("longitude"),
                    now,
                ),
            )
            sensor_count += 1
    conn.commit()
    return {"stations": len(stations), "sensors": sensor_count}


def list_sensors(conn, sensor_ids=None):
    sql = """SELECT s.provider_sensor_id, s.provider_location_id, s.parameter, s.parameter_name,
                    s.unit, s.first_available_utc, s.last_available_utc, s.latest_value,
                    s.reported_percent_coverage, s.reported_percent_complete,
                    s.expected_count, s.observed_count,
                    s.latest_at_utc, s.latitude, s.longitude,
                    l.name AS location_name, l.provider_name, l.latitude AS location_latitude,
                    l.longitude AS location_longitude, l.source_url
             FROM openaq_sensors s
             JOIN openaq_locations l USING(provider_location_id)"""
    params = []
    if sensor_ids is not None:
        if not sensor_ids:
            return []
        placeholders = ",".join("?" for _ in sensor_ids)
        sql += f" WHERE s.provider_sensor_id IN ({placeholders})"
        params.extend(sensor_ids)
    sql += " ORDER BY l.name, s.parameter, s.provider_sensor_id"
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def insert_openaq_observation(conn, record, record_kind):
    cursor = conn.execute(
        """INSERT OR IGNORE INTO openaq_observations(
               provider_measurement_id, provider_location_id, provider_sensor_id, parameter,
               record_kind, observed_from_utc, observed_to_utc, observed_from_local, value, unit,
               latitude, longitude, retrieved_at_utc, source_url
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            record.get("provider_measurement_id"),
            record["provider_location_id"],
            record["provider_sensor_id"],
            record["parameter"],
            record_kind,
            record["observed_from_utc"],
            record["observed_to_utc"],
            record.get("observed_from_local"),
            record["value"],
            record.get("unit") or "",
            record.get("latitude"),
            record.get("longitude"),
            record["retrieved_at_utc"],
            record["source_url"],
        ),
    )
    return cursor.rowcount


