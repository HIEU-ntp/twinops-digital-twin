from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import numpy as np

from app.analytics.baselines import build_baselines
from app.analytics.evaluation import EvalWindow, _window_label, evaluate_model
from app.analytics.features import ANOMALY_FEATURE_KEYS
from app.analytics.model import AnomalyModelInfo, build_training_matrix
from app.core.time import utcnow


def make_window(
    *,
    index: int,
    robot_id: str,
    label: int,
    start,
    scenario: str = "temperature",
) -> EvalWindow:
    return EvalWindow(
        robot_id=robot_id,
        scenario=scenario,
        start=start + timedelta(minutes=10 * index),
        end=start + timedelta(minutes=10 * (index + 1)),
        vector=tuple(float(value) for value in range(len(ANOMALY_FEATURE_KEYS))),
        label=label,
        label_type="injected" if label else "normal",
    )


def test_evaluation_metrics_are_bounded_and_counted() -> None:
    start = utcnow()
    windows = [
        make_window(index=index, robot_id="Robot-03", label=1, start=start)
        for index in range(10)
    ] + [
        make_window(index=index, robot_id="Robot-02", label=0, start=start)
        for index in range(10)
    ]
    scores = np.asarray([90, 88, 85, 80, 70, 65, 60, 55, 40, 30] + [20] * 10, dtype=float)
    metrics = evaluate_model(
        "test-model",
        windows,
        scores,
        threshold=60.0,
        target_fpr=0.01,
        window_minutes=10,
    )

    assert metrics["status"] == "ok"
    assert metrics["windows"] == 20
    assert metrics["positives"] == 10
    assert metrics["negatives"] == 10
    assert 0.0 <= metrics["pr_auc"] <= 1.0
    assert 0.0 <= metrics["roc_auc"] <= 1.0
    assert 0.0 <= metrics["recall_at_target_fpr"] <= 1.0
    assert metrics["confusion"]["true_positive"] == 7
    assert metrics["confusion"]["true_negative"] == 10
    assert metrics["false_alarms_per_robot_day"] == 0.0


def test_window_labels_follow_profile_not_incidental_labels() -> None:
    healthy = [SimpleNamespace(synthetic_anomaly="latency_spike")]
    assert _window_label(healthy, 0, "healthy") == (0, "normal")
    assert _window_label(healthy, 0, "communication") == (1, "latency_spike")
    assert _window_label([], 1, "communication") == (1, "missing_records")
    assert _window_label(
        [SimpleNamespace(synthetic_anomaly="temperature_drift")],
        0,
        "temperature",
    ) == (1, "temperature_drift")


def test_training_matrix_excludes_data_gap_and_supports_loro() -> None:
    baselines = build_baselines(7)
    matrix = build_training_matrix(
        baselines,
        seed=42,
        training_windows=40,
        robot_ids=["Robot-01", "Robot-02", "Robot-03"],
    )
    assert matrix.shape == (40, len(ANOMALY_FEATURE_KEYS))
    assert np.all(np.isfinite(matrix))
    assert "data_gap_rate" not in ANOMALY_FEATURE_KEYS
    assert "data_gap_rate" not in AnomalyModelInfo().feature_names
    assert AnomalyModelInfo().version == "isolation-forest-v3"
