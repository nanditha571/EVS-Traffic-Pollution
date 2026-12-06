import pandas as pd

from .preprocessing import clean_traffic

TRAFFIC_SOURCE = "Public Kaggle Bengaluru traffic sample"
TRAFFIC_SOURCE_URL = "https://www.kaggle.com/datasets/preethamgouda/banglore-city-traffic-dataset"


def _basic_key(timestamp, location_name, vehicle_count):
    return (str(timestamp), str(location_name), float(vehicle_count))


def import_traffic_frame(conn, frame, source=TRAFFIC_SOURCE, data_classification="unverified_public"):
    clean, quality = clean_traffic(frame)
    source_by_basic_key = {}
    for _, row in clean.iterrows():
        key = _basic_key(row["timestamp"].isoformat(), row["location_name"], row["vehicle_count"])
        if key in source_by_basic_key:
            raise ValueError(f"Traffic rows cannot be uniquely reconciled using date, area, and volume: {key}")
        source_by_basic_key[key] = row

    existing_rows = conn.execute(
        """SELECT t.traffic_id, t.timestamp, t.vehicle_count, t.road_intersection_name,
                  l.location_name
           FROM traffic_data t
           JOIN locations l ON l.location_id=t.location_id
           WHERE t.source=?""",
        (source,),
    ).fetchall()
    existing_keys = set()
    legacy_rows = {}
    for row in existing_rows:
        key = _basic_key(row["timestamp"], row["location_name"], row["vehicle_count"])
        if row["road_intersection_name"] is None:
            if key in legacy_rows:
                raise ValueError(f"Multiple legacy traffic rows share an ambiguous key: {key}")
            legacy_rows[key] = row["traffic_id"]
        else:
            existing_keys.add(
                (row["location_name"], row["timestamp"], float(row["vehicle_count"]), row["road_intersection_name"])
            )

    missing_legacy = set(legacy_rows) - set(source_by_basic_key)
    if missing_legacy:
        raise ValueError(f"Could not reconcile {len(missing_legacy)} existing traffic records to the source file")

    backfilled = 0
    for key, traffic_id in legacy_rows.items():
        source_row = source_by_basic_key[key]
        road_name = source_row["road_intersection_name"]
        road_name = None if pd.isna(road_name) else str(road_name)
        conn.execute(
            """UPDATE traffic_data
               SET road_intersection_name=?, measurement_duration=NULL, data_classification=?
               WHERE traffic_id=?""",
            (road_name, data_classification, traffic_id),
        )
        if road_name is not None:
            existing_keys.add(
                (key[1], key[0], key[2], road_name)
            )
        backfilled += 1

    inserted = 0
    already_present = 0
    for _, row in clean.iterrows():
        timestamp = row["timestamp"].isoformat()
        location_name = str(row["location_name"])
        vehicle_count = float(row["vehicle_count"])
        road_name = None if pd.isna(row["road_intersection_name"]) else str(row["road_intersection_name"])
        record_key = (location_name, timestamp, vehicle_count, road_name)
        if record_key in existing_keys:
            already_present += 1
            continue

        location = conn.execute(
            "SELECT location_id FROM locations WHERE location_name=?",
            (location_name,),
        ).fetchone()
        if location is None:
            cursor = conn.execute(
                """INSERT INTO locations(location_name, description)
                   VALUES(?, 'Unverified public traffic sample')""",
                (location_name,),
            )
            location_id = cursor.lastrowid
        else:
            location_id = location["location_id"]

        conn.execute(
            """INSERT INTO traffic_data(
                   location_id, timestamp, vehicle_count, measurement_duration,
                   source, road_intersection_name, data_classification
               ) VALUES(?, ?, ?, NULL, ?, ?, ?)""",
               (location_id, timestamp, vehicle_count, source, road_name, data_classification),
        )
        existing_keys.add(record_key)
        inserted += 1

    return {
        **quality,
        "inserted_records": inserted,
        "backfilled_legacy_records": backfilled,
        "already_present_records": already_present,
    }
