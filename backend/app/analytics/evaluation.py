from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterable

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score, roc_curve

from app.analytics.baselines import BaselineProfile, build_baselines
from app.analytics.features import ANOMALY_FEATURE_KEYS, extract_window_features
from app.analytics.model import AnomalyScorer, build_training_matrix
from app.core.time import ensure_utc, iso_utc, parse_iso_utc, utcnow
from app.domain.constants import ROBOT_BY_ID, ROBOT_DEFINITIONS
from app.simulator.generator import MockTelemetryGenerator

EVAL_ROBOTS: tuple[str, ...] = tuple(robot.id for robot in ROBOT_DEFINITIONS)
EXCLUDED_ROBOTS: tuple[str, ...] = ()
EXPECTED_LABELS: dict[str, frozenset[str]] = {
    "healthy": frozenset(),
    "communication": frozenset({"communication_dropout", "latency_spike"}),
    "temperature": frozenset({"temperature_drift"}),
    "vibration": frozenset({"vibration_increase"}),
    "tracking": frozenset({"tracking_error_spike"}),
    "current": frozenset({"current_spike"}),
}
LABEL_RULE = (
    "A window is positive when a sample carries the robot profile's expected injected "
    "label. Incidental labels outside the profile are ignored. The fleet benchmark uses "
    "the three configured robots (healthy QA arm, temperature-demo QA arm, healthy "
    "mobile cell); no mixed-profile robot is excluded."
)
LIMITATIONS = (
    "This is a simulation-only benchmark, not evidence of field performance.",
    "Negative windows come from Robot-01 and from periods when fault-profile robots were not injected.",
    "Fault labels come from the deterministic simulator and may not match physical failure modes.",
    "The benchmark does not measure remaining useful life, diagnosis accuracy, or operator outcomes.",
)


@dataclass(frozen=True)
class EvalWindow:
    robot_id: str
    scenario: str
    start: datetime
    end: datetime
    vector: tuple[float, ...]
    label: int
    label_type: str


@dataclass
class ModelBundle:
    name: str
    scorer: AnomalyScorer
    zscore_mean: np.ndarray
    zscore_std: np.ndarray
    mahalanobis_mean: np.ndarray
    mahalanobis_inverse: np.ndarray
    thresholds: dict[str, float]

    def score(self, matrix: np.ndarray) -> dict[str, np.ndarray]:
        zscore = np.max(
            np.abs((matrix - self.zscore_mean) / self.zscore_std),
            axis=1,
        )
        difference = matrix - self.mahalanobis_mean
        mahalanobis = np.sqrt(
            np.einsum("ij,jk,ik->i", difference, self.mahalanobis_inverse, difference)
        )
        isolation = np.asarray(
            [self.scorer.score_vector(list(row)) for row in matrix],
            dtype=float,
        )
        return {
            "isolation_forest": isolation,
            "robust_zscore": zscore,
            "mahalanobis": mahalanobis,
        }


def _row_from_sample(sample: Any) -> SimpleNamespace:
    return SimpleNamespace(
        timestamp=sample.timestamp,
        temperature_c=sample.temperature_c,
        vibration_mm_s=sample.vibration_mm_s,
        current_a=sample.current_a,
        tracking_error_deg=sample.tracking_error_deg,
        latency_ms=sample.latency_ms,
        connection_ok=sample.connection_ok,
        synthetic_anomaly=sample.synthetic_anomaly,
    )


def _vector(features: Any) -> tuple[float, ...] | None:
    values: list[float] = []
    for key in ANOMALY_FEATURE_KEYS:
        value = features.value(key)
        if value is None:
            return None
        values.append(float(value))
    return tuple(values)


def _window_label(
    rows: list[SimpleNamespace],
    missing_records: int,
    scenario: str,
) -> tuple[int, str]:
    expected = EXPECTED_LABELS.get(scenario, frozenset())
    labels = [
        row.synthetic_anomaly
        for row in rows
        if row.synthetic_anomaly in expected
    ]
    if labels:
        return 1, str(labels[0])
    if scenario == "communication" and missing_records > 0:
        return 1, "missing_records"
    return 0, "normal"


