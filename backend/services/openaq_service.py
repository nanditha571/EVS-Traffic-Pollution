import math
from datetime import date, datetime, time, timezone
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .provider_http import ProviderAPIError, get_json


OPENAQ_BASE_URL = "https://api.openaq.org/v3"
BENGALURU_COORDINATES = "12.9716,77.5946"
BENGALURU_RADIUS_METERS = 25000
PAGE_LIMIT = 1000


def _as_utc(value, end_of_day=False, timezone_name="Asia/Kolkata"):
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            local_timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise ValueError(f"Unknown APP_TIMEZONE: {timezone_name}") from error
        parsed_date = date.fromisoformat(str(value))
        parsed = datetime.combine(
            parsed_date, time(23, 59, 59) if end_of_day else time.min
        ).replace(tzinfo=local_timezone)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def normalize_parameter(name):
    normalized = str(name or "").strip().lower().replace(" ", "").replace(".", "")
    if normalized in {"pm25", "pm2_5"}:
        return "pm25"
    if normalized == "pm10":
        return "pm10"
    return None


def _utc_datetime(value):
    if isinstance(value, dict):
        return value.get("utc")
    return None


def _coordinates(value):
    coordinates = value.get("coordinates") or {}
    return coordinates.get("latitude"), coordinates.get("longitude")


class OpenAQClient:
    def __init__(self, api_key, timeout=30, opener=None, sleep=None, app_timezone="Asia/Kolkata"):
        if not api_key:
            raise ProviderAPIError("OpenAQ API key is not configured")
        self.api_key = api_key
        self.timeout = timeout
        self.opener = opener
        self.sleep = sleep
        self.app_timezone = app_timezone

    def _get(self, path, params=None):
        query = urlencode(params or {})
        url = f"{OPENAQ_BASE_URL}{path}"
        if query:
            url = f"{url}?{query}"
        kwargs = {
            "headers": {"X-API-Key": self.api_key, "Accept": "application/json"},
            "provider": "OpenAQ",
            "timeout": self.timeout,
        }
        if self.opener is not None:
            kwargs["opener"] = self.opener
        if self.sleep is not None:
            kwargs["sleep"] = self.sleep
        response = get_json(url, **kwargs)
        if not isinstance(response, dict) or not isinstance(response.get("results"), list):
            raise ProviderAPIError("OpenAQ returned an unexpected response shape")
        return response

    def _get_all(self, path, params=None):
        results = []
        page = 1
        while page <= 1000:
            query = dict(params or {})
            query.update({"limit": PAGE_LIMIT, "page": page})
            response = self._get(path, query)
            page_results = response["results"]
            results.extend(page_results)
            meta = response.get("meta") or {}
            found = meta.get("found")
            if not page_results or len(page_results) < PAGE_LIMIT:
                break
            if isinstance(found, int) and len(results) >= found:
                break
            page += 1
        else:
            raise ProviderAPIError("OpenAQ pagination exceeded the safety limit")
        return results

    def test_authentication(self):
        self._get("/locations", {"iso": "IN", "limit": 1, "page": 1})
        return True

    def discover_bengaluru(self):
        locations = self._get_all(
            "/locations",
            {
                "coordinates": BENGALURU_COORDINATES,
                "radius": BENGALURU_RADIUS_METERS,
                "iso": "IN",
            },
        )
        stations = []
        for location in locations:
            location_id = location.get("id")
            if location_id is None:
                continue
            sensors = self._get_all(f"/locations/{location_id}/sensors")
            pm_sensors = []
            for sensor in sensors:
                parameter = sensor.get("parameter") or {}
                pollutant = normalize_parameter(parameter.get("name"))
                if pollutant is None:
                    continue
                latitude, longitude = _coordinates(
                    sensor if sensor.get("coordinates") else location
                )
                latest = sensor.get("latest") or {}
                coverage = sensor.get("coverage") or {}
                pm_sensors.append({
                    "sensor_id": sensor.get("id"),
                    "name": sensor.get("name"),
                    "parameter": pollutant,
                    "parameter_name": parameter.get("name"),
                    "unit": parameter.get("units"),
                    "first_available_utc": _utc_datetime(sensor.get("datetimeFirst")),
                    "last_available_utc": _utc_datetime(sensor.get("datetimeLast")),
                    "reported_percent_coverage": coverage.get("percentCoverage"),
                    "reported_percent_complete": coverage.get("percentComplete"),
                    "expected_count": coverage.get("expectedCount"),
                    "observed_count": coverage.get("observedCount"),
                    "latest_value": latest.get("value"),
                    "latest_at_utc": _utc_datetime(latest.get("datetime")),
                    "latitude": latitude,
                    "longitude": longitude,
                })
            if not pm_sensors:
                continue
            provider = location.get("provider")
            if isinstance(provider, dict):
                provider = provider.get("name")
            latitude, longitude = _coordinates(location)
            stations.append({
                "location_id": location_id,
                "name": location.get("name"),
                "provider_name": provider,
                "latitude": latitude,
                "longitude": longitude,
                "is_monitor": location.get("isMonitor"),
                "source_url": f"https://explore.openaq.org/locations/{location_id}",
                "license_metadata": location.get("licenses"),
                "sensors": pm_sensors,
            })
        return stations

    def get_latest(self, location_id):
        return self._get_all(f"/locations/{int(location_id)}/latest")

    def get_days(self, sensor_id, start, end):
        return self._get_all(f"/sensors/{int(sensor_id)}/days", {
            "date_from": start, "date_to": end,
        })

    def get_hourly_measurements(self, sensor_id, start, end):
        return self._get_all(
            f"/sensors/{int(sensor_id)}/hours",
            {
                "datetime_from": _as_utc(start, timezone_name=self.app_timezone),
                "datetime_to": _as_utc(
                    end, end_of_day=True, timezone_name=self.app_timezone
                ),
            },
        )


