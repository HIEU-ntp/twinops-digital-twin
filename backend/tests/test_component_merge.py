from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.db.database import init_database
from app.db.models import Base, Robot, TelemetryRecord
from app.main import create_app
from app.services.telemetry import latest_telemetry


def _make_db(tmp_path: Path):
    engine = create_engine(
        f"sqlite:///{tmp_path}/merge.db", connect_args={"check_same_thread": False}
    )
    init_database(engine)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return engine, Session


def _seed_robot(db) -> None:
    db.add(
        Robot(
            id="Robot-03",
            name="Mobile Cell",
            model="myCobot 280 Pi + myAGV 2023",
            dof=6,
            profile="Mobile manipulation cell",
            scenario_key="healthy",
            scenario_description="composite",
            joint_limits_note="",
            created_at=datetime.now(timezone.utc),
        )
    )
    db.commit()


def test_latest_telemetry_merges_arm_and_agv(tmp_path: Path) -> None:
    engine, Session = _make_db(tmp_path)
    db = Session()
    _seed_robot(db)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    arm_ts = now - timedelta(seconds=2)
    agv_ts = now
    db.execute(
        insert(TelemetryRecord),
        [
            {
                "robot_id": "Robot-03",
                "timestamp": arm_ts,
                "j1": 1.0,
                "j2": 2.0,
                "j3": 3.0,
                "j4": 4.0,
                "j5": 5.0,
                "j6": 6.0,
                "connection_ok": True,
                "mode": "AUTO",
                "task": "transport",
                "data_source": "external",
                "data_quality": "ok",
                "component": "arm",
                "temperature_c": 47.5,
            },
            {
                "robot_id": "Robot-03",
                "timestamp": agv_ts,
                "j1": 0.0,
                "j2": 0.0,
                "j3": 0.0,
                "j4": 0.0,
                "j5": 0.0,
                "j6": 0.0,
                "connection_ok": True,
                "mode": "AUTO",
                "task": "transport",
                "data_source": "external",
                "data_quality": "ok",
                "component": "agv",
                "pose_x_m": 1.5,
                "pose_y_m": -0.25,
                "pose_yaw_rad": 0.5,
                "battery_pct": 81.0,
                "nav_state": "navigating",
            },
        ],
    )
    db.commit()

    merged = latest_telemetry(db, "Robot-03")
    assert merged is not None
    assert merged.j1 == 1.0
    assert merged.temperature_c == 47.5
    assert merged.pose_x_m == 1.5
    assert merged.battery_pct == 81.0
    assert merged.nav_state == "navigating"
    assert merged.timestamp == agv_ts
    assert merged.component == "both"
    db.close()


def test_ingest_arm_and_agv_then_detail_merges(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path}/ext.db",
        telemetry_provider="external",
        sim_enabled=False,
        ingest_token="test-secret",
        demo_seed=7,
    )
    now = datetime.now(timezone.utc).replace(microsecond=0)
    records = [
        {
            "robot_id": "Robot-03",
            "timestamp": (now - timedelta(seconds=1)).isoformat(),
            "joints": [10, -20, -80, 5, -10, 0],
            "component": "arm",
            "temperature_c": 52.0,
            "connection_ok": True,
            "mode": "AUTO",
            "task": "transport",
        },
        {
            "robot_id": "Robot-03",
            "timestamp": now.isoformat(),
            "component": "agv",
            "pose_x_m": 0.42,
            "pose_y_m": 0.1,
            "pose_yaw_rad": -0.2,
            "battery_pct": 76.5,
            "nav_state": "idle",
            "connection_ok": True,
            "mode": "AUTO",
            "task": "transport",
        },
    ]
    with TestClient(create_app(settings)) as client:
        # Need robot row — external mode may seed robots
        resp = client.post(
            "/api/integration/telemetry/ingest",
            json={"records": records},
            headers={"X-Ingest-Token": "test-secret"},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["accepted"] == 2

        detail = client.get("/api/robots/Robot-03").json()
        latest = detail["latest_telemetry"]
        assert latest is not None
        assert latest["j1"] == 10
        assert latest["temperature_c"] == 52.0
        assert latest["pose_x_m"] == 0.42
        assert latest["battery_pct"] == 76.5
        assert latest["component"] == "both"


def test_agv_samples_do_not_overwrite_live_pose(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path}/pose.db",
        telemetry_provider="external",
        sim_enabled=False,
        ingest_token="test-secret",
        demo_seed=7,
    )
    now = datetime.now(timezone.utc).replace(microsecond=0)
    arm = {
        "robot_id": "Robot-03",
        "timestamp": (now - timedelta(seconds=4)).isoformat(),
        "joints": [10, -20, -80, 5, -10, 0],
        "component": "arm",
        "connection_ok": True,
        "mode": "AUTO",
        "task": "transport",
    }
    agv = {
        "robot_id": "Robot-03",
        "timestamp": now.isoformat(),
        "component": "agv",
        "pose_x_m": 0.42,
        "pose_y_m": 0.1,
        "pose_yaw_rad": -0.2,
        "nav_state": "idle",
        "connection_ok": True,
        "mode": "AUTO",
        "task": "transport",
    }
    app = create_app(settings)
    headers = {"X-Ingest-Token": "test-secret"}
    with TestClient(app) as client:
        resp = client.post(
            "/api/integration/telemetry/ingest",
            json={"records": [arm]},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        hub = app.state.runtime.pose_hub
        pose = hub.get("Robot-03")
        assert pose is not None
        assert pose.joints == (10.0, -20.0, -80.0, 5.0, -10.0, 0.0)

        # Newer AGV-only ingest must leave the arm pose untouched.
        resp = client.post(
            "/api/integration/telemetry/ingest",
            json={"records": [agv]},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        pose = hub.get("Robot-03")
        assert pose is not None
        assert pose.joints == (10.0, -20.0, -80.0, 5.0, -10.0, 0.0)

        # Same for the high-rate pose endpoint.
        later = dict(agv, timestamp=(now + timedelta(seconds=2)).isoformat())
        resp = client.post(
            "/api/integration/telemetry/pose",
            json={"records": [later]},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        pose = hub.get("Robot-03")
        assert pose is not None
        assert pose.joints == (10.0, -20.0, -80.0, 5.0, -10.0, 0.0)