def generate_windows(
    *,
    baselines: dict[str, BaselineProfile],
    start: datetime,
    end: datetime,
    robot_ids: Iterable[str] = EVAL_ROBOTS,
    sample_seconds: int = 60,
    window_minutes: int = 10,
    stride_minutes: int = 10,
    seed: int = 42,
) -> list[EvalWindow]:
    generator = MockTelemetryGenerator(
        seed=seed,
        anchor_at=start,
        baselines=baselines,
    )
    window = timedelta(minutes=window_minutes)
    stride = timedelta(minutes=stride_minutes)
    sample_step = timedelta(seconds=sample_seconds)
    windows: list[EvalWindow] = []

    for robot_id in robot_ids:
        if robot_id not in ROBOT_BY_ID:
            raise KeyError(f"Unknown robot: {robot_id}")
        rows: list[SimpleNamespace] = []
        dropped: list[datetime] = []
        stamp = start
        while stamp < end:
            sample = generator.sample(robot_id, stamp)
            if sample is None:
                dropped.append(stamp)
            else:
                rows.append(_row_from_sample(sample))
            stamp += sample_step

        window_start = start
        while window_start + window <= end:
            window_end = window_start + window
            window_rows = [
                row for row in rows if window_start <= row.timestamp < window_end
            ]
            missing_records = sum(
                1 for stamp in dropped if window_start <= stamp < window_end
            )
            if len(window_rows) >= 3:
                features = extract_window_features(
                    window_rows,
                    baselines[robot_id],
                    expected_interval_seconds=sample_seconds,
                    window_start=window_start,
                    window_end=window_end,
                )
                vector = _vector(features)
                if vector is not None:
                    label, label_type = _window_label(
                        window_rows,
                        missing_records,
                        ROBOT_BY_ID[robot_id].scenario_key,
                    )
                    windows.append(
                        EvalWindow(
                            robot_id=robot_id,
                            scenario=ROBOT_BY_ID[robot_id].scenario_key,
                            start=window_start,
                            end=window_end,
                            vector=vector,
                            label=label,
                            label_type=label_type,
                        )
                    )
            window_start += stride

    return windows


def _fit_model(
    *,
    baselines: dict[str, BaselineProfile],
    train_robot_ids: Iterable[str],
    seed: int,
    training_windows: int,
    target_fpr: float,
) -> ModelBundle:
    matrix = build_training_matrix(
        baselines,
        seed=seed,
        training_windows=training_windows,
        robot_ids=train_robot_ids,
    )
    scorer = AnomalyScorer.train(
        baselines,
        seed=seed,
        training_windows=training_windows,
        robot_ids=train_robot_ids,
    )
    mean = matrix.mean(axis=0)
    std = matrix.std(axis=0)
    std = np.where(std < 1e-9, 1.0, std)
    mahalanobis_mean = matrix.mean(axis=0)
    covariance = np.cov(matrix, rowvar=False)
    mahalanobis_inverse = np.linalg.pinv(covariance)
    bundle = ModelBundle(
        name="global",
        scorer=scorer,
        zscore_mean=mean,
        zscore_std=std,
        mahalanobis_mean=mahalanobis_mean,
        mahalanobis_inverse=mahalanobis_inverse,
        thresholds={},
    )
    training_scores = bundle.score(matrix)
    quantile = 1.0 - target_fpr
    bundle.thresholds = {
        name: float(np.quantile(scores, quantile))
        for name, scores in training_scores.items()
    }
    return bundle


def _recall_at_fpr(
    y_true: np.ndarray,
    scores: np.ndarray,
    target_fpr: float,
) -> float | None:
    if len(np.unique(y_true)) < 2:
        return None
    fpr, tpr, _ = roc_curve(y_true, scores)
    eligible = np.where(fpr <= target_fpr)[0]
    if len(eligible) == 0:
        return 0.0
    return float(tpr[eligible[-1]])


def _detection_delay(
    windows: list[EvalWindow],
    scores: np.ndarray,
    threshold: float,
) -> dict[str, Any]:
    grouped: dict[str, list[tuple[EvalWindow, float]]] = defaultdict(list)
    for window, score in zip(windows, scores, strict=True):
        grouped[window.robot_id].append((window, float(score)))

    delays: list[float] = []
    detected = 0
    missed = 0
    for entries in grouped.values():
        ordered = sorted(entries, key=lambda item: item[0].start)
        run_start: datetime | None = None
        run_detected = False
        for window, score in ordered:
            if window.label == 1:
                if run_start is None:
                    run_start = window.start
                    run_detected = False
                if score >= threshold and not run_detected:
                    delays.append((window.start - run_start).total_seconds() / 60.0)
                    run_detected = True
            elif run_start is not None:
                if run_detected:
                    detected += 1
                else:
                    missed += 1
                run_start = None
        if run_start is not None:
            if run_detected:
                detected += 1
            else:
                missed += 1

    return {
        "detected_runs": detected,
        "missed_runs": missed,
        "median_delay_minutes": float(np.median(delays)) if delays else None,
    }


