from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

ROBOT_IDS = [f"Robot-{index:02d}" for index in range(1, 4)]


def test_health_and_three_robot_dashboard(client) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["robots"] == 3
    assert body["telemetry_rows"] > 0
    assert body["telemetry_provider"]["provider"] == "mock"

    response = client.get("/api/robots")
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 3
    ids = [robot["robot_id"] for robot in payload["items"]]
    assert ids == ROBOT_IDS
    for robot in payload["items"]:
        assert robot["health_score"] is not None
        assert robot["anomaly_score"] is not None
        assert robot["maintenance_risk_score"] is not None
        assert robot["risk_category"] in {"Low", "Medium", "High", "Unknown"}
        assert robot["last_telemetry_at"]
        assert robot["active_alerts"] >= 0
        assert robot["status"] in {"Online", "Degraded", "Offline"}

    robot = client.get("/api/robots/Robot-02")
    assert robot.status_code == 200
    detail = robot.json()
    assert detail["robot_id"] == "Robot-02"
    assert detail["latest_telemetry"] is not None
    assert len(detail["joint_limits"]) == 6
    assert detail["baseline"]["temperature_mean_c"] > 0


def test_robot_not_found_uses_consistent_error_shape(client) -> None:
    response = client.get("/api/robots/Robot-99/health")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert "Robot-99" in error["message"]


