from datetime import datetime

from .preprocessing import clean_pollution
from .traffic_import import import_traffic_frame

DATA_CLASSIFICATIONS = {
    "verified_measured",
    "unverified_public",
    "estimated_modelled",
    "demonstration",
}


def add_location(conn, name, lat=None, lon=None):
    row = conn.execute("SELECT location_id FROM locations WHERE location_name=?", (name,)).fetchone()
    if row:
        return row["location_id"]
    cur = conn.execute(
        """INSERT INTO locations(location_name, latitude, longitude, description)
           VALUES (?, ?, ?, 'Imported location; coordinates not verified')""",
        (name, lat, lon),
    )
    return cur.lastrowid


def process_uploaded(conn, frame, dataset_type, filename, source="User upload", data_type="unverified_public"):
    if data_type not in DATA_CLASSIFICATIONS:
        raise ValueError(f"Unsupported data classification: {data_type}")

    if dataset_type == "traffic":
        quality = import_traffic_frame(conn, frame, source, data_type)
    elif dataset_type == "pollution":
        clean, quality = clean_pollution(frame)
        for _, row in clean.iterrows():
            location_id = add_location(conn, str(row["location_name"]))
            conn.execute(
                """INSERT INTO pollution_data(
                       location_id, timestamp, pm25, pm10, temperature, humidity,
                       wind_speed, source, data_classification
                   ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    location_id,
                    row["timestamp"].isoformat(),
                    row.get("pm25") if "pm25" in row else None,
                    row.get("pm10") if "pm10" in row else None,
                    row.get("temperature") if "temperature" in row else None,
                    row.get("humidity") if "humidity" in row else None,
                    row.get("wind_speed") if "wind_speed" in row else None,
                    source,
                    data_type,
                ),
            )
    else:
        raise ValueError(f"Unsupported dataset type: {dataset_type}")

    quality.setdefault("accepted_records", quality.get("valid_records", 0))
    quality.setdefault("invalid_records", quality.get("rejected_records", 0))
    quality.setdefault("duplicate_records", 0)
    quality.setdefault("excluded_records", 0)
    conn.execute(
        """INSERT INTO data_imports(
               filename, dataset_type, imported_at, total_records, valid_records,
               rejected_records, source, data_type, invalid_records, duplicate_records,
               excluded_records, notes
           ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            filename,
            dataset_type,
            datetime.now().isoformat(),
            quality.get("original_records", 0),
            quality["accepted_records"],
            quality.get("rejected_records", 0),
            source,
            data_type,
            quality["invalid_records"],
            quality["duplicate_records"],
            quality["excluded_records"],
            "User-uploaded data is unverified until provenance is documented.",
        ),
    )
    return quality
