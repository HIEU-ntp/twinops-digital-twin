from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.pose_stream import LivePose, PoseHub


def _pose(robot_id: str, timestamp: datetime, j1: float) -> LivePose:
    return LivePose(
        robot_id=robot_id,
        timestamp=timestamp,
        joints=(j1, 0.0, 0.0, 0.0, 0.0, 0.0),
        connection_ok=True,
        mode="AUTO",
        task="pick_and_place",
        data_source="external",
    )


def test_pose_hub_keeps_newest_pose() -> None:
    hub = PoseHub()
    now = datetime.now(timezone.utc)
    assert hub.update(_pose("Robot-01", now, 10.0)) is True
    assert hub.update(_pose("Robot-01", now - timedelta(seconds=1), 5.0)) is False
    assert hub.get("Robot-01").joints[0] == 10.0
    assert hub.update(_pose("Robot-01", now + timedelta(seconds=1), 20.0)) is True
    assert hub.get("Robot-01").joints[0] == 20.0


def test_pose_ingest_updates_hub_without_full_telemetry(tmp_path) -> None:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path}/pose.db",
        telemetry_provider="external",
        sim_enabled=False,
        ingest_token="test-secret",
    )
    now = datetime.now(timezone.utc).replace(microsecond=0)
    payload = {
        "records": [
            {
                "robot_id": "Robot-01",
                "timestamp": now.isoformat(),
                "joints": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
                "mode": "AUTO",
                "task": "pick_and_place",
                "connection_ok": True,
            }
        ]
    }

    with TestClient(create_app(settings)) as client:
        denied = client.post("/api/integration/telemetry/pose", json=payload)
        assert denied.status_code == 401

        response = client.post(
            "/api/integration/telemetry/pose",
            json=payload,
            headers={"X-Ingest-Token": "test-secret"},
        )
        assert response.status_code == 200
        assert response.json()["accepted"] == 1
        assert response.json()["robots_updated"] == ["Robot-01"]

        hub = client.app.state.runtime.pose_hub
        assert hub.get("Robot-01") is not None
        assert hub.get("Robot-01").joints == (1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
