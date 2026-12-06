import sqlite3

import pandas as pd

from backend.services.traffic_import import import_traffic_frame


def make_connection():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE locations (
            location_id INTEGER PRIMARY KEY AUTOINCREMENT,
            location_name TEXT NOT NULL UNIQUE,
            latitude REAL,
            longitude REAL,
            description TEXT
        );
        CREATE TABLE traffic_data (
            traffic_id INTEGER PRIMARY KEY AUTOINCREMENT,
            location_id INTEGER NOT NULL,
            timestamp TEXT NOT NULL,
            vehicle_count REAL,
            measurement_duration INTEGER,
            source TEXT,
            road_intersection_name TEXT,
            data_classification TEXT NOT NULL DEFAULT 'unverified_public',
            UNIQUE(source, location_id, timestamp, road_intersection_name)
        );
    """)
    return conn


def test_import_preserves_road_rows_and_is_idempotent():
    conn = make_connection()
    frame = pd.DataFrame({
        "Date": ["2022-01-01", "2022-01-01"],
        "Area Name": ["Indiranagar", "Indiranagar"],
        "Road/Intersection Name": ["100 Feet Road", "CMH Road"],
        "Traffic Volume": [50590, 30825],
    })

    first = import_traffic_frame(conn, frame)
    second = import_traffic_frame(conn, frame)
    rows = conn.execute(
        """SELECT l.location_name, t.road_intersection_name, t.data_classification
           FROM traffic_data t JOIN locations l USING(location_id)
           ORDER BY t.road_intersection_name"""
    ).fetchall()

    assert first["inserted_records"] == 2
    assert second["inserted_records"] == 0
    assert second["already_present_records"] == 2
    assert [row["road_intersection_name"] for row in rows] == ["100 Feet Road", "CMH Road"]
    assert {row["data_classification"] for row in rows} == {"unverified_public"}
    conn.close()


def test_import_backfills_legacy_rows_only_when_the_source_key_is_unique():
    conn = make_connection()
    conn.execute("INSERT INTO locations(location_name) VALUES('Indiranagar')")
    conn.execute(
        """INSERT INTO traffic_data(location_id, timestamp, vehicle_count, source)
           VALUES(1, '2022-01-01T00:00:00', 50590, 'Public Kaggle Bengaluru traffic sample')"""
    )
    frame = pd.DataFrame({
        "Date": ["2022-01-01", "2022-01-01"],
        "Area Name": ["Indiranagar", "Indiranagar"],
        "Road/Intersection Name": ["100 Feet Road", "CMH Road"],
        "Traffic Volume": [50590, 30825],
    })

    result = import_traffic_frame(conn, frame)
    rows = conn.execute(
        "SELECT road_intersection_name FROM traffic_data ORDER BY road_intersection_name"
    ).fetchall()

    assert result["backfilled_legacy_records"] == 1
    assert result["inserted_records"] == 1
    assert [row["road_intersection_name"] for row in rows] == ["100 Feet Road", "CMH Road"]
    conn.close()
