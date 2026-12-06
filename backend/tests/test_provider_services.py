import json
import sqlite3
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import HTTPException

from backend import database
from backend.config import DATABASE_URL, ENV_FILE, PROJECT_ROOT, load_settings
from backend import main
from backend.services import openaq_service
from backend.services.openaq_service import (
    OpenAQClient,
    _as_utc,
    latest_record,
    measurement_record,
)
from backend.services.provider_http import ProviderAPIError, get_json
from backend.services.provider_storage import (
    insert_openaq_observation,
    store_discovery,
)


class FakeResponse:
    def __init__(self, value):
        self.payload = json.dumps(value).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.payload


def test_configuration_paths_resolve_from_project_root():
    assert ENV_FILE == PROJECT_ROOT / ".env"
    assert Path(DATABASE_URL[len("sqlite:///"):]) == database.DB_PATH
    assert database.DB_PATH.is_absolute()




def test_provider_http_retries_rate_limits_and_does_not_expose_url():
    calls = []
    delays = []

    def opener(request, timeout):
        calls.append((request, timeout))
        if len(calls) == 1:
            raise HTTPError(request.full_url, 429, "limited", {"Retry-After": "0"}, None)
        return FakeResponse({"ok": True})

    assert get_json(
        "https://provider.test/data?key=private-value",
        {},
        "Test provider",
        opener=opener,
        sleep=delays.append,
    ) == {"ok": True}
    assert len(calls) == 2
    assert delays == [0]


def test_provider_http_authentication_error_redacts_query_credentials():
    def opener(request, timeout):
        raise HTTPError(request.full_url, 401, "unauthorized", {}, None)

    with pytest.raises(ProviderAPIError) as error:
        get_json(
            "https://provider.test/data?key=private-value",
            {},
            "Test provider",
            opener=opener,
            sleep=lambda _delay: None,
        )

    assert "401" in str(error.value)
    assert "private-value" not in str(error.value)


def test_openaq_paginates_and_uses_api_page_limit(monkeypatch):
    monkeypatch.setattr(openaq_service, "PAGE_LIMIT", 2)
    requests = []

    def opener(request, timeout):
        requests.append(request)
        page = int(parse_qs(urlparse(request.full_url).query)["page"][0])
        values = {1: [{"id": 1}, {"id": 2}], 2: [{"id": 3}]}[page]
        return FakeResponse({"meta": {"found": 3}, "results": values})

    client = OpenAQClient("test-key", opener=opener, sleep=lambda _delay: None)
    assert client._get_all("/locations") == [{"id": 1}, {"id": 2}, {"id": 3}]
    assert [parse_qs(urlparse(request.full_url).query)["page"][0] for request in requests] == ["1", "2"]
    assert all(request.get_header("X-api-key") == "test-key" for request in requests)


def test_openaq_measurements_keep_provider_times_and_omit_missing_values():
    sensor = {
        "provider_location_id": 10,
        "provider_sensor_id": 20,
        "parameter": "pm25",
        "unit": "µg/m³",
        "latitude": 12.9,
        "longitude": 77.5,
    }
    result = {
        "value": 21.5,
        "period": {
            "datetimeFrom": {"utc": "2024-01-01T00:00:00Z", "local": "2024-01-01T05:30:00+05:30"},
            "datetimeTo": {"utc": "2024-01-01T01:00:00Z", "local": "2024-01-01T06:30:00+05:30"},
        },
        "parameter": {"units": "µg/m³"},
    }
    record = measurement_record(result, sensor, "2024-01-01T02:00:00Z")
    assert record["observed_from_utc"] == "2024-01-01T00:00:00Z"
    assert record["observed_from_local"] == "2024-01-01T05:30:00+05:30"
    assert record["retrieved_at_utc"] != record["observed_from_utc"]
    assert measurement_record({"value": None}, sensor, "2024-01-01T02:00:00Z") is None

    latest = latest_record(
        {
            "value": 25,
            "datetime": {"utc": "2024-01-01T01:00:00Z", "local": "2024-01-01T06:30:00+05:30"},
        },
        sensor,
        "2024-01-01T02:00:00Z",
    )
    assert latest["observed_from_utc"] == "2024-01-01T01:00:00Z"


def test_openaq_date_filters_use_indian_local_calendar_boundaries():
    assert _as_utc("2024-01-01") == "2023-12-31T18:30:00Z"
    assert _as_utc("2024-01-01", end_of_day=True) == "2024-01-01T18:29:59Z"


































def test_openaq_observation_storage_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "provider-test.db")
    database.initialize_database()
    conn = database.get_connection()
    try:
        store_discovery(conn, [{
            "location_id": 101,
            "name": "Bengaluru test station",
            "provider_name": "Test provider",
            "latitude": 12.9,
            "longitude": 77.5,
            "source_url": "https://explore.openaq.org/locations/101",
            "sensors": [{
                "sensor_id": 202,
                "parameter": "pm25",
                "parameter_name": "pm25",
                "unit": "µg/m³",
                "first_available_utc": "2024-01-01T00:00:00Z",
                "last_available_utc": "2024-01-02T00:00:00Z",
            }],
        }])
        record = {
            "provider_location_id": 101,
            "provider_sensor_id": 202,
            "parameter": "pm25",
            "observed_from_utc": "2024-01-01T00:00:00Z",
            "observed_to_utc": "2024-01-01T01:00:00Z",
            "value": 21.5,
            "unit": "µg/m³",
            "retrieved_at_utc": "2024-01-01T02:00:00Z",
            "source_url": "https://explore.openaq.org/locations/101",
        }
        assert insert_openaq_observation(conn, record, "hourly") == 1
        assert insert_openaq_observation(conn, record, "hourly") == 0
        assert conn.execute("SELECT COUNT(*) AS n FROM openaq_observations").fetchone()["n"] == 1
    finally:
        conn.close()










