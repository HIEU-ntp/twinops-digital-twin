from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from app.analytics.baselines import BaselineProfile
from app.analytics.features import ANOMALY_FEATURE_KEYS, FEATURE_BY_KEY, FeatureObservation


@dataclass
class AnomalyModelInfo:
    name: str = "isolation-forest"
    version: str = "isolation-forest-v3"
    training_source: str = "synthetic-normal-windows"
    training_windows: int = 0
    contamination: float = 0.03
    feature_names: tuple[str, ...] = ANOMALY_FEATURE_KEYS
    calibration: dict = field(default_factory=dict)
    notes: str = (
        "Isolation Forest trained on synthetic normal-operation telemetry features. "
        "External robots use a robust field-calibrated baseline when enough real samples exist; "
        "Robot-01 is calibrated for the myCobot 280 Pi with adaptive gripper. "
        "Temperature is one-sided: cooler-than-baseline readings are not treated as degradation. "
        "Data-gap rate is excluded and handled by the transparent risk score. "
        "The 0-100 mapping is a relative novelty score, not a failure probability."
    )

    def as_metadata(self) -> dict:
        return {
            "name": self.name,
            "version": self.version,
            "training_source": self.training_source,
            "training_windows": self.training_windows,
            "contamination": self.contamination,
            "feature_names": list(self.feature_names),
            "calibration": self.calibration,
            "notes": self.notes,
        }


def _normal_window_sample(rng: np.random.Generator, baseline: BaselineProfile) -> list[float]:
    """Draw one plausible normal-operation feature vector for model fitting.

    The simulated normal data includes occasional failed connection samples and
    the latency increase that accompanies them. Without that, an isolated normal
    dropout would be misclassified as a major anomaly.
    """

    sample_count = 120
    temperature_deviation = rng.normal(0.0, 1.0)
    vibration_deviation = rng.normal(0.0, 0.14)
    current_spike_rate = float(rng.beta(0.25, 40.0))
    tracking_error = max(0.01, float(rng.normal(baseline.tracking_error_mean_deg, 0.045)))
    failure_count = int(rng.binomial(sample_count, 0.004))
    comm_failure_rate = failure_count / sample_count
    failure_latency = (
        float(rng.uniform(250.0, 1200.0, size=failure_count).sum()) / sample_count
        if failure_count
        else 0.0
    )
    latency = max(
        1.0, float(rng.normal(baseline.latency_mean_ms + 2.0, 2.8)) + failure_latency
    )
    return [
        temperature_deviation,
        vibration_deviation,
        current_spike_rate,
        tracking_error,
        latency,
        comm_failure_rate,
    ]


def build_training_matrix(
    baselines: dict[str, BaselineProfile],
    *,
    seed: int = 42,
    training_windows: int = 1600,
    robot_ids: Iterable[str] | None = None,
) -> np.ndarray:
    """Build the synthetic normal-operation matrix used to fit the anomaly model.

    ``robot_ids`` supports leave-one-robot-out evaluation without duplicating the
    training distribution. The returned columns follow ``ANOMALY_FEATURE_KEYS``.
    """

    rng = np.random.default_rng(seed + 104729)
    robots = sorted(robot_ids if robot_ids is not None else baselines)
    if not robots:
        raise ValueError("At least one robot is required to build a training matrix.")
    missing = [robot_id for robot_id in robots if robot_id not in baselines]
    if missing:
        raise KeyError(f"Unknown baseline robots: {', '.join(missing)}")
    samples = [
        _normal_window_sample(rng, baselines[robots[index % len(robots)]])
        for index in range(training_windows)
    ]
    return np.asarray(samples, dtype=float)


