from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

from app.analytics.baselines import build_baselines
from app.analytics.features import (
    AGV_FEATURE_KEYS,
    extract_window_features,
)
from app.analytics.risk import compute_risk
from app.analytics.xai import build_explanation
from app.core.time import utcnow


def _rows(
    *,
    count: int = 40,
    battery: float | None = None,
    charging: bool | None = None,
    lidar_ok: bool | None = None,
    nav_state: str | None = None,
    classification_label: str | None = None,
    classification_confidence: float | None = None,
) -> list[SimpleNamespace]:
    baseline = build_baselines(7)["Robot-03"]
    start = utcnow() - timedelta(seconds=5 * count)
    rows: list[SimpleNamespace] = []
    for index in range(count):
        rows.append(
            SimpleNamespace(
                robot_id="Robot-03",
                timestamp=start + timedelta(seconds=5 * index),
                j1=0.0,
                j2=0.0,
                j3=0.0,
                j4=0.0,
                j5=0.0,
                j6=0.0,
                v1=0.0,
                v2=0.0,
                v3=0.0,
                v4=0.0,
                v5=0.0,
                v6=0.0,
                tracking_error_deg=baseline.tracking_error_mean_deg,
                current_a=baseline.current_mean_a,
                temperature_c=baseline.temperature_mean_c,
                vibration_mm_s=baseline.vibration_mean_mm_s,
                latency_ms=baseline.latency_mean_ms,
                connection_ok=True,
                mode="AUTO",
                task="pick_and_place",
                synthetic_anomaly=None,
                data_source="simulated",
                data_quality="simulated",
                component="both",
                battery_pct=battery,
                charging=charging,
                lidar_ok=lidar_ok,
                nav_state=nav_state,
                classification_label=classification_label,
                classification_confidence=classification_confidence,
            )
        )
    return rows


def test_arm_only_window_has_unavailable_agv_features() -> None:
    baseline = build_baselines(7)["Robot-01"]
    rows = _rows(battery=None, lidar_ok=None, nav_state=None)
    for row in rows:
        row.battery_pct = None
        row.charging = None
        row.lidar_ok = None
        row.nav_state = None
        row.classification_label = None
        row.classification_confidence = None
    features = extract_window_features(rows, baseline)
    for key in AGV_FEATURE_KEYS:
        assert features.observations[key].available is False
    risk = compute_risk(
        features=features,
        baseline=baseline,
        anomaly_frequency=0.0,
        anomaly_assessments_available=False,
        medium_threshold=40.0,
        high_threshold=70.0,
    )
    risk_keys = {component["key"] for component in risk.components}
    assert "agv_battery" not in risk_keys
    assert "agv_nav" not in risk_keys


def test_low_battery_raises_agv_risk_component() -> None:
    baseline = build_baselines(7)["Robot-03"]
    rows = _rows(
        battery=12.0,
        charging=False,
        lidar_ok=True,
        nav_state="navigating",
        classification_label="transport",
        classification_confidence=0.92,
    )
    features = extract_window_features(rows, baseline)
    battery = features.observations["agv_battery_pct"]
    assert battery.available is True
    assert battery.observed is not None and abs(battery.observed - 0.12) < 1e-9
    assert battery.model_value is not None and battery.model_value > 0.1

    risk = compute_risk(
        features=features,
        baseline=baseline,
        anomaly_frequency=0.0,
        anomaly_assessments_available=False,
        medium_threshold=40.0,
        high_threshold=70.0,
    )
    by_key = {component["key"]: component for component in risk.components}
    assert by_key["agv_battery"]["available"] is True
    assert (by_key["agv_battery"]["contribution"] or 0) > 0


def test_nav_fault_and_lidar_failure_features() -> None:
    baseline = build_baselines(7)["Robot-03"]
    rows = _rows(
        battery=80.0,
        charging=False,
        lidar_ok=False,
        nav_state="stuck",
        classification_label=None,
        classification_confidence=None,
    )
    features = extract_window_features(rows, baseline)
    assert features.value("agv_lidar_failure_rate") == 1.0
    assert features.value("agv_nav_fault_rate") == 1.0
    # No classification labels → unavailable, not zero.
    assert features.observations["agv_classification_low_conf_rate"].available is False

    risk = compute_risk(
        features=features,
        baseline=baseline,
        anomaly_frequency=0.0,
        anomaly_assessments_available=False,
        medium_threshold=40.0,
        high_threshold=70.0,
    )
    by_key = {component["key"]: component for component in risk.components}
    assert by_key["agv_lidar"]["available"] is True
    assert by_key["agv_nav"]["available"] is True
    assert (by_key["agv_nav"]["contribution"] or 0) > 0


def test_explanation_includes_agv_features_and_recommendations() -> None:
    baseline = build_baselines(7)["Robot-03"]
    rows = _rows(
        battery=10.0,
        charging=False,
        lidar_ok=True,
        nav_state="error",
        classification_label="transport",
        classification_confidence=0.9,
    )
    features = extract_window_features(rows, baseline)
    risk = compute_risk(
        features=features,
        baseline=baseline,
        anomaly_frequency=0.0,
        anomaly_assessments_available=False,
        medium_threshold=40.0,
        high_threshold=70.0,
    )
    explanation = build_explanation(
        robot_id="Robot-03",
        timestamp=utcnow(),
        anomaly_score=12.0,
        anomaly_threshold=70.0,
        risk_result=risk,
        health_score=90.0,
        features=features,
        anomaly_contributions=[],
        anomaly_frequency=0.0,
        onset_at=None,
        data_source="simulated",
        sample_count=len(rows),
    )
    feature_keys = {item["key"] for item in explanation["top_features"]}
    assert "agv_battery_pct" in feature_keys
    assert "agv_nav_fault_rate" in feature_keys
    risk_keys = {item["key"] for item in explanation["risk_components"]}
    assert "agv_battery" in risk_keys
    assert "agv_nav" in risk_keys
    # Battery at 10% should drive a mobile-base recommendation.
    joined = " ".join(explanation["recommended_inspection"]).lower()
    assert "battery" in joined or "myagv" in joined


def test_charging_softens_battery_severity() -> None:
    baseline = build_baselines(7)["Robot-03"]
    low = _rows(battery=10.0, charging=False, lidar_ok=True, nav_state="idle")
    charging = _rows(battery=10.0, charging=True, lidar_ok=True, nav_state="idle")
    risk_low = compute_risk(
        features=extract_window_features(low, baseline),
        baseline=baseline,
        anomaly_frequency=0.0,
        anomaly_assessments_available=False,
        medium_threshold=40.0,
        high_threshold=70.0,
    )
    risk_chg = compute_risk(
        features=extract_window_features(charging, baseline),
        baseline=baseline,
        anomaly_frequency=0.0,
        anomaly_assessments_available=False,
        medium_threshold=40.0,
        high_threshold=70.0,
    )

    def battery_points(risk) -> float:
        for component in risk.components:
            if component["key"] == "agv_battery":
                return component["contribution"] or 0.0
        return 0.0

    assert battery_points(risk_chg) < battery_points(risk_low)
