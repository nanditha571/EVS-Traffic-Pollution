"""Daily regional weather context for station readings, using ERA5 via Open-Meteo."""
from functools import lru_cache
from math import isfinite
from urllib.parse import urlencode

from .provider_http import ProviderAPIError, get_json


@lru_cache(maxsize=64)
def daily_weather(latitude, longitude, start, end, cache_day):
    query = urlencode(dict(latitude=latitude, longitude=longitude, start_date=start,
                           end_date=end, daily="rain_sum,wind_speed_10m_mean",
                           models="era5", timezone="Asia/Kolkata"))
    result = get_json("https://archive-api.open-meteo.com/v1/archive?" + query,
                      {"Accept": "application/json"}, "Open-Meteo")
    def valid(value):
        return value if isinstance(value, (int, float)) and isfinite(value) and value >= 0 else None
    try:
        daily, units = result["daily"], result["daily_units"]
        if units["rain_sum"] != "mm" or units["wind_speed_10m_mean"] != "km/h":
            raise ValueError
        rows = {day: dict(rain_mm=valid(rain), wind_kmh=valid(wind))
                for day, rain, wind in zip(daily["time"], daily["rain_sum"],
                                           daily["wind_speed_10m_mean"], strict=True)
                if str(start) <= day <= str(end)}
        return dict(days=rows, latitude=result["latitude"], longitude=result["longitude"])
    except (KeyError, TypeError, ValueError):
        raise ProviderAPIError("Open-Meteo returned invalid weather data") from None
