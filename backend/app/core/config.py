from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Runtime configuration. All values can be overridden with DT_* env vars."""

    model_config = SettingsConfigDict(
        env_prefix="DT_",
        env_file=(PROJECT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "myCobot 280 Pi Digital Twin"
    api_prefix: str = "/api"
    database_url: str = "sqlite:///./data/digital_twin.db"
    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:8080,http://127.0.0.1:8080"
    )

    telemetry_provider: Literal["mock", "external"] = "mock"
    external_telemetry_url: str | None = None
    external_api_key: str | None = None
    external_field_map_json: str | None = None
    external_default_timezone: str = "UTC"
    ingest_token: str | None = None
    external_assessment_interval_seconds: float = 30.0

    sim_enabled: bool = True
    sim_interval_seconds: float = 5.0
    sim_assessment_interval_seconds: float = 30.0
    sim_history_days: float = 7.0
    sim_history_interval_seconds: int = 300
    sim_recent_hours: float = 24.0
    sim_recent_interval_seconds: int = 60
    sim_dense_minutes: float = 15.0
    sim_dense_interval_seconds: int = 5
    sim_assessment_history_hours: float = 24.0
    sim_assessment_history_interval_seconds: int = 3600
    demo_seed: int = 7
    model_seed: int = 42

    assessment_window_minutes: float = 10.0
    anomaly_threshold: float = 62.0
    risk_medium_threshold: float = 30.0
    risk_high_threshold: float = 60.0
    alert_cooldown_minutes: int = 60
    exposure_keep_days: int = 14

    log_level: str = "INFO"

    @field_validator(
        "sim_interval_seconds",
        "sim_assessment_interval_seconds",
        "external_assessment_interval_seconds",
    )
    @classmethod
    def positive_interval(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("intervals must be positive")
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


def ensure_sqlite_directory(database_url: str) -> None:
    if not database_url.startswith("sqlite:///") or ":memory:" in database_url:
        return
    path_part = database_url.replace("sqlite:///", "", 1)
    path = Path(path_part)
    if not path.is_absolute():
        path = (BACKEND_DIR / path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
