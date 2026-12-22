from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path}/test.db",
        sim_enabled=False,
        sim_history_days=1,
        sim_recent_hours=2,
        sim_dense_minutes=15,
        sim_recent_interval_seconds=60,
        sim_assessment_history_hours=2,
        sim_assessment_history_interval_seconds=1800,
        demo_seed=7,
    )


@pytest.fixture
def client(test_settings: Settings):
    with TestClient(create_app(test_settings)) as test_client:
        yield test_client
