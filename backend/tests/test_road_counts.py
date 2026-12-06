from datetime import date

import pytest

from backend.main import road_survey
from backend.services import weather
from backend.services.provider_http import ProviderAPIError


def test_totals_match_published_vehicle_column():
    assert [r["total"] for r in road_survey()["rows"]] == [
        288243, 222323, 139793, 246077, 203804, 180589, 65075, 108421, 232494,
    ]
    hebbal = road_survey("Hebbal", "2024-08-01", "2024-08-31T23:59:59")
    assert hebbal["mean"] == 214018
    assert [r["id"] for r in hebbal["rows"]] == [1, 3]
    assert road_survey("Whitefield")["mean"] is None


@pytest.mark.parametrize("start,end", [
    ("2023-10-25", "2023-12-25"), ("2024-08-02", None), (None, "2024-08-30"),
])
def test_no_counts_assigned_to_unknown_dates(start, end):
    response = road_survey("Hebbal", start, end)
    assert response["rows"] == [] and response["mean"] is None
    assert response["route_count"] == 2


def test_missing_weather_is_not_dry(monkeypatch):
    payload = dict(latitude=13, longitude=77.5,
                   daily_units=dict(rain_sum="mm", wind_speed_10m_mean="km/h"),
                   daily=dict(time=["2023-10-25", "2023-10-26"], rain_sum=[None, 0],
                              wind_speed_10m_mean=[12, -1]))
    monkeypatch.setattr(weather, "get_json", lambda *args: payload)
    def get():
        return weather.daily_weather.__wrapped__(13, 77.5, date(2023, 10, 25), date(2023, 10, 26), None)
    rows = get()["days"]
    assert rows["2023-10-25"]["rain_mm"] is None
    assert rows["2023-10-26"] == dict(rain_mm=0, wind_kmh=None)
    payload["daily_units"]["rain_sum"] = "inch"
    with pytest.raises(ProviderAPIError):
        get()
