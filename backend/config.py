import os
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import dotenv_values


PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_ROOT / ".env"
_FILE_SETTINGS = dotenv_values(ENV_FILE)


def _setting(name, default=""):
    value = os.environ.get(name)
    if value is not None:
        return value
    value = _FILE_SETTINGS.get(name)
    return value if value is not None else default


def _as_bool(value):
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _resolve_database_url(value):
    prefix = "sqlite:///"
    if not value.startswith(prefix):
        return value
    configured_path = value[len(prefix):]
    if configured_path == ":memory:":
        return value
    path = Path(configured_path)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return f"{prefix}{path.resolve().as_posix()}"


DATABASE_URL = _resolve_database_url(_setting("DATABASE_URL", "sqlite:///./evs.db"))
CORS_ORIGINS = [
    value.strip()
    for value in _setting(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if value.strip()
]


@dataclass(frozen=True)
class Settings:
    openaq_api_key: str = field(repr=False)
    provider_api_requests_enabled: bool
    data_collection_interval_minutes: int
    auto_collection_enabled: bool
    app_timezone: str
    xkdr_api_key: str = field(default="", repr=False)


def load_settings():
    try:
        interval = int(_setting("DATA_COLLECTION_INTERVAL_MINUTES", "60"))
    except ValueError as error:
        raise ValueError("DATA_COLLECTION_INTERVAL_MINUTES must be an integer") from error
    if interval < 1:
        raise ValueError("DATA_COLLECTION_INTERVAL_MINUTES must be at least 1")
    app_timezone = _setting("APP_TIMEZONE", "Asia/Kolkata").strip()
    try:
        ZoneInfo(app_timezone)
    except ZoneInfoNotFoundError as error:
        raise ValueError(f"Unknown APP_TIMEZONE: {app_timezone}") from error
    return Settings(
        openaq_api_key=_setting("OPENAQ_API_KEY").strip(),
        xkdr_api_key=_setting("XKDR_API_KEY").strip(),
        provider_api_requests_enabled=_as_bool(
            _setting("PROVIDER_API_REQUESTS_ENABLED", "false")
        ),
        data_collection_interval_minutes=interval,
        auto_collection_enabled=_as_bool(_setting("AUTO_COLLECTION_ENABLED", "false")),
        app_timezone=app_timezone,
    )


settings = load_settings()
