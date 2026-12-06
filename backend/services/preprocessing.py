import numpy as np
import pandas as pd

def clean_columns(frame):
    frame = frame.copy()
    frame.columns = [str(c).strip().lower().replace(" ", "_").replace("/", "_").replace(".", "_") for c in frame.columns]
    if frame.columns.duplicated().any():
        duplicates = frame.columns[frame.columns.duplicated()].unique().tolist()
        raise ValueError(f"CSV has duplicate columns after normalization: {', '.join(duplicates)}")
    return frame

def clean_traffic(frame):
    original_records = len(frame)
    frame = clean_columns(frame)
    aliases = {
        "traffic_volume": "vehicle_count",
        "area_name": "location_name",
        "date": "timestamp",
    }
    frame = frame.rename(columns=aliases)
    if frame.columns.duplicated().any():
        duplicates = frame.columns[frame.columns.duplicated()].unique().tolist()
        raise ValueError(f"CSV has conflicting traffic columns: {', '.join(duplicates)}")
    if "timestamp" not in frame:
        raise ValueError("Traffic CSV requires a date or timestamp column")
    if "vehicle_count" not in frame:
        raise ValueError("Traffic CSV requires a traffic volume column")
    if "location_name" not in frame:
        raise ValueError("Traffic CSV requires an area or location column")

    frame["timestamp"] = pd.to_datetime(frame["timestamp"], errors="coerce")
    frame["vehicle_count"] = pd.to_numeric(frame["vehicle_count"], errors="coerce")
    frame["location_name"] = frame["location_name"].astype("string").str.strip()
    if "road_intersection_name" in frame:
        frame["road_intersection_name"] = frame["road_intersection_name"].astype("string").str.strip()
        frame["road_intersection_name"] = frame["road_intersection_name"].replace("", pd.NA)
    else:
        frame["road_intersection_name"] = pd.NA

    duplicate_mask = frame.duplicated(keep="first")
    duplicate_records = int(duplicate_mask.sum())
    frame = frame.loc[~duplicate_mask].copy()

    reasons = pd.Series("", index=frame.index, dtype="string")
    checks = [
        (frame["timestamp"].isna(), "invalid_timestamp"),
        (frame["location_name"].isna() | frame["location_name"].eq(""), "missing_location"),
        (frame["vehicle_count"].isna(), "missing_or_invalid_traffic_volume"),
        (
            frame["vehicle_count"].notna() & ~np.isfinite(frame["vehicle_count"]),
            "non_finite_traffic_volume",
        ),
        (frame["vehicle_count"].notna() & (frame["vehicle_count"] < 0), "negative_traffic_volume"),
    ]
    for mask, reason in checks:
        reasons.loc[reasons.eq("") & mask] = reason

    invalid_mask = reasons.ne("")
    rejection_reasons = reasons.loc[invalid_mask].value_counts().to_dict()
    invalid_records = int(invalid_mask.sum())
    clean = frame.loc[~invalid_mask].copy()
    quality = {
        "original_records": original_records,
        "valid_records": len(clean),
        "accepted_records": len(clean),
        "invalid_records": invalid_records,
        "duplicate_records": duplicate_records,
        "excluded_records": 0,
        "rejected_records": invalid_records + duplicate_records,
        "rejection_reasons": rejection_reasons,
    }
    return clean, quality

def clean_pollution(frame):
    original_records = len(frame)
    frame = clean_columns(frame)
    aliases = {"pm2_5": "pm25", "pm_2_5": "pm25", "pm10": "pm10", "date": "timestamp", "time": "timestamp",
               "station_name": "location_name", "location": "location_name"}
    frame = frame.rename(columns=aliases)
    if frame.columns.duplicated().any():
        duplicates = frame.columns[frame.columns.duplicated()].unique().tolist()
        raise ValueError(f"CSV has conflicting pollution columns: {', '.join(duplicates)}")
    candidates = [c for c in ["timestamp", "from_date", "last_update"] if c in frame]
    if not candidates:
        raise ValueError("Pollution CSV requires a timestamp/date column")
    if not any(column in frame for column in ("pm25", "pm10")):
        raise ValueError("Pollution CSV requires a PM2.5 or PM10 column")
    if "location_name" not in frame:
        raise ValueError("Pollution CSV requires a station or location column")
    ts = candidates[0]
    frame["timestamp"] = pd.to_datetime(frame[ts], errors="coerce")
    for col in ["pm25", "pm10", "temperature", "humidity", "wind_speed"]:
        if col in frame:
            frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame["location_name"] = frame["location_name"].astype("string").str.strip()
    duplicate_mask = frame.duplicated(keep="first")
    duplicate_records = int(duplicate_mask.sum())
    frame = frame.loc[~duplicate_mask].copy()
    invalid_mask = (
        frame["timestamp"].isna()
        | frame["location_name"].isna()
        | frame["location_name"].eq("")
    )
    invalid_records = int(invalid_mask.sum())
    clean = frame.loc[~invalid_mask].copy()
    quality = {
        "original_records": original_records,
        "valid_records": len(clean),
        "accepted_records": len(clean),
        "invalid_records": invalid_records,
        "duplicate_records": duplicate_records,
        "excluded_records": 0,
        "rejected_records": invalid_records + duplicate_records,
        "rejection_reasons": {
            "invalid_timestamp": int(frame["timestamp"].isna().sum()),
            "missing_location": int((frame["location_name"].isna() | frame["location_name"].eq("")).sum()),
        },
    }
    return clean, quality
