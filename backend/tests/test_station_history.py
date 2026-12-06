from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend import main
from backend.services import station_history as h
from backend.services.provider_http import ProviderAPIError

DAY = date(2023, 10, 25)
END = date(2023, 10, 26)
POINT = dict(latitude=13.029152, longitude=77.585901)
SENSOR = dict(provider_sensor_id=1, parameter="pm25", first_available_utc=None, last_available_utc=None)
STATION = dict(name="Hebbal", provider_name="CPCB", sensors=[SENSOR], discovered_at_utc=None, **POINT)
ARCHIVE = dict(station_name="Hebbal", station_id="site1", first_seen="2020-01-01",
               last_seen="2024-01-01", **POINT)
SETTINGS = SimpleNamespace(openaq_api_key="test", xkdr_api_key="test", provider_api_requests_enabled=True)


def archive(key, resource, start, end, epoch):
    if resource == "stations":
        return [ARCHIVE]
    return [dict(station_id="site1", parameter_name=p, period_start=str(day), mean=v,
                 min=0, n=n, unit="µg/m³")
            for day, p, v, n in [(DAY, "PM2.5", 99, 24), (END, "PM2.5", 9, 17),
                                 (END, "PM10", 60, 18)]]


def test_provider_priority_ist_and_gaps(monkeypatch):
    monkeypatch.setattr(h, "archive", archive)
    row = dict(parameter=dict(name="pm25", units="µg/m³"), coverage=dict(observedCount=24),
               period=dict(datetimeFrom=dict(utc="2023-10-24T18:30:00Z",
                                             local="2023-10-25T00:00:00+05:30")), value=0)
    monkeypatch.setattr(h, "openaq_days", lambda *args: [row, row])
    result = h.history(SETTINGS, [STATION], POINT, DAY, END, [])
    assert len(result["stations"]) == 1
    assert result["pollution"]["mean_pm25"] == 0
    assert result["pollution"]["pm25_observations"] == 1
    assert result["daily"][0]["pm25_source"] == "OpenAQ"
    assert result["daily"][1]["pm25"] is None
    assert result["daily"][1]["pm10_source"] == "XKDR"


def test_provider_failure_preserves_archive_and_warning(monkeypatch):
    monkeypatch.setattr(h, "archive", archive)
    def unavailable(*args):
        raise ProviderAPIError("OpenAQ unavailable")
    monkeypatch.setattr(h, "openaq_days", unavailable)
    result = h.history(SETTINGS, [STATION], POINT, DAY, END, [])
    assert result["warnings"] == ["OpenAQ unavailable"]
    assert result["pollution"]["mean_pm25"] == 99


def test_distance_limit_and_no_false_station_merge(monkeypatch):
    monkeypatch.setattr(h, "archive", archive)
    far = {**POINT, "latitude": 14}
    assert len(h.catalog([STATION], [{**ARCHIVE, **far}], DAY, END)) == 2
    assert not h.history(SETTINGS, [STATION], far, DAY, END, [])["stations"]


@pytest.mark.parametrize("value,hours,unit", [
    (None, 24, "µg/m³"), (-1, 24, "µg/m³"), (float("nan"), 24, "µg/m³"),
    (10, 24, "ppm"), (1, 17, "µg/m³"),
])
def test_invalid_measurements_remain_missing(value, hours, unit):
    site = {"readings": {}}
    h.accept(site, {str(DAY)}, str(DAY), "pm25", value, hours, unit, "OpenAQ")
    assert not site["readings"]


def test_invalid_range_rejected_before_fetch(monkeypatch):
    monkeypatch.setattr(main, "settings", SETTINGS)
    request = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"))
    with pytest.raises(HTTPException) as exc:
        main.station_history(main.StationHistoryRequest(start=END, end=DAY), request)
    assert exc.value.status_code == 400


def compare(values):
    sites = [dict(readings={(str(d), "pm25"): (v, "OpenAQ")
                            for d, v in enumerate(row) if v is not None}) for row in values]
    summaries = [dict(pm25_days=len(site["readings"])) for site in sites]
    days = set(map(str, range(len(values[0]))))
    return h.compare_pm25(sites, days, summaries), summaries


def test_shared_dates_exclude_unmatched_spikes_and_sparse_stations():
    result, rows = compare([[1, 1, 1, 900], [2, 2, 2, None], [3]*4, [4]*4,
                            [999, None, None, None]])
    assert result["dates"] == ["0", "1", "2"]
    assert result["threshold"] == 3.25
    assert rows[0]["comparison_mean"] == 1
    assert rows[3]["pm25_hotspot"] and rows[3]["comparison_source"] == "OpenAQ"
    assert "pm25_hotspot" not in rows[4]


def test_ties_and_insufficient_comparisons():
    _, rows = compare([[1], [1], [1], [1]])
    assert not any(row["pm25_hotspot"] for row in rows)
    assert compare([[1], [2], [3]])[0]["threshold"] is None
    assert compare([[None if d == i else 2 for d in range(4)]
                    for i in range(4)])[0]["threshold"] is None


def test_latest_catalog_day_uses_ist_and_pm_only():
    assert h.latest_catalog_date([]) is None
    station = dict(STATION, sensors=[
        dict(parameter="pm25", last_available_utc="2023-10-25T19:00:00Z"),
        dict(parameter="no2", last_available_utc="2025-10-25T19:00:00Z")])
    assert h.latest_catalog_date([station]) == END