def evaluate_model(
    model_name: str,
    windows: list[EvalWindow],
    scores: np.ndarray,
    threshold: float,
    target_fpr: float,
    window_minutes: int,
) -> dict[str, Any]:
    y_true = np.asarray([window.label for window in windows], dtype=int)
    scores = np.asarray(scores, dtype=float)
    positives = int(y_true.sum())
    negatives = int(len(y_true) - positives)
    if len(y_true) == 0 or positives == 0 or negatives == 0:
        return {
            "model": model_name,
            "status": "insufficient_classes",
            "windows": len(y_true),
            "positives": positives,
            "negatives": negatives,
        }

    predictions = scores >= threshold
    true_positive = int(np.sum(predictions & (y_true == 1)))
    false_positive = int(np.sum(predictions & (y_true == 0)))
    false_negative = int(np.sum((~predictions) & (y_true == 1)))
    true_negative = int(np.sum((~predictions) & (y_true == 0)))
    negative_days = max(negatives * window_minutes / 1440.0, 1e-9)
    precision = true_positive / max(1, true_positive + false_positive)
    recall = true_positive / max(1, true_positive + false_negative)
    detection = _detection_delay(windows, scores, threshold)

    return {
        "model": model_name,
        "status": "ok",
        "windows": len(y_true),
        "positives": positives,
        "negatives": negatives,
        "threshold": round(float(threshold), 4),
        "pr_auc": round(float(average_precision_score(y_true, scores)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, scores)), 4),
        "recall_at_target_fpr": (
            round(value, 4)
            if (value := _recall_at_fpr(y_true, scores, target_fpr)) is not None
            else None
        ),
        "precision_at_threshold": round(float(precision), 4),
        "recall_at_threshold": round(float(recall), 4),
        "false_alarms_per_robot_day": round(
            float(false_positive / negative_days), 3
        ),
        "confusion": {
            "true_positive": true_positive,
            "false_positive": false_positive,
            "false_negative": false_negative,
            "true_negative": true_negative,
        },
        **detection,
    }


def _scenario_summary(
    windows: list[EvalWindow],
    scores_by_model: dict[str, np.ndarray],
) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    scenarios = sorted({window.scenario for window in windows})
    for scenario in scenarios:
        indices = [index for index, window in enumerate(windows) if window.scenario == scenario]
        labels = np.asarray([windows[index].label for index in indices], dtype=int)
        entry: dict[str, Any] = {
            "windows": len(indices),
            "positives": int(labels.sum()),
            "negatives": int(len(labels) - labels.sum()),
        }
        for model_name, scores in scores_by_model.items():
            entry[model_name] = {
                "mean_score_positive": (
                    round(float(np.mean(scores[indices][labels == 1])), 3)
                    if np.any(labels == 1)
                    else None
                ),
                "mean_score_negative": (
                    round(float(np.mean(scores[indices][labels == 0])), 3)
                    if np.any(labels == 0)
                    else None
                ),
            }
        summary[scenario] = entry
    return summary


def _macro_average(per_robot: dict[str, dict[str, Any]], key: str) -> dict[str, float]:
    values: dict[str, list[float]] = defaultdict(list)
    for robot_metrics in per_robot.values():
        for model_name, metrics in robot_metrics.items():
            value = metrics.get(key)
            if isinstance(value, (int, float)) and math.isfinite(float(value)):
                values[model_name].append(float(value))
    return {
        model_name: round(float(np.mean(model_values)), 4)
        for model_name, model_values in values.items()
        if model_values
    }


def _threshold_sweep(
    windows: list[EvalWindow],
    scores: np.ndarray,
    target_fpr: float,
    window_minutes: int,
    thresholds: Iterable[float],
) -> list[dict[str, Any]]:
    sweep: list[dict[str, Any]] = []
    for threshold in thresholds:
        metrics = evaluate_model(
            "isolation_forest",
            windows,
            scores,
            float(threshold),
            target_fpr,
            window_minutes,
        )
        sweep.append(
            {
                "threshold": round(float(threshold), 2),
                "precision": metrics.get("precision_at_threshold"),
                "recall": metrics.get("recall_at_threshold"),
                "false_alarms_per_robot_day": metrics.get(
                    "false_alarms_per_robot_day"
                ),
                "median_delay_minutes": metrics.get("median_delay_minutes"),
                "detected_runs": metrics.get("detected_runs"),
                "missed_runs": metrics.get("missed_runs"),
            }
        )
    return sweep


