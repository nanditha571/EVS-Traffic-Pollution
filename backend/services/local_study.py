"""Exploratory local CSV analysis. No records are promoted to verified measurements."""
from functools import lru_cache
from threading import Lock
from pathlib import Path

import pandas as pd
from scipy.stats import pearsonr, spearmanr
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[2]
DATED = ROOT / "Banglore_traffic_Dataset.csv"
ROUTES = ROOT / "bangalore_routes.csv"
LOCK = Lock()
METRICS = {"volume": "Traffic Volume", "speed": "Average Speed",
           "congestion": "Congestion Level", "index": "Travel Time Index"}
AREA, ROAD = "Area Name", "Road/Intersection Name"


def stamp(path):
    if not path.is_file():
        raise HTTPException(503, f"Missing project file: {path.name}")
    return path.stat().st_mtime_ns


@lru_cache(maxsize=1)
def dated(version):
    df = pd.read_csv(DATED, usecols=["Date", AREA, ROAD, *METRICS.values()])
    return df.drop_duplicates(["Date", AREA, ROAD])


def traffic(location, start, end, road):
    df = dated(stamp(DATED))
    areas = sorted(df[AREA].unique())
    subset = df[df[AREA] == location]
    roads = sorted(subset[ROAD].unique())
    if road:
        subset = subset[subset[ROAD] == road]
    selected = subset[subset.Date.between(str(start), str(end))]
    daily = selected.groupby("Date")[list(METRICS.values())].mean()
    daily.columns = list(METRICS)
    daily["roads"] = selected.groupby("Date")[ROAD].agg(lambda r: ", ".join(sorted(r)))
    return dict(areas=areas, roads=roads, records=len(selected),
                first=subset.Date.min() if len(subset) else None,
                last=subset.Date.max() if len(subset) else None,
                rows=daily.reset_index().rename(columns={"Date":"date"}).to_dict("records"))


def pair(rows, daily, metric, pm):
    lookup = {r["date"]:r for r in daily if r.get(pm) is not None}
    pairs = []
    for row in rows:
        if row["date"] in lookup:
            match = lookup[row["date"]]
            row.update(pm=match[pm], source=match[pm+"_source"])
            pairs.append(row)
    x, y = [r[metric] for r in pairs], [r["pm"] for r in pairs]
    stats = {"matched":len(pairs)}
    if len(x) >= 7 and len(set(x)) > 1 and len(set(y)) > 1:
        stats.update(pearson=float(pearsonr(x,y)[0]), spearman=float(spearmanr(x,y)[0]))
        if metric == "volume":
            tx, ty = pd.Series(x).quantile(.75), pd.Series(y).quantile(.75)
            for row in pairs:
                row["high"] = bool(row[metric] >= tx and row["pm"] >= ty)
    return stats


@lru_cache(maxsize=1)
def patterns(version):
    groups = ["day_of_week", "weather", "hour", "is_peak"]
    fields = ["vehicles", "speed", "distance", "travel_time", "signal_time", "road_capacity"]
    parts = []
    for df in pd.read_csv(ROUTES, usecols=groups+fields, chunksize=100000):
        df["n"] = 1
        parts.append(df.groupby(groups).sum())
    return pd.concat(parts).groupby(level=groups).sum().reset_index().to_dict("records")


def routes():
    with LOCK:
        return patterns(stamp(ROUTES))
