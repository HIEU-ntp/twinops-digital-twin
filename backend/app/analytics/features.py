from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from statistics import median

import numpy as np

from app.analytics.baselines import BaselineProfile
from app.db.models import TelemetryRecord


@dataclass(frozen=True)
class FeatureDefinition:
    key: str
    label: str
    unit: str
    description: str
    reference_kind: str = "baseline"


FEATURE_DEFINITIONS: tuple[FeatureDefinition, ...] = (
    FeatureDefinition(
        "temperature_deviation_c",
        "Temperature deviation",
        "°C",
        "Positive window mean temperature above the learned baseline; lower temperatures are not treated as degradation.",
    ),
    FeatureDefinition(
        "vibration_deviation_mm_s",
        "Vibration deviation",
        "mm/s",
        "Window mean vibration minus the synthetic baseline mean.",
    ),
    FeatureDefinition(
        "current_spike_rate",
        "Current spike rate",
        "%",
        "Fraction of samples above the synthetic baseline current spike threshold.",
    ),
    FeatureDefinition(
        "tracking_error_mean_deg",
        "Joint tracking error",
        "°",
        "Mean absolute joint tracking error over the analysis window.",
    ),
    FeatureDefinition(
        "latency_mean_ms",
        "Communication latency",
        "ms",
        "Mean simulated communication latency.",
    ),
    FeatureDefinition(
        "comm_failure_rate",
        "Connection failure rate",
        "%",
        "Fraction of window samples with connection_ok = false.",
    ),
    FeatureDefinition(
        "data_gap_rate",
        "Estimated data gap",
        "%",
        "Estimated fraction of expected samples that are missing from the window.",
    ),
)

FEATURE_BY_KEY = {definition.key: definition for definition in FEATURE_DEFINITIONS}
FEATURE_KEYS: tuple[str, ...] = tuple(definition.key for definition in FEATURE_DEFINITIONS)
# Data gaps describe acquisition quality, not physical robot novelty. They remain
# a transparent maintenance-risk component but are excluded from the anomaly
# model so a constant training feature cannot create an unvalidated score input.
ANOMALY_FEATURE_KEYS: tuple[str, ...] = tuple(
    key for key in FEATURE_KEYS if key != "data_gap_rate"
)

# Mobile-base (myAGV) signals — risk/XAI only, never fed to the arm IsolationForest.
AGV_FEATURE_DEFINITIONS: tuple[FeatureDefinition, ...] = (
    FeatureDefinition(
        "agv_battery_pct",
        "AGV battery level",
        "%",
        "Minimum battery percentage in the window; low charge raises mobile-base risk.",
    ),
    FeatureDefinition(
        "agv_lidar_failure_rate",
        "Lidar failure rate",
        "%",
        "Fraction of AGV samples with lidar_ok = false.",
    ),
    FeatureDefinition(
        "agv_nav_fault_rate",
        "Navigation fault rate",
        "%",
        "Fraction of AGV samples in a fault/stuck navigation state.",
    ),
    FeatureDefinition(
        "agv_classification_low_conf_rate",
        "Low classification confidence",
        "%",
        "Fraction of classified AGV samples below 0.5 confidence.",
    ),
)
AGV_FEATURE_BY_KEY = {definition.key: definition for definition in AGV_FEATURE_DEFINITIONS}
AGV_FEATURE_KEYS: tuple[str, ...] = tuple(definition.key for definition in AGV_FEATURE_DEFINITIONS)

# nav_state values treated as mobile-base faults (not routine modes).
AGV_NAV_FAULT_STATES: frozenset[str] = frozenset(
    {
        "error",
        "fault",
        "failed",
        "stuck",
        "blocked",
        "emergency",
        "aborted",
        "estop",
    }
)


@dataclass
class FeatureObservation:
    key: str
    label: str
    unit: str
    model_value: float | None
    observed: float | None
    reference: float | None
    available: bool
    sample_count: int = 0
    reason: str | None = None

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "unit": self.unit,
            "value": self.model_value,
            "observed": self.observed,
            "reference": self.reference,
            "available": self.available,
            "sample_count": self.sample_count,
            "reason": self.reason,
        }