def run_evaluation(
    *,
    seed: int = 42,
    history_hours: int = 24,
    sample_seconds: int = 60,
    window_minutes: int = 10,
    stride_minutes: int = 10,
    training_windows: int = 1600,
    target_fpr: float = 0.01,
    production_threshold: float = 62.0,
    end: datetime | None = None,
) -> dict[str, Any]:
    now = ensure_utc(end if end is not None else utcnow()).replace(microsecond=0)
    start = now - timedelta(hours=history_hours)
    baselines = build_baselines(seed)
    windows = generate_windows(
        baselines=baselines,
        start=start,
        end=now,
        sample_seconds=sample_seconds,
        window_minutes=window_minutes,
        stride_minutes=stride_minutes,
        seed=seed,
    )
    if not windows:
        raise RuntimeError("No evaluation windows were generated.")
    matrix = np.asarray([window.vector for window in windows], dtype=float)
    all_train_robots = tuple(sorted(baselines))

    global_bundle = _fit_model(
        baselines=baselines,
        train_robot_ids=all_train_robots,
        seed=seed,
        training_windows=training_windows,
        target_fpr=target_fpr,
    )
    global_scores = global_bundle.score(matrix)
    global_metrics = {
        name: evaluate_model(
            name,
            windows,
            scores,
            global_bundle.thresholds[name],
            target_fpr,
            window_minutes,
        )
        for name, scores in global_scores.items()
    }

    loro: dict[str, dict[str, Any]] = {}
    for held_out in EVAL_ROBOTS:
        train_robots = tuple(robot for robot in all_train_robots if robot != held_out)
        fold_bundle = _fit_model(
            baselines=baselines,
            train_robot_ids=train_robots,
            seed=seed,
            training_windows=training_windows,
            target_fpr=target_fpr,
        )
        indices = [index for index, window in enumerate(windows) if window.robot_id == held_out]
        fold_windows = [windows[index] for index in indices]
        fold_scores = fold_bundle.score(matrix[indices])
        loro[held_out] = {
            name: evaluate_model(
                name,
                fold_windows,
                scores,
                fold_bundle.thresholds[name],
                target_fpr,
                window_minutes,
            )
            for name, scores in fold_scores.items()
        }

    return {
        "generated_at": iso_utc(now),
        "config": {
            "seed": seed,
            "history_hours": history_hours,
            "sample_seconds": sample_seconds,
            "window_minutes": window_minutes,
            "stride_minutes": stride_minutes,
            "training_windows": training_windows,
            "target_fpr": target_fpr,
            "production_threshold": production_threshold,
            "anomaly_features": list(ANOMALY_FEATURE_KEYS),
        },
        "dataset": {
            "windows": len(windows),
            "positives": int(sum(window.label for window in windows)),
            "negatives": int(sum(1 - window.label for window in windows)),
            "robots": list(EVAL_ROBOTS),
            "excluded_robots": list(EXCLUDED_ROBOTS),
            "label_rule": LABEL_RULE,
        },
        "global": global_metrics,
        "isolation_forest_at_production_threshold": evaluate_model(
            "isolation_forest_at_production_threshold",
            windows,
            global_scores["isolation_forest"],
            production_threshold,
            target_fpr,
            window_minutes,
        ),
        "isolation_forest_threshold_sweep": _threshold_sweep(
            windows,
            global_scores["isolation_forest"],
            target_fpr,
            window_minutes,
            thresholds=(50.0, 62.0, 70.0, 80.0, 90.0),
        ),
        "leave_one_robot_out": loro,
        "loro_macro_average": {
            "pr_auc": _macro_average(loro, "pr_auc"),
            "roc_auc": _macro_average(loro, "roc_auc"),
            "recall_at_target_fpr": _macro_average(loro, "recall_at_target_fpr"),
            "precision_at_threshold": _macro_average(loro, "precision_at_threshold"),
            "false_alarms_per_robot_day": _macro_average(
                loro, "false_alarms_per_robot_day"
            ),
        },
        "per_scenario": _scenario_summary(windows, global_scores),
        "limitations": list(LIMITATIONS),
    }


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate synthetic-window anomaly detection with baselines."
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--history-hours", type=int, default=24)
    parser.add_argument("--sample-seconds", type=int, default=60)
    parser.add_argument("--window-minutes", type=int, default=10)
    parser.add_argument("--stride-minutes", type=int, default=10)
    parser.add_argument("--training-windows", type=int, default=1600)
    parser.add_argument("--target-fpr", type=float, default=0.01)
    parser.add_argument("--production-threshold", type=float, default=62.0)
    parser.add_argument(
        "--end",
        type=str,
        default=None,
        help="Optional ISO-8601 UTC end timestamp for a reproducible run.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "data" / "anomaly_evaluation.json",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    report = run_evaluation(
        seed=args.seed,
        history_hours=args.history_hours,
        sample_seconds=args.sample_seconds,
        window_minutes=args.window_minutes,
        stride_minutes=args.stride_minutes,
        training_windows=args.training_windows,
        target_fpr=args.target_fpr,
        production_threshold=args.production_threshold,
        end=parse_iso_utc(args.end) if args.end else None,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["loro_macro_average"], indent=2))
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