class AnomalyScorer:
    """Small, deterministic anomaly model with transparent 0-100 normalization."""

    def __init__(
        self,
        scaler: StandardScaler,
        model: IsolationForest,
        info: AnomalyModelInfo,
        reference_vector: np.ndarray,
        calibration: dict,
    ) -> None:
        self.scaler = scaler
        self.model = model
        self.info = info
        self.reference_vector = reference_vector
        self.calibration = calibration

    @classmethod
    def train(
        cls,
        baselines: dict[str, BaselineProfile],
        seed: int = 42,
        training_windows: int = 1600,
        contamination: float = 0.03,
        robot_ids: Iterable[str] | None = None,
    ) -> "AnomalyScorer":
        matrix = build_training_matrix(
            baselines,
            seed=seed,
            training_windows=training_windows,
            robot_ids=robot_ids,
        )
        scaler = StandardScaler().fit(matrix)
        transformed = scaler.transform(matrix)
        isolation_forest = IsolationForest(
            n_estimators=220,
            contamination=contamination,
            random_state=seed,
            n_jobs=1,
        )
        isolation_forest.fit(transformed)

        decisions = isolation_forest.decision_function(transformed)
        median_decision = float(np.median(decisions))
        q05_decision = float(np.quantile(decisions, 0.05))
        # Map the training median to 50 and the 5th percentile (more anomalous)
        # to 85 on a 0-100 novelty scale. This is a documented heuristic, not a
        # calibrated probability.
        spread = median_decision - q05_decision
        k = math.log(0.85 / 0.15) / spread if spread > 1e-9 else 15.0
        calibration = {
            "mapping": "100 * sigmoid(k * (median_decision - decision_function))",
            "median_decision": median_decision,
            "q05_decision": q05_decision,
            "k": k,
            "training_decision_min": float(np.min(decisions)),
            "training_decision_max": float(np.max(decisions)),
        }
        info = AnomalyModelInfo(
            training_windows=training_windows, contamination=contamination, calibration=calibration
        )
        reference_vector = np.median(matrix, axis=0)
        return cls(scaler, isolation_forest, info, reference_vector, calibration)

    def _decision(self, vector: np.ndarray) -> float:
        transformed = self.scaler.transform(vector.reshape(1, -1))
        return float(self.model.decision_function(transformed)[0])

    def score_vector(self, values: list[float]) -> float:
        decision = self._decision(np.asarray(values, dtype=float))
        scale = self.calibration["k"]
        median_decision = self.calibration["median_decision"]
        logit = float(np.clip(scale * (median_decision - decision), -30.0, 30.0))
        score = 100.0 / (1.0 + math.exp(-logit))
        return float(np.clip(score, 0.0, 100.0))

    def score(
        self, observations: dict[str, FeatureObservation]
    ) -> tuple[float, list[str]]:
        values: list[float] = []
        warnings: list[str] = []
        for index, key in enumerate(ANOMALY_FEATURE_KEYS):
            observation = observations[key]
            if observation.model_value is None:
                values.append(float(self.reference_vector[index]))
                warnings.append(
                    f"{FEATURE_BY_KEY[key].label} was unavailable and was imputed with the "
                    "training reference for the anomaly model. It was excluded from risk scoring."
                )
            else:
                values.append(float(observation.model_value))
        return self.score_vector(values), warnings

    def contributions(
        self, observations: dict[str, FeatureObservation], observed_score: float
    ) -> list[dict]:
        """Model-ablation contributions.

        Each feature is replaced by the training reference while the rest of the
        observed window is held constant. The anomaly-score change indicates how
        much that feature contributed to the model's novelty score.
        """

        contributions: list[dict] = []
        for index, key in enumerate(ANOMALY_FEATURE_KEYS):
            observation = observations[key]
            if observation.model_value is None:
                contributions.append(
                    {
                        "key": key,
                        "label": observation.label,
                        "available": False,
                        "score_impact": None,
                        "contribution_pct": None,
                    }
                )
                continue
            ablated = np.asarray(
                [
                    float(
                        self.reference_vector[position]
                        if position == index
                        or observations[feature_key].model_value is None
                        else observations[feature_key].model_value
                    )
                    for position, feature_key in enumerate(ANOMALY_FEATURE_KEYS)
                ],
                dtype=float,
            )
            ablated_score = self.score_vector(list(ablated))
            impact = observed_score - ablated_score
            contributions.append(
                {
                    "key": key,
                    "label": observation.label,
                    "available": True,
                    "score_impact": round(impact, 2),
                    "contribution_pct": None,
                }
            )

        positive_total = sum(
            max(0.0, item["score_impact"] or 0.0) for item in contributions
        )
        if positive_total > 0:
            for item in contributions:
                if item["available"] and item["score_impact"] is not None:
                    positive = max(0.0, item["score_impact"])
                    item["contribution_pct"] = round(100.0 * positive / positive_total, 1)
        return contributions
