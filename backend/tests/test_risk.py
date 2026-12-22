from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest

from app.analytics.baselines import build_baselines
from app.services.baseline_calibration import calibrate_baseline_from_rows
from app.analytics.features import extract_window_features
from app.analytics.model import AnomalyScorer
from app.analytics.risk import compute_risk, finalize_health
from app.analytics.xai import build_explanation
from app.core.time import utcnow


def make_rows(
    *,
    robot_id: str = "Robot-01",
    count: int = 120,
    temperature: float | None = None,
    vibration: float | None = None,
    current: float | None = None,
    tracking: float = 0.11,
    latency: float = 35.0,
    connection_ok: bool = True,
    missing_every: int | None = None,
) -> list[SimpleNamespace]:
    rows: list[SimpleNamespace] = []
    start = utcnow() - timedelta(seconds=5 * count)
    for index in range(count):
        if missing_every and index % missing_every == 0:
            continue
        rows.append(
            SimpleNamespace(
                robot_id=robot_id,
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
                tracking_error_deg=tracking,
                current_a=current,
                temperature_c=temperature,
                vibration_mm_s=vibration,
                latency_ms=latency,
                connection_ok=connection_ok,
                mode="AUTO",
                task="pick_and_place",
                synthetic_anomaly=None,
                data_source="simulated",
                data_quality="simulated",
            )
        )
    return rows


def test_missing_signal_is_not_treated_as_zero() -> None:
    baselines = build_baselines(7)
    baseline = baselines["Robot-01"]
    rows = make_rows(
        temperature=None,
        vibration=baseline.vibration_mean_mm_s,
        current=baseline.current_mean_a,
        tracking=baseline.tracking_error_mean_deg,
        latency=baseline.latency_mean_ms,
    )
    features = extract_window_features(rows, baseline)
    assert features.availability["temperature_deviation_c"] is False
    assert features.value("temperature_deviation_c") is None

    risk = compute_risk(
        features=features,
        baseline=baseline,
        anomaly_frequency=0.0,
        anomaly_assessments_available=True,
        medium_threshold=30.0,
        high_threshold=60.0,
    )
    temperature_component = next(
        item for item in risk.components if item["key"] == "temperature"
    )
    assert temperature_component["available"] is False
    assert temperature_component["contribution"] is None
    assert any("Temperature" in warning for warning in risk.warnings)
    assert risk.score < 20


def test_risk_categories_and_missing_weights_renormalize() -> None:
    baselines = build_baselines(7)
    baseline = baselines["Robot-02"]
    rows = make_rows(
        robot_id="Robot-02",
        temperature=baseline.temperature_mean_c + 14,
        vibration=baseline.vibration_mean_mm_s + 4.0,
        current=baseline.current_mean_a + 4.0,
        tracking=baseline.tracking_error_mean_deg + 2.0,
        latency=500.0,
        connection_ok=False,
        missing_every=3,
    )
    features = extract_window_features(rows, baseline)
    high_risk = compute_risk(
        features=features,
        baseline=baseline,
        anomaly_frequency=1.0,
        anomaly_assessments_available=True,
        medium_threshold=30.0,
        high_threshold=60.0,
    )
    assert high_risk.category == "High"
    assert high_risk.score > 60
    assert sum(
        item["weight_pct"] for item in high_risk.components if item["available"]
    ) == pytest.approx(100.0, abs=0.3)

    healthy_rows = make_rows(
        robot_id="Robot-02",
        temperature=baseline.temperature_mean_c,
        vibration=baseline.vibration_mean_mm_s,
        current=baseline.current_mean_a,
        tracking=baseline.tracking_error_mean_deg,
        latency=baseline.latency_mean_ms,
    )
    healthy_features = extract_window_features(healthy_rows, baseline)
    low_risk = compute_risk(
        features=healthy_features,
        baseline=baseline,
        anomaly_frequency=0.0,
        anomaly_assessments_available=True,
        medium_threshold=30.0,
        high_threshold=60.0,
    )
    assert low_risk.category == "Low"
    assert low_risk.score < 15


