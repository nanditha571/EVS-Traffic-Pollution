import hashlib
import pandas as pd
from pathlib import Path

from ..database import get_connection, initialize_database
from .traffic_import import TRAFFIC_SOURCE, TRAFFIC_SOURCE_URL, import_traffic_frame

ROOT = Path(__file__).resolve().parent.parent.parent


def _record_import(conn, filename, dataset_type, total, quality, source, data_type, source_hash=None, notes=None):
    existing = None
    if source_hash:
        existing = conn.execute(
            "SELECT import_id FROM data_imports WHERE source_hash=?",
            (source_hash,),
        ).fetchone()
    if existing:
        conn.execute(
            """UPDATE data_imports
               SET total_records=?, valid_records=?, rejected_records=?, source=?,
                   data_type=?, invalid_records=?, duplicate_records=?, excluded_records=?, notes=?
               WHERE import_id=?""",
            (
                total,
                quality["accepted_records"],
                quality["rejected_records"],
                source,
                data_type,
                quality["invalid_records"],
                quality["duplicate_records"],
                quality["excluded_records"],
                notes,
                existing["import_id"],
            ),
        )
        return
    conn.execute(
        """INSERT INTO data_imports(
               filename, dataset_type, imported_at, total_records, valid_records,
               rejected_records, source, data_type, invalid_records, duplicate_records,
               excluded_records, source_hash, notes
           ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            filename,
            dataset_type,
            pd.Timestamp.now().isoformat(),
            total,
            quality["accepted_records"],
            quality["rejected_records"],
            source,
            data_type,
            quality["invalid_records"],
            quality["duplicate_records"],
            quality["excluded_records"],
            source_hash,
            notes,
        ),
    )


def seed():
    initialize_database()
    conn = get_connection()
    try:
        with conn:
            coords = {
                "Silk Board": (12.9172, 77.6227), "Hebbal": (13.0358, 77.5970),
                "Whitefield": (12.9698, 77.7499), "Indiranagar": (12.9784, 77.6408),
                "Koramangala": (12.9352, 77.6245), "Jayanagar": (12.9308, 77.5838),
                "Yeshwanthpur": (13.0220, 77.5541), "M.G. Road": (12.9758, 77.6068)
            }
            locations = {}
            for name, (lat, lon) in coords.items():
                conn.execute(
                    """INSERT OR IGNORE INTO locations(
                           location_name, latitude, longitude, description
                       ) VALUES(?, ?, ?, 'Demonstration locality coordinate')""",
                    (name, lat, lon),
                )
                row = conn.execute(
                    "SELECT location_id FROM locations WHERE location_name=?",
                    (name,),
                ).fetchone()
                locations[name] = row["location_id"]

            source_traffic = ROOT / "data" / "traffic_source.csv"
            if source_traffic.exists():
                traffic = pd.read_csv(source_traffic)
                quality = import_traffic_frame(conn, traffic, TRAFFIC_SOURCE)
                source_hash = hashlib.sha256(source_traffic.read_bytes()).hexdigest()
                _record_import(
                    conn,
                    source_traffic.name,
                    "traffic",
                    quality["original_records"],
                    quality,
                    TRAFFIC_SOURCE_URL,
                    "unverified_public",
                    source_hash=source_hash,
                    notes="Public dataset; measurement method and traffic-volume unit are not verified.",
                )
                locations.update({
                    row["location_name"]: row["location_id"]
                    for row in conn.execute(
                        "SELECT location_id, location_name FROM locations"
                    ).fetchall()
                })

            import numpy as np

            rng = np.random.default_rng(42)
            start = pd.Timestamp("2024-01-01")
            for day in range(180):
                for hour in range(24):
                    ts = start + pd.Timedelta(days=day, hours=hour)
                    hour_effect = 12 if hour in (8, 9, 18, 19, 20) else 4
                    for location_id in locations.values():
                        pm25 = max(8, 32 + hour_effect + rng.normal(0, 8))
                        pm10 = max(18, pm25 * 1.55 + rng.normal(0, 12))
                        temp = 24 + 7 * np.sin((hour - 6) / 24 * 2 * np.pi) + rng.normal(0, 1)
                        humidity = 70 - 0.8 * temp + rng.normal(0, 5)
                        wind = max(0.2, 2.5 + rng.normal(0, 0.8))
                        conn.execute(
                            """INSERT OR IGNORE INTO pollution_data(
                                   location_id, timestamp, pm25, pm10, temperature, humidity,
                                   wind_speed, source, data_classification
                               ) VALUES(?, ?, ?, ?, ?, ?, ?, 'SYNTHETIC DEMONSTRATION DATA', 'demonstration')""",
                            (location_id, ts.isoformat(), pm25, pm10, temp, humidity, wind),
                        )

            demo_total = 180 * 24 * len(locations)
            demo_import = conn.execute(
                """SELECT import_id FROM data_imports
                   WHERE filename='synthetic_demo.csv' AND dataset_type='pollution'"""
            ).fetchone()
            if not demo_import:
                _record_import(
                    conn,
                    "synthetic_demo.csv",
                    "pollution",
                    demo_total,
                    {
                        "accepted_records": demo_total,
                        "rejected_records": 0,
                        "invalid_records": 0,
                        "duplicate_records": 0,
                        "excluded_records": 0,
                    },
                    "Synthetic generator; not a real measurement",
                    "demonstration",
                    notes="Generated on demand for the demonstration mode; no CSV file is stored.",
                )

            traffic_rows = conn.execute(
                """SELECT traffic_id, location_id, timestamp, vehicle_count FROM traffic_data
                   WHERE data_classification='unverified_public'"""
            ).fetchall()
            for traffic_row in traffic_rows:
                pollution_row = conn.execute(
                    """SELECT pollution_id, pm25, pm10 FROM pollution_data
                       WHERE location_id=? AND data_classification='demonstration'
                       ORDER BY timestamp LIMIT 1""",
                    (traffic_row["location_id"],),
                ).fetchone()
                if pollution_row:
                    conn.execute(
                        """INSERT INTO merged_data(
                               location_id, traffic_id, pollution_id, timestamp,
                               vehicle_count, pm25, pm10
                           ) SELECT ?, ?, ?, ?, ?, ?, ?
                           WHERE NOT EXISTS (
                               SELECT 1 FROM merged_data WHERE traffic_id=? AND pollution_id=?
                           )""",
                        (
                            traffic_row["location_id"],
                            traffic_row["traffic_id"],
                            pollution_row["pollution_id"],
                            pd.Timestamp(traffic_row["timestamp"]).floor("D").isoformat(),
                            traffic_row["vehicle_count"],
                            pollution_row["pm25"],
                            pollution_row["pm10"],
                            traffic_row["traffic_id"],
                            pollution_row["pollution_id"],
                        ),
                    )
        return {"traffic_records": quality["accepted_records"] if source_traffic.exists() else 0}
    finally:
        conn.close()