def measurement_record(result, sensor, retrieved_at_utc):
    period = result.get("period") or {}
    start = _utc_datetime(period.get("datetimeFrom"))
    end = _utc_datetime(period.get("datetimeTo"))
    if not start or not end or result.get("value") is None:
        return None
    try:
        value = float(result["value"])
    except (TypeError, ValueError):
        raise ProviderAPIError("OpenAQ returned a non-numeric hourly value") from None
    if not math.isfinite(value):
        raise ProviderAPIError("OpenAQ returned a non-finite hourly value")
    latitude, longitude = _coordinates(result)
    parameter = result.get("parameter") or {}
    return {
        "provider_measurement_id": result.get("id"),
        "provider_location_id": sensor["provider_location_id"],
        "provider_sensor_id": sensor["provider_sensor_id"],
        "parameter": sensor["parameter"],
        "observed_from_utc": start,
        "observed_to_utc": end,
        "observed_from_local": (period.get("datetimeFrom") or {}).get("local"),
        "value": value,
        "unit": parameter.get("units") or sensor["unit"],
        "latitude": latitude if latitude is not None else sensor.get("latitude"),
        "longitude": longitude if longitude is not None else sensor.get("longitude"),
        "retrieved_at_utc": retrieved_at_utc,
        "source_url": f"https://explore.openaq.org/locations/{sensor['provider_location_id']}",
    }


def latest_record(result, sensor, retrieved_at_utc):
    observed_at = _utc_datetime(result.get("datetime"))
    if not observed_at or result.get("value") is None:
        return None
    try:
        value = float(result["value"])
    except (TypeError, ValueError):
        raise ProviderAPIError("OpenAQ returned a non-numeric latest value") from None
    if not math.isfinite(value):
        raise ProviderAPIError("OpenAQ returned a non-finite latest value")
    latitude, longitude = _coordinates(result)
    return {
        "provider_measurement_id": result.get("id"),
        "provider_location_id": sensor["provider_location_id"],
        "provider_sensor_id": sensor["provider_sensor_id"],
        "parameter": sensor["parameter"],
        "observed_from_utc": observed_at,
        "observed_to_utc": observed_at,
        "observed_from_local": (result.get("datetime") or {}).get("local"),
        "value": value,
        "unit": sensor["unit"],
        "latitude": latitude if latitude is not None else sensor.get("latitude"),
        "longitude": longitude if longitude is not None else sensor.get("longitude"),
        "retrieved_at_utc": retrieved_at_utc,
        "source_url": f"https://explore.openaq.org/locations/{sensor['provider_location_id']}",
    }