def test_telemetry_ranges_and_validation(client) -> None:
    for range_label in ("15m", "1h", "24h", "7d"):
        response = client.get(
            f"/api/robots/Robot-01/telemetry?range={range_label}"
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["robot_id"] == "Robot-01"
        assert payload["range_label"]
        assert payload["source"] == "simulated"
        assert payload["simulated"] is True
        assert payload["sample_count"] > 0
        assert payload["points"]
        timestamps = [point["timestamp"] for point in payload["points"]]
        assert timestamps == sorted(timestamps)

    response = client.get("/api/robots/Robot-01/telemetry?signals=j1,j2")
    assert response.status_code == 200
    keys = [signal["key"] for signal in response.json()["signals"]]
    assert keys == ["j1", "j2"]

    bad = client.get("/api/robots/Robot-01/telemetry?signals=nope")
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_error"

    missing = client.get("/api/robots/Robot-99/telemetry")
    assert missing.status_code == 404


def test_health_and_explanation_are_feature_grounded(client) -> None:
    response = client.get("/api/robots/Robot-02/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["current"]["robot_id"] == "Robot-02"
    assert payload["trend"]
    current = payload["current"]
    assert 0 <= current["anomaly_score"] <= 100
    assert 0 <= current["maintenance_risk_score"] <= 100
    assert current["risk_category"] in {"Low", "Medium", "High"}
    # Arm-only robot: AGV feature slots are hidden when no mobile-base signals exist.
    assert len(current["top_features"]) == 7
    assert not any(
        str(item.get("key", "")).startswith("agv_") for item in current["top_features"]
    )
    assert current["anomaly_contributions"]
    assert current["risk_components"]
    # Arm-only robot must not gain AGV risk components.
    risk_keys = {item["key"] for item in current["risk_components"]}
    assert "agv_battery" not in risk_keys
    assert "agv_nav" not in risk_keys
    assert current["recommended_inspection"]
    assert any("simulated" in warning.lower() for warning in current["data_warnings"])
    assert "failure probability" in current["narrative"].lower() or current["model_notes"]
    temperature = next(
        item for item in current["top_features"]
        if item["key"] == "temperature_deviation_c"
    )
    assert temperature["observed"] is not None
    assert temperature["reference"] is not None
    assert temperature["observed"] > temperature["reference"]
    assert "temperature" in current["narrative"].lower()

    explanations = client.get("/api/robots/Robot-02/explanations?limit=5").json()
    assert explanations["total"] > 0
    assert explanations["items"][0]["robot_id"] == "Robot-02"
    assert explanations["items"][0]["id"] is not None


def test_alert_acknowledge_and_resolve_persist(client) -> None:
    listing = client.get("/api/alerts?status=open&limit=50").json()
    assert listing["total"] > 0
    alert_id = listing["items"][0]["id"]

    acknowledged = client.post(
        f"/api/alerts/{alert_id}/acknowledge", json={"note": "Operator reviewing"}
    )
    assert acknowledged.status_code == 200
    body = acknowledged.json()
    assert body["status"] == "acknowledged"
    assert body["acknowledged_at"]
    assert body["note"] == "Operator reviewing"

    active = client.get("/api/alerts?status=active&limit=200").json()
    assert alert_id in {item["id"] for item in active["items"]}

    resolved = client.post(f"/api/alerts/{alert_id}/resolve", json={"note": "Closed"})
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["resolved_at"]

    open_again = client.get("/api/alerts?status=open&limit=200").json()
    assert alert_id not in {item["id"] for item in open_again["items"]}
    persisted = client.get("/api/alerts?status=resolved&limit=200").json()
    assert alert_id in {item["id"] for item in persisted["items"]}

    conflict = client.post(f"/api/alerts/{alert_id}/acknowledge")
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "conflict"

    missing = client.post("/api/alerts/999999/resolve")
    assert missing.status_code == 404


def test_alert_filters(client) -> None:
    by_robot = client.get("/api/alerts?robot_id=Robot-02&limit=100").json()
    assert all(item["robot_id"] == "Robot-02" for item in by_robot["items"])
    by_severity = client.get("/api/alerts?severity=warning&limit=100").json()
    assert all(item["severity"] == "warning" for item in by_severity["items"])


def test_maintenance_creation_and_history(client) -> None:
    listing = client.get("/api/maintenance").json()
    assert listing["total"] >= 3
    performed_at = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    response = client.post(
        "/api/maintenance",
        json={
            "robot_id": "Robot-03",
            "event_type": "inspection",
            "title": "Thermal inspection",
            "technician": "Test operator",
            "notes": "Checked sensor mounting and ambient temperature.",
            "performed_at": performed_at,
        },
    )
    assert response.status_code == 201
    created = response.json()
    assert created["robot_id"] == "Robot-03"
    assert created["event_type"] == "inspection"

    after = client.get("/api/maintenance?robot_id=Robot-03").json()
    assert created["id"] in {item["id"] for item in after["items"]}

    missing = client.post(
        "/api/maintenance",
        json={
            "robot_id": "Robot-99",
            "event_type": "inspection",
            "title": "Invalid",
            "notes": "",
            "performed_at": performed_at,
        },
    )
    assert missing.status_code == 404


def test_simulation_controls(client) -> None:
    status = client.get("/api/simulation/status").json()
    assert status["available"] is True
    assert status["provider_kind"] == "mock"
    assert len(status["scenarios"]) == 6

    paused = client.post("/api/simulation/pause").json()["status"]
    assert paused["paused"] is True
    assert client.get("/api/simulation/status").json()["paused"] is True

    started = client.post("/api/simulation/start").json()["status"]
    assert started["paused"] is False
    assert started["running"] is True

    triggered = client.post(
        "/api/simulation/trigger-anomaly",
        json={
            "robot_id": "Robot-01",
            "scenario": "vibration",
            "duration_seconds": 60,
            "magnitude": 1.5,
        },
    )
    assert triggered.status_code == 200
    manual_events = triggered.json()["status"]["manual_events"]
    assert any(
        event["robot_id"] == "Robot-01" and event["scenario"] == "vibration" and event["active"]
        for event in manual_events
    )

    reset = client.post("/api/simulation/reset")
    assert reset.status_code == 200
    reset_status = reset.json()["status"]
    assert reset_status["manual_events"] == []
    assert reset_status["telemetry_rows"] > 0
    robots = client.get("/api/robots").json()["items"]
    assert all(robot["last_telemetry_at"] for robot in robots)

    bad = client.post(
        "/api/simulation/trigger-anomaly",
        json={"robot_id": "Robot-99", "scenario": "temperature"},
    )
    assert bad.status_code == 404


def test_external_ingest_auth_mapping_and_disabled_simulation(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path}/external.db",
        telemetry_provider="external",
        sim_enabled=False,
        ingest_token="test-secret",
        demo_seed=7,
    )
    now = datetime.now(timezone.utc).replace(microsecond=0)
    records = [
        {
            "robot_id": "Robot-01",
            "timestamp": (now - timedelta(seconds=20 - index * 5)).isoformat(),
            "joints": [1.0 + index, -10.0, -100.0, 4.0, -8.0, 0.0],
            "velocities": [0.1, 0.2, -0.1, 0.0, 0.0, 0.0],
            "tracking_error_deg": 0.55,
            "current_a": 1.1,
            "temperature_c": 46.0,
            "vibration_mm_s": 0.7,
            "latency_ms": 25.0,
            "connection_ok": True,
            "mode": "AUTO",
            "task": "pick_and_place",
        }
        for index in range(3)
    ]

    with TestClient(create_app(settings)) as client:
        health = client.get("/api/health").json()
        assert health["telemetry_provider"]["provider"] == "external"
        assert health["robots"] == 3

        denied = client.post("/api/integration/telemetry/ingest", json={"records": records})
        assert denied.status_code == 401

        accepted = client.post(
            "/api/integration/telemetry/ingest",
            json={"records": records},
            headers={"X-Ingest-Token": "test-secret"},
        )
        assert accepted.status_code == 200
        body = accepted.json()
        assert body["accepted"] == 3
        assert body["skipped_duplicates"] == 0
        assert body["rejected"] == []
        assert body["robots_updated"] == ["Robot-01"]

        duplicate = client.post(
            "/api/integration/telemetry/ingest",
            json={"records": records},
            headers={"X-Ingest-Token": "test-secret"},
        )
        assert duplicate.status_code == 200
        assert duplicate.json()["accepted"] == 0
        assert duplicate.json()["skipped_duplicates"] == 3

        detail = client.get("/api/robots/Robot-01").json()
        assert detail["latest_telemetry"]["data_source"] == "external"
        assert detail["anomaly_score"] is not None

        telemetry = client.get("/api/robots/Robot-01/telemetry?range=1h").json()
        assert telemetry["sample_count"] == 3

        simulation = client.get("/api/simulation/status").json()
        assert simulation["available"] is False
        blocked = client.post("/api/simulation/pause")
        assert blocked.status_code == 409