def test_health_score_bounds() -> None:
    assert finalize_health(
        risk_score=0, anomaly_score=0, data_gap_rate=0, comm_failure_rate=0
    ) == 100
    worst = finalize_health(
        risk_score=100, anomaly_score=100, data_gap_rate=1, comm_failure_rate=0.5
    )
    assert 0 <= worst <= 20


def test_anomaly_model_separates_normal_and_injected_windows() -> None:
    baselines = build_baselines(7)
    scorer = AnomalyScorer.train(baselines, seed=42)
    baseline = baselines["Robot-01"]
    normal_rows = make_rows(
        temperature=baseline.temperature_mean_c,
        vibration=baseline.vibration_mean_mm_s,
        current=baseline.current_mean_a,
        tracking=baseline.tracking_error_mean_deg,
        latency=baseline.latency_mean_ms,
    )
    injected_rows = make_rows(
        temperature=baseline.temperature_mean_c + 14,
        vibration=baseline.vibration_mean_mm_s + 4.0,
        current=baseline.current_mean_a,
        tracking=baseline.tracking_error_mean_deg,
        latency=baseline.latency_mean_ms,
    )
    normal = extract_window_features(normal_rows, baseline)
    injected = extract_window_features(injected_rows, baseline)
    normal_score, _ = scorer.score(normal.observations)
    injected_score, _ = scorer.score(injected.observations)
    assert 0 <= normal_score <= 100
    assert 0 <= injected_score <= 100
    assert injected_score > normal_score + 15
    assert injected_score > 62


def test_xai_explanation_uses_actual_feature_values() -> None:
    baselines = build_baselines(7)
    scorer = AnomalyScorer.train(baselines, seed=42)
    baseline = baselines["Robot-02"]
    rows = make_rows(
        robot_id="Robot-02",
        temperature=baseline.temperature_mean_c,
        vibration=baseline.vibration_mean_mm_s + 4.2,
        current=baseline.current_mean_a,
        tracking=baseline.tracking_error_mean_deg,
        latency=baseline.latency_mean_ms,
    )
    features = extract_window_features(rows, baseline)
    anomaly_score, _ = scorer.score(features.observations)
    risk = compute_risk(
        features=features,
        baseline=baseline,
        anomaly_frequency=0.8,
        anomaly_assessments_available=True,
        medium_threshold=30.0,
        high_threshold=60.0,
    )
    contributions = scorer.contributions(features.observations, anomaly_score)
    explanation = build_explanation(
        robot_id="Robot-02",
        timestamp=rows[-1].timestamp,
        anomaly_score=anomaly_score,
        anomaly_threshold=62.0,
        risk_result=risk,
        health_score=45.0,
        features=features,
        anomaly_contributions=contributions,
        anomaly_frequency=0.8,
        onset_at=None,
        data_source="simulated",
        sample_count=len(rows),
    )
    vibration = next(
        item for item in explanation["top_features"] if item["key"] == "vibration_deviation_mm_s"
    )
    assert vibration["observed"] == pytest.approx(baseline.vibration_mean_mm_s + 4.2)
    assert vibration["anomaly_contribution_pct"] is not None
    assert vibration["anomaly_contribution_pct"] > 0
    assert "vibration" in explanation["narrative"].lower()
    assert any("simulated" in warning.lower() for warning in explanation["data_warnings"])
    assert explanation["robot_id"] == "Robot-02"
    assert explanation["maintenance_risk_score"] == risk.score