@dataclass
class WindowFeatures:
    observations: dict[str, FeatureObservation]
    sample_count: int
    window_start: datetime | None
    window_end: datetime | None
    warnings: list[str] = field(default_factory=list)

    @property
    def model_vector(self) -> list[float | None]:
        return [self.observations[key].model_value for key in FEATURE_KEYS]

    @property
    def availability(self) -> dict[str, bool]:
        return {key: obs.available for key, obs in self.observations.items()}

    def value(self, key: str) -> float | None:
        return self.observations[key].model_value

    def observed(self, key: str) -> float | None:
        return self.observations[key].observed


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(np.mean(values))


def _numeric(values: list[float | None]) -> list[float]:
    return [float(value) for value in values if value is not None]


def _available(values: list[float], total_rows: int, minimum: int = 2) -> bool:
    return len(values) >= minimum and len(values) >= max(1, int(0.5 * total_rows))


def _gap_rate(timestamps: list[datetime], sample_count: int) -> tuple[float, str | None]:
    """Estimate missing records without assuming a single sampling cadence.

    The window is split into time segments. Each sufficiently populated segment
    supplies its own nominal cadence, so a change from historical 60s samples to
    recent 5s samples is not mistaken for missing data.
    """

    if len(timestamps) < 3:
        return 0.0, "Too few samples to estimate data continuity."
    ordered = sorted(timestamps)
    start = ordered[0]
    end = ordered[-1]
    total_seconds = (end - start).total_seconds()
    if total_seconds <= 0:
        return 0.0, None
    segment_count = 6
    expected_intervals = 0.0
    informative = False
    for index in range(segment_count):
        lower = start + (end - start) * (index / segment_count)
        upper = start + (end - start) * ((index + 1) / segment_count)
        segment = [
            stamp
            for stamp in ordered
            if stamp >= lower and (stamp < upper or (index == segment_count - 1 and stamp <= upper))
        ]
        if len(segment) < 3:
            continue
        deltas = [
            (segment[position + 1] - segment[position]).total_seconds()
            for position in range(len(segment) - 1)
            if (segment[position + 1] - segment[position]).total_seconds() > 0
        ]
        if not deltas:
            continue
        nominal_interval = median(deltas)
        if nominal_interval <= 0:
            continue
        expected_intervals += (upper - lower).total_seconds() / nominal_interval
        informative = True
    if not informative or expected_intervals <= 0:
        return 0.0, None
    actual_intervals = max(0, sample_count - 1)
    rate = float(np.clip((expected_intervals - actual_intervals) / expected_intervals, 0.0, 1.0))
    return rate, None


