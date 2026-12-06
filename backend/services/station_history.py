"""Independent station history. Never writes to the matched traffic dataset."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from functools import lru_cache
from math import asin, cos, isfinite, radians, sin, sqrt
from statistics import fmean, median, quantiles
from time import time
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from .openaq_service import OpenAQClient, normalize_parameter
from .provider_http import ProviderAPIError, get_json

PM = ("pm25", "pm10")
IST = ZoneInfo("Asia/Kolkata")
MIN_HOURS = 18
NETWORK = ("cpcb", "caaqm", "kspcb")


def local_date(timestamp):
    return datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(IST).date()


def latest_catalog_date(stations):
    return max((local_date(sensor["last_available_utc"])
                for station in stations if str(station["provider_name"]).lower() in NETWORK
                for sensor in station["sensors"]
                if sensor["parameter"] in PM and sensor["last_available_utc"]), default=None)


@lru_cache(maxsize=32)
def archive(key, resource, start, end, epoch):
    query = {"city": "Bengaluru", "source": "cpcb_caaqm"}
    if start:
        query.update(agg="daily", start=start, end=end, parameter=["PM2.5", "PM10"])
    result = get_json(
        f"https://airquality.xkdr.org/v1/{resource}?{urlencode(query, doseq=True)}",
        {"Authorization": "Bearer " + key, "User-Agent": "EcoTraffic/1.0"}, "XKDR",
    )
    if (not isinstance(result, dict) or not isinstance(result.get("data"), list)
            or result.get("meta", {}).get("truncated")):
        raise ProviderAPIError("XKDR returned an incomplete response")
    return result["data"]


@lru_cache(maxsize=128)
def openaq_days(key, sensor_id, start, end, epoch):
    return OpenAQClient(key).get_days(sensor_id, start, end)


def distance(a, b):
    lat1, lat2 = radians(a["latitude"]), radians(b["latitude"])
    dlon = radians(b["longitude"] - a["longitude"])
    return 12742 * asin(sqrt(sin((lat1-lat2)/2)**2 + cos(lat1)*cos(lat2)*sin(dlon/2)**2))


def overlaps(sensor, start, end):
    first, last = sensor["first_available_utc"], sensor["last_available_utc"]
    # A recently active sensor may have new data since discovery.
    return (not first or local_date(first) <= end) and (
        not last or local_date(last) >= start or
        (sensor.get("discovered") and local_date(last) >= local_date(sensor["discovered"]) - timedelta(days=60))
    )


def catalog(stations, archived, start, end):
    groups = {}
    def group(name, row):
        lat, lon = row.get("latitude"), row.get("longitude")
        if not name or lat is None or lon is None:
            return None
        # Merge only identical station names and coordinates (to ~10 m precision).
        key = (name.strip().lower(), round(lat, 4), round(lon, 4))
        return groups.setdefault(key, dict(name=name, latitude=lat, longitude=lon,
                                            sensors=[], archive_id=None, readings={}))
    for row in stations:
        if str(row["provider_name"]).lower() not in NETWORK:
            continue
        site = group(row["name"], row)
        if site is not None:
            for sensor in row["sensors"]:
                if overlaps(dict(sensor, discovered=row["discovered_at_utc"]), start, end):
                    site["sensors"].append(sensor)
    for row in archived:
        if row["first_seen"][:10] > str(end) or row["last_seen"][:10] < str(start):
            continue
        site = group(row["station_name"], row)
        if site is not None:
            site["archive_id"] = row["station_id"]
    return [site for site in groups.values() if site["sensors"] or site["archive_id"]]


def accept(site, days, day, field, value, hours, unit, source):
    if day not in days or field not in PM or unit not in ("µg/m³", "μg/m³", "ug/m3"):
        return
    if not isinstance(hours, (float, int)) or not MIN_HOURS <= hours <= 24:
        return
    if not isinstance(value, (float, int)) or not isfinite(value) or value < 0:
        return
    # OpenAQ is processed first. Never count a station twice for the same pollutant/day.
    site["readings"].setdefault((day, field), (value, source))


def mean(values):
    return round(fmean(values), 2) if values else None


def summarize(sites, days, warnings):
    daily = []
    for day in sorted(days):
        row = {"date": day}
        for field in PM:
            samples = [s["readings"][day, field] for s in sites if (day, field) in s["readings"]]
            row[field] = fmean(v for v, _ in samples) if samples else None
            row[field + "_source"] = ", ".join(sorted({source for _, source in samples})) or None
        daily.append(row)
    stations = []
    sources = set()
    for site in sites:
        row = {k: site[k] for k in ("name", "latitude", "longitude")}
        row["distance_km"] = site.get("distance_km")
        for field in PM:
            values = [v for (_, p), (v, _) in site["readings"].items() if p == field]
            row[field] = mean(values)
            row[field + "_days"] = len(values)
        providers = {source for _, source in site["readings"].values()}
        row["source"] = ", ".join(sorted(providers))
        sources.update(providers)
        stations.append(row)
    covered = [d["date"] for d in daily if any(d[p] is not None for p in PM)]
    stats = dict(coverage_start=min(covered, default=None), coverage_end=max(covered, default=None))
    for field in PM:
        values = [d[field] for d in daily if d[field] is not None]
        stats["mean_" + field] = mean(values)
        stats[field + "_observations"] = len(values)
    return dict(pollution=stats, daily=daily, stations=stations, sources=sorted(sources),
                warnings=sorted(set(warnings)))


def compare_pm25(sites, days, summaries):
    """Compare the same local dates across sufficiently complete reporting stations."""
    common = set(days)
    eligible = []
    for site, summary in zip(sites, summaries):
        if summary["pm25_days"] * 4 < 3 * len(days):
            continue
        eligible.append((site, summary))
        common.intersection_update(day for day, p in site["readings"] if p == "pm25")
    result = dict(eligible=len(eligible), threshold=None, dates=sorted(common) if eligible else [])
    if len(eligible) < 4 or len(common) * 2 < len(days):
        return result
    means = []
    for site, summary in eligible:
        readings = [site["readings"][day, "pm25"] for day in result["dates"]]
        summary["comparison_mean"] = mean([v for v, _ in readings])
        summary["comparison_source"] = ", ".join(sorted({source for _, source in readings}))
        means.append(summary["comparison_mean"])
    threshold = quantiles(means, n=4, method="inclusive")[2]
    middle = median(means)
    result.update(threshold=threshold, median=middle)
    for _, summary in eligible:
        value = summary["comparison_mean"]
        summary["pm25_hotspot"] = value >= threshold and value > middle
    return result


def history(settings, stations, point, start, end, warnings):
    epoch = int(time() // 3600)
    archived = []
    if settings.xkdr_api_key:
        try:
            archived = archive(settings.xkdr_api_key, "stations", None, None, epoch)
        except ProviderAPIError as exc:
            warnings.append(str(exc))
    days = {str(start + timedelta(days=i)) for i in range((end-start).days + 1)}
    sites = catalog(stations, archived, start, end)
    if point and sites:
        site = min(sites, key=lambda s: distance(point, s))
        km = distance(point, site)
        if km > 10:
            warnings.append("No station within 10 km. Select All locations to view Bengaluru stations.")
            sites = []
        else:
            site["distance_km"] = round(km, 2)
            sites = [site]

    def fetch(task):
        site, sensor = task
        try:
            rows = openaq_days(settings.openaq_api_key, sensor["provider_sensor_id"], start, end, epoch)
            return site, sensor, rows, None
        except ProviderAPIError as exc:
            return site, sensor, [], str(exc)

    tasks = [(s, sensor) for s in sites for sensor in s["sensors"]]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for site, sensor, rows, error in pool.map(fetch, tasks):
            if error:
                warnings.append(error)
            for row in rows:
                if (row.get("flagInfo") or {}).get("hasFlags"):
                    continue
                period = row.get("period") or {}
                local = (period.get("datetimeFrom") or {}).get("local") or ""
                param = row.get("parameter") or {}
                if normalize_parameter(param.get("name")) != sensor["parameter"]:
                    continue
                accept(site, days, local[:10], sensor["parameter"], row.get("value"),
                       (row.get("coverage") or {}).get("observedCount"), param.get("units"), "OpenAQ")

    missing = {s["archive_id"]: s for s in sites
               if s["archive_id"] and len(s["readings"]) < 2 * len(days)}
    if missing:
        # Bound city-wide results below the public trial's 10,000-row cap.
        for offset in range(0, len(days), 120):
            first = start + timedelta(days=offset)
            try:
                rows = archive(settings.xkdr_api_key, "measurements", first,
                               min(end, first + timedelta(days=119)), epoch)
            except ProviderAPIError as exc:
                warnings.append(str(exc))
                continue
            for row in rows:
                site = missing.get(row.get("station_id"))
                if site is not None and row.get("min") is not None and row["min"] >= 0:
                    accept(site, days, row["period_start"][:10], normalize_parameter(row["parameter_name"]),
                           row.get("mean"), row.get("n"), row.get("unit"), "XKDR")
    result = summarize(sites, days, warnings)
    if point is None:
        result["pm25_comparison"] = compare_pm25(sites, days, result["stations"])
    return result