def test_contributions_handle_unavailable_features_without_failing() -> None:
    baselines = build_baselines(7)
    scorer = AnomalyScorer.train(baselines, seed=42)
    baseline = baselines["Robot-01"]
    rows = make_rows(
        temperature=baseline.temperature_mean_c + 6,
        vibration=None,
        current=None,
        tracking=baseline.tracking_error_mean_deg,
        latency=baseline.latency_mean_ms,
    )
    features = extract_window_features(rows, baseline)
    anomaly_score, _ = scorer.score(features.observations)
    contributions = scorer.contributions(features.observations, anomaly_score)
    risk = compute_risk(
        features=features,
        baseline=baseline,
        anomaly_frequency=0.0,
        anomaly_assessments_available=True,
        medium_threshold=30.0,
        high_threshold=60.0,
    )
    explanation = build_explanation(
        robot_id="Robot-01",
        timestamp=rows[-1].timestamp,
        anomaly_score=anomaly_score,
        anomaly_threshold=62.0,
        risk_result=risk,
        health_score=80.0,
        features=features,
        anomaly_contributions=contributions,
        anomaly_frequency=0.0,
        onset_at=None,
        data_source="external",
        sample_count=len(rows),
    )
    temperature = next(
        item for item in contributions if item["key"] == "temperature_deviation_c"
    )
    vibration = next(
        item for item in contributions if item["key"] == "vibration_deviation_mm_s"
    )
    assert temperature["available"] is True
    assert temperature["score_impact"] is not None
    assert vibration["available"] is False
    assert vibration["score_impact"] is None
    assert explanation["recommended_inspection"]


def test_window_gap_estimation_detects_missing_records() -> None:
    baseline = build_baselines(7)["Robot-01"]
    complete = make_rows(
        temperature=baseline.temperature_mean_c,
        vibration=baseline.vibration_mean_mm_s,
        current=baseline.current_mean_a,
        tracking=baseline.tracking_error_mean_deg,
        latency=baseline.latency_mean_ms,
    )
    assert extract_window_features(complete, baseline).value("data_gap_rate") == 0.0
    with_gaps = make_rows(
        temperature=baseline.temperature_mean_c,
        vibration=baseline.vibration_mean_mm_s,
        current=baseline.current_mean_a,
        tracking=baseline.tracking_error_mean_deg,
        latency=baseline.latency_mean_ms,
        missing_every=2,
    )
    features = extract_window_features(
        with_gaps,
        baseline,
        expected_interval_seconds=5.0,
        window_start=with_gaps[0].timestamp,
        window_end=with_gaps[-1].timestamp,
    )
    assert features.value("data_gap_rate") is not None
    assert features.value("data_gap_rate") > 0.2


def test_temperature_below_baseline_is_not_degradation() -> None:
    baselines = build_baselines(7)
    scorer = AnomalyScorer.train(baselines, seed=42)
    baseline = baselines["Robot-01"]
    rows = make_rows(
        temperature=baseline.temperature_mean_c - 3.7,
        vibration=None,
        current=None,
        tracking=baseline.tracking_error_mean_deg,
        latency=None,
    )
    features = extract_window_features(rows, baseline)
    assert features.value("temperature_deviation_c") == 0.0
    assert features.observed("temperature_deviation_c") == pytest.approx(
        baseline.temperature_mean_c - 3.7
    )
    score, _ = scorer.score(features.observations)
    assert score < 62
    risk = compute_risk(
        features=features,
        baseline=baseline,
        anomaly_frequency=0.0,
        anomaly_assessments_available=True,
        medium_threshold=30.0,
        high_threshold=60.0,
    )
    temperature = next(item for item in risk.components if item["key"] == "temperature")
    assert temperature["severity_pct"] == 0.0
    assert risk.category == "Low"


def test_field_calibration_preserves_gripper_configuration() -> None:
    baseline = build_baselines(7)["Robot-01"]
    rows = [
        SimpleNamespace(
            temperature_c=35.0 + (index % 3) * 0.1,
            vibration_mm_s=None,
            current_a=None,
            latency_ms=None,
            tracking_error_deg=None,
        )
        for index in range(40)
    ]
    calibrated = calibrate_baseline_from_rows(baseline, rows, minimum_samples=30)
    assert calibrated.baseline_source == "field-calibrated"
    assert calibrated.tool_id == "adaptive_gripper"
    assert calibrated.configuration_id == "mycobot_280_pi_adaptive_gripper"
    assert calibrated.temperature_mean_c == pytest.approx(35.1, abs=0.05)
    assert calibrated.temperature_std_c > 0
    assert calibrated.calibration_samples == 40