def _extract_agv_features(
    observations: dict[str, FeatureObservation],
    rows: list,
    warnings: list[str],
) -> None:
    """Optional myAGV signals. Missing AGV data → unavailable, not zero."""

    batteries: list[float] = []
    charging_flags: list[bool] = []
    lidar_flags: list[bool] = []
    nav_states: list[str] = []
    confidences: list[float] = []
    for row in rows:
        battery = getattr(row, "battery_pct", None)
        if battery is not None:
            batteries.append(float(battery))
        charging = getattr(row, "charging", None)
        if charging is not None:
            charging_flags.append(bool(charging))
        lidar = getattr(row, "lidar_ok", None)
        if lidar is not None:
            lidar_flags.append(bool(lidar))
        nav = getattr(row, "nav_state", None)
        if nav:
            nav_states.append(str(nav).lower())
        label = getattr(row, "classification_label", None)
        confidence = getattr(row, "classification_confidence", None)
        if label and confidence is not None:
            confidences.append(float(confidence))

    total = len(rows)
    battery_min = min(batteries) / 100.0 if batteries else None
    battery_charging = (
        (sum(1 for flag in charging_flags if flag) / len(charging_flags))
        if charging_flags
        else 0.0
    )
    # One-sided deficit below a 25% comfort floor (mirrors temperature handling).
    battery_deficit = (
        max(0.0, 0.25 - battery_min) if battery_min is not None else None
    )
    battery_available = len(batteries) >= 2 and len(batteries) >= max(1, int(0.5 * total))
    observations["agv_battery_pct"] = FeatureObservation(
        key="agv_battery_pct",
        label=AGV_FEATURE_BY_KEY["agv_battery_pct"].label,
        unit="%",
        model_value=battery_deficit if battery_available else None,
        observed=battery_min if battery_available else None,
        reference=0.25,
        available=battery_available,
        sample_count=len(batteries),
        reason=(
            None
            if battery_available
            else "AGV battery signal missing or sparse."
        ),
    )
    if battery_available and battery_charging >= 0.5:
        # Not stored as a separate feature; risk layer reads charging via note.
        observations["agv_battery_pct"].reason = (
            "Battery mostly charging in this window; low-charge risk is reduced."
        )

    lidar_failure_rate = (
        float(np.mean([1.0 if not flag else 0.0 for flag in lidar_flags]))
        if len(lidar_flags) >= 2
        else None
    )
    lidar_available = lidar_failure_rate is not None
    observations["agv_lidar_failure_rate"] = FeatureObservation(
        key="agv_lidar_failure_rate",
        label=AGV_FEATURE_BY_KEY["agv_lidar_failure_rate"].label,
        unit="%",
        model_value=lidar_failure_rate if lidar_available else None,
        observed=lidar_failure_rate if lidar_available else None,
        reference=0.0,
        available=lidar_available,
        sample_count=len(lidar_flags),
        reason=None if lidar_available else "AGV lidar status missing or sparse.",
    )

    nav_fault_rate = (
        float(np.mean([1.0 if state in AGV_NAV_FAULT_STATES else 0.0 for state in nav_states]))
        if len(nav_states) >= 2
        else None
    )
    nav_available = nav_fault_rate is not None
    observations["agv_nav_fault_rate"] = FeatureObservation(
        key="agv_nav_fault_rate",
        label=AGV_FEATURE_BY_KEY["agv_nav_fault_rate"].label,
        unit="%",
        model_value=nav_fault_rate if nav_available else None,
        observed=nav_fault_rate if nav_available else None,
        reference=0.0,
        available=nav_available,
        sample_count=len(nav_states),
        reason=None if nav_available else "AGV navigation state missing or sparse.",
    )

    low_conf_rate = (
        float(np.mean([1.0 if value < 0.5 else 0.0 for value in confidences]))
        if len(confidences) >= 2
        else None
    )
    # Only meaningful when classification labels are present.
    class_available = low_conf_rate is not None
    observations["agv_classification_low_conf_rate"] = FeatureObservation(
        key="agv_classification_low_conf_rate",
        label=AGV_FEATURE_BY_KEY["agv_classification_low_conf_rate"].label,
        unit="%",
        model_value=low_conf_rate if class_available else None,
        observed=low_conf_rate if class_available else None,
        reference=0.0,
        available=class_available,
        sample_count=len(confidences),
        reason=(
            None
            if class_available
            else "AGV classification labels/confidence missing or sparse."
        ),
    )

    for key in AGV_FEATURE_KEYS:
        observation = observations[key]
        if not observation.available and observation.reason and observation.reason not in warnings:
            # Only surface AGV gaps when the robot actually streams AGV rows.
            if batteries or lidar_flags or nav_states or confidences:
                warnings.append(observation.reason)


