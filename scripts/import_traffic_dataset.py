import hashlib
import json
from pathlib import Path

import pandas as pd

from backend.database import get_connection, initialize_database
from backend.services.traffic_import import (
    TRAFFIC_SOURCE,
    TRAFFIC_SOURCE_URL,
    import_traffic_frame,
)

ROOT = Path(__file__).resolve().parents[1]
SOURCE_FILE = ROOT / "data" / "traffic_source.csv"


def main():
    if not SOURCE_FILE.is_file():
        raise FileNotFoundError(f"Traffic dataset not found: {SOURCE_FILE}")

    initialize_database()
    frame = pd.read_csv(SOURCE_FILE)
    source_hash = hashlib.sha256(SOURCE_FILE.read_bytes()).hexdigest()
    conn = get_connection()
    try:
        with conn:
            quality = import_traffic_frame(conn, frame, TRAFFIC_SOURCE)

            old_sample = conn.execute(
                """SELECT import_id, total_records, valid_records
                   FROM data_imports
                   WHERE filename=? AND dataset_type='traffic'
                     AND source_hash IS NULL
                   ORDER BY import_id LIMIT 1""",
                (SOURCE_FILE.name,),
            ).fetchone()
            if old_sample:
                excluded = max(
                    0,
                    int(old_sample["total_records"] or 0) - int(old_sample["valid_records"] or 0),
                )
                conn.execute(
                    """UPDATE data_imports
                       SET rejected_records=0, invalid_records=0, duplicate_records=0,
                           excluded_records=?, data_type='unverified_public',
                           notes='Historical seed imported only the first 1,500 records; remaining rows were omitted by the head(1500) limit, not rejected as invalid.'
                       WHERE import_id=?""",
                    (excluded, old_sample["import_id"]),
                )

            import_row = conn.execute(
                "SELECT import_id FROM data_imports WHERE source_hash=?",
                (source_hash,),
            ).fetchone()
            values = (
                quality["original_records"],
                quality["accepted_records"],
                quality["rejected_records"],
                quality["invalid_records"],
                quality["duplicate_records"],
                quality["excluded_records"],
                TRAFFIC_SOURCE_URL,
                "unverified_public",
                "Source license is CC0; measurement collection method and traffic-volume unit remain unverified.",
                SOURCE_FILE.name,
                source_hash,
            )
            if import_row:
                conn.execute(
                    """UPDATE data_imports
                       SET total_records=?, valid_records=?, rejected_records=?,
                           invalid_records=?, duplicate_records=?, excluded_records=?,
                           source=?, data_type=?, notes=?
                       WHERE import_id=?""",
                    values[:9] + (import_row["import_id"],),
                )
            else:
                conn.execute(
                    """INSERT INTO data_imports(
                           total_records, valid_records, rejected_records, invalid_records,
                           duplicate_records, excluded_records, source, data_type, notes,
                           filename, source_hash, dataset_type, imported_at
                       ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'traffic', ?)""",
                    values[:11] + (pd.Timestamp.now().isoformat(),),
                )

        counts = {
            "traffic_records": conn.execute("SELECT COUNT(*) FROM traffic_data").fetchone()[0],
            "source_records": conn.execute(
                "SELECT COUNT(*) FROM traffic_data WHERE source=?",
                (TRAFFIC_SOURCE,),
            ).fetchone()[0],
            "road_names_missing": conn.execute(
                "SELECT COUNT(*) FROM traffic_data WHERE source=? AND road_intersection_name IS NULL",
                (TRAFFIC_SOURCE,),
            ).fetchone()[0],
            "unverified_public_records": conn.execute(
                "SELECT COUNT(*) FROM traffic_data WHERE source=? AND data_classification='unverified_public'",
                (TRAFFIC_SOURCE,),
            ).fetchone()[0],
        }
        return {**quality, **counts}
    finally:
        conn.close()


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