def extract_window_features(
    rows: list[TelemetryRecord],
    baseline: BaselineProfile,
    expected_interval_seconds: float | None = None,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
    agv_rows: list | None = None,
) -> WindowFeatures:
    observations: dict[str, FeatureObservation] = {}
    warnings: list[str] = []
    sample_count = len(rows)

    temperatures = _numeric([row.temperature_c for row in rows])
    vibrations = _numeric([row.vibration_mm_s for row in rows])
    currents = _numeric([row.current_a for row in rows])
    tracking_errors = _numeric([row.tracking_error_deg for row in rows])
    latencies = _numeric([row.latency_ms for row in rows])
    timestamps = [row.timestamp for row in rows]

    temp_available = _available(temperatures, sample_count)
    temp_observed = _mean(temperatures) if temp_available else None
    observations["temperature_deviation_c"] = FeatureObservation(
        key="temperature_deviation_c",
        label=FEATURE_BY_KEY["temperature_deviation_c"].label,
        unit="°C",
        model_value=(
            max(0.0, temp_observed - baseline.temperature_mean_c)
            if temp_observed is not None
            else None
        ),
        observed=temp_observed,
        reference=baseline.temperature_mean_c,
        available=temp_available,
        sample_count=len(temperatures),
        reason=None if temp_available else "Temperature signal missing or sparse.",
    )

    vibration_available = _available(vibrations, sample_count)
    vibration_observed = _mean(vibrations) if vibration_available else None
    observations["vibration_deviation_mm_s"] = FeatureObservation(
        key="vibration_deviation_mm_s",
        label=FEATURE_BY_KEY["vibration_deviation_mm_s"].label,
        unit="mm/s",
        model_value=(
            vibration_observed - baseline.vibration_mean_mm_s
            if vibration_observed is not None
            else None
        ),
        observed=vibration_observed,
        reference=baseline.vibration_mean_mm_s,
        available=vibration_available,
        sample_count=len(vibrations),
        reason=None if vibration_available else "Vibration signal missing or sparse.",
    )

    current_available = _available(currents, sample_count, minimum=3)
    spike_rate = None
    if current_available:
        spike_rate = float(
            np.mean([value > baseline.current_spike_threshold_a for value in currents])
        )
    observations["current_spike_rate"] = FeatureObservation(
        key="current_spike_rate",
        label=FEATURE_BY_KEY["current_spike_rate"].label,
        unit="%",
        model_value=spike_rate,
        observed=spike_rate,
        reference=0.0,
        available=current_available,
        sample_count=len(currents),
        reason=None if current_available else "Current signal missing or sparse.",
    )

    tracking_available = _available(tracking_errors, sample_count)
    tracking_observed = _mean(tracking_errors) if tracking_available else None
    observations["tracking_error_mean_deg"] = FeatureObservation(
        key="tracking_error_mean_deg",
        label=FEATURE_BY_KEY["tracking_error_mean_deg"].label,
        unit="°",
        model_value=tracking_observed,
        observed=tracking_observed,
        reference=baseline.tracking_error_mean_deg,
        available=tracking_available,
        sample_count=len(tracking_errors),
        reason=None if tracking_available else "Tracking-error signal missing or sparse.",
    )

    latency_available = _available(latencies, sample_count)
    latency_observed = _mean(latencies) if latency_available else None
    observations["latency_mean_ms"] = FeatureObservation(
        key="latency_mean_ms",
        label=FEATURE_BY_KEY["latency_mean_ms"].label,
        unit="ms",
        model_value=latency_observed,
        observed=latency_observed,
        reference=baseline.latency_mean_ms,
        available=latency_available,
        sample_count=len(latencies),
        reason=None if latency_available else "Latency signal missing or sparse.",
    )

    if sample_count >= 2:
        comm_rate = float(np.mean([not row.connection_ok for row in rows]))
        comm_available = True
    else:
        comm_rate = None
        comm_available = False
    observations["comm_failure_rate"] = FeatureObservation(
        key="comm_failure_rate",
        label=FEATURE_BY_KEY["comm_failure_rate"].label,
        unit="%",
        model_value=comm_rate,
        observed=comm_rate,
        reference=0.0,
        available=comm_available,
        sample_count=sample_count,
        reason=None if comm_available else "Not enough samples for a connection assessment.",
    )

    if (
        expected_interval_seconds is not None
        and expected_interval_seconds > 0
        and window_start is not None
        and window_end is not None
    ):
        span = (window_end - window_start).total_seconds()
        expected_samples = max(2.0, span / expected_interval_seconds + 1.0)
        gap_rate = float(np.clip(1.0 - sample_count / expected_samples, 0.0, 1.0))
        gap_reason = None
    else:
        gap_rate, gap_reason = _gap_rate(timestamps, sample_count)
    gap_available = sample_count >= 2
    observations["data_gap_rate"] = FeatureObservation(
        key="data_gap_rate",
        label=FEATURE_BY_KEY["data_gap_rate"].label,
        unit="%",
        model_value=gap_rate if gap_available else None,
        observed=gap_rate if gap_available else None,
        reference=0.0,
        available=gap_available,
        sample_count=sample_count,
        reason=None if gap_available else gap_reason,
    )

    # AGV features use a separate row set when dual-Pi streams arm/agv apart;
    # mock composite rows carry both on the same records.
    _extract_agv_features(observations, agv_rows if agv_rows is not None else rows, warnings)

    agv_any_signal = any(
        getattr(row, field, None) is not None
        for row in (agv_rows if agv_rows is not None else rows)
        for field in (
            "battery_pct",
            "lidar_ok",
            "nav_state",
            "classification_label",
        )
    )
    for observation in observations.values():
        if not observation.available and observation.reason:
            if observation.key.startswith("agv_") and not agv_any_signal:
                continue
            if observation.reason not in warnings:
                warnings.append(observation.reason)
    if sample_count < 5:
        warnings.append("Analysis window is sparse; scores have reduced confidence.")

    return WindowFeatures(
        observations=observations,
        sample_count=sample_count,
        window_start=min(timestamps) if timestamps else None,
        window_end=max(timestamps) if timestamps else None,
        warnings=warnings,
    )
