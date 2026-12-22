from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.analytics.baselines import BaselineProfile
from app.analytics.features import WindowFeatures

WEIGHT_ANOMALY_FREQUENCY = 0.30
WEIGHT_TEMPERATURE = 0.15
WEIGHT_VIBRATION = 0.15
WEIGHT_CURRENT = 0.12
WEIGHT_TRACKING = 0.11
WEIGHT_COMMUNICATION = 0.10
WEIGHT_DATA_GAP = 0.07
# Mobile-base components (only when AGV signals are present; renormalized with arm weights).
WEIGHT_AGV_BATTERY = 0.14
WEIGHT_AGV_LIDAR = 0.07
WEIGHT_AGV_NAV = 0.11
WEIGHT_AGV_CLASSIFICATION = 0.05


@dataclass
class RiskResult:
    score: float
    category: str
    components: list[dict]
    warnings: list[str]
    available_weight: float


def _clip(value: float, maximum: float) -> float:
    return float(np.clip(max(0.0, value) / maximum, 0.0, 1.0))


def _component(
    *,
    key: str,
    label: str,
    weight: float,
    severity: float,
    available: bool,
    observed: float | None,
    reference: float | None,
    unit: str,
    note: str | None = None,
) -> dict:
    return {
        "key": key,
        "label": label,
        "weight": weight,
        "severity_pct": round(severity * 100.0, 1) if available else None,
        "observed": observed,
        "reference": reference,
        "unit": unit,
        "available": available,
        "note": note,
    }


def compute_risk(
    *,
    features: WindowFeatures,
    baseline: BaselineProfile,
    anomaly_frequency: float,
    anomaly_assessments_available: bool,
    medium_threshold: float,
    high_threshold: float,
) -> RiskResult:
    """Transparent weighted risk score with availability-aware renormalization.

    Missing signals are never treated as zero. Unavailable components are
    removed and the remaining weights are renormalized to 100%.
    """

    warnings: list[str] = []
    observations = features.observations

    temp = observations["temperature_deviation_c"]
    temp_severity = (
        _clip(temp.model_value or 0.0, 12.0) if temp.available else 0.0
    )

    vibration = observations["vibration_deviation_mm_s"]
    vib_severity = (
        _clip(vibration.model_value or 0.0, 3.5) if vibration.available else 0.0
    )

    current = observations["current_spike_rate"]
    current_severity = _clip(current.model_value or 0.0, 0.20) if current.available else 0.0

    tracking = observations["tracking_error_mean_deg"]
    tracking_deviation = (
        (tracking.observed or 0.0) - baseline.tracking_error_mean_deg
        if tracking.available
        else 0.0
    )
    tracking_severity = _clip(tracking_deviation, 1.2)

    comm = observations["comm_failure_rate"]
    comm_severity = _clip(comm.model_value or 0.0, 0.18) if comm.available else 0.0

    gap = observations["data_gap_rate"]
    gap_severity = _clip(gap.model_value or 0.0, 0.25) if gap.available else 0.0

    anomaly_frequency_severity = (
        _clip(anomaly_frequency, 0.50) if anomaly_assessments_available else 0.0
    )

    components = [
        _component(
            key="anomaly_frequency",
            label="Anomaly frequency (24h)",
            weight=WEIGHT_ANOMALY_FREQUENCY,
            severity=anomaly_frequency_severity,
            available=anomaly_assessments_available,
            observed=anomaly_frequency if anomaly_assessments_available else None,
            reference=0.0,
            unit="%",
            note="Share of recent assessments at or above the anomaly threshold.",
        ),
        _component(
            key="temperature",
            label="Temperature deviation",
            weight=WEIGHT_TEMPERATURE,
            severity=temp_severity,
            available=temp.available,
            observed=temp.observed,
            reference=temp.reference,
            unit="°C",
            note="Persistent positive deviation from the synthetic baseline.",
        ),
        _component(
            key="vibration",
            label="Vibration deviation",
            weight=WEIGHT_VIBRATION,
            severity=vib_severity,
            available=vibration.available,
            observed=vibration.observed,
            reference=vibration.reference,
            unit="mm/s",
            note="Positive deviation from the synthetic baseline.",
        ),
        _component(
            key="current",
            label="Current spike rate",
            weight=WEIGHT_CURRENT,
            severity=current_severity,
            available=current.available,
            observed=current.observed,
            reference=current.reference,
            unit="%",
            note="Fraction of samples above the baseline current-spike threshold.",
        ),
        _component(
            key="tracking",
            label="Joint tracking error",
            weight=WEIGHT_TRACKING,
            severity=tracking_severity,
            available=tracking.available,
            observed=tracking.observed,
            reference=tracking.reference,
            unit="°",
            note="Positive deviation of mean tracking error from baseline.",
        ),
        _component(
            key="communication",
            label="Communication failures",
            weight=WEIGHT_COMMUNICATION,
            severity=comm_severity,
            available=comm.available,
            observed=comm.observed,
            reference=comm.reference,
            unit="%",
            note="Reported separately because it may indicate data-pipeline rather than robot health.",
        ),
        _component(
            key="data_gap",
            label="Data gaps",
            weight=WEIGHT_DATA_GAP,
            severity=gap_severity,
            available=gap.available,
            observed=gap.observed,
            reference=gap.reference,
            unit="%",
            note="Estimated missing records in the analysis window.",
        ),
    ]

    # myAGV signals — only for composite/AGV telemetry; arm-only robots skip entirely.
    agv_battery = observations.get("agv_battery_pct")
    agv_lidar = observations.get("agv_lidar_failure_rate")
    agv_nav = observations.get("agv_nav_fault_rate")
    agv_class = observations.get("agv_classification_low_conf_rate")
    agv_present = any(
        item is not None and item.available
        for item in (agv_battery, agv_lidar, agv_nav, agv_class)
    )
    if agv_present and agv_battery is not None and agv_battery.available:
        # model_value = deficit below 25% (fraction); mostly charging softens severity.
        battery_severity = _clip(agv_battery.model_value or 0.0, 0.25)
        if "mostly charging" in (agv_battery.reason or ""):
            battery_severity *= 0.25
    else:
        battery_severity = 0.0
    lidar_severity = (
        _clip(agv_lidar.model_value or 0.0, 0.20)
        if agv_lidar is not None and agv_lidar.available
        else 0.0
    )
    nav_severity = (
        _clip(agv_nav.model_value or 0.0, 0.25)
        if agv_nav is not None and agv_nav.available
        else 0.0
    )
    class_severity = (
        _clip(agv_class.model_value or 0.0, 0.30)
        if agv_class is not None and agv_class.available
        else 0.0
    )

    if agv_present:
        components.extend(
            [
                _component(
                    key="agv_battery",
                    label="AGV battery",
                    weight=WEIGHT_AGV_BATTERY,
                    severity=battery_severity,
                    available=agv_battery is not None and agv_battery.available,
                    observed=agv_battery.observed if agv_battery else None,
                    reference=agv_battery.reference if agv_battery else None,
                    unit="%",
                    note="Minimum window battery vs a 25% comfort floor; reduced while charging.",
                ),
                _component(
                    key="agv_lidar",
                    label="AGV lidar failures",
                    weight=WEIGHT_AGV_LIDAR,
                    severity=lidar_severity,
                    available=agv_lidar is not None and agv_lidar.available,
                    observed=agv_lidar.observed if agv_lidar else None,
                    reference=0.0,
                    unit="%",
                    note="Share of AGV samples with lidar_ok = false.",
                ),
                _component(
                    key="agv_nav",
                    label="AGV navigation faults",
                    weight=WEIGHT_AGV_NAV,
                    severity=nav_severity,
                    available=agv_nav is not None and agv_nav.available,
                    observed=agv_nav.observed if agv_nav else None,
                    reference=0.0,
                    unit="%",
                    note="Share of samples in error/stuck/blocked navigation states.",
                ),
                _component(
                    key="agv_classification",
                    label="AGV low classification confidence",
                    weight=WEIGHT_AGV_CLASSIFICATION,
                    severity=class_severity,
                    available=agv_class is not None and agv_class.available,
                    observed=agv_class.observed if agv_class else None,
                    reference=0.0,
                    unit="%",
                    note="Share of classified samples below 0.5 confidence.",
                ),
            ]
        )

    available = [component for component in components if component["available"]]
    available_weight = sum(component["weight"] for component in available)
    score = 0.0
    if available_weight > 0:
        for component in components:
            if not component["available"]:
                component["contribution"] = None
                component["weight_pct"] = None
                warnings.append(f"{component['label']} unavailable; excluded from risk score.")
                continue
            normalized_weight = component["weight"] / available_weight
            points = component["severity_pct"] / 100.0 * normalized_weight * 100.0
            component["contribution"] = round(points, 1)
            component["weight_pct"] = round(normalized_weight * 100.0, 1)
            score += points
    else:
        for component in components:
            component["contribution"] = None
            component["weight_pct"] = None
        warnings.append("No risk components were available for this window.")

    score = float(np.clip(score, 0.0, 100.0))
    if available_weight == 0:
        category = "Unknown"
    elif score >= high_threshold:
        category = "High"
    elif score >= medium_threshold:
        category = "Medium"
    else:
        category = "Low"

    return RiskResult(
        score=round(score, 1),
        category=category,
        components=components,
        warnings=warnings,
        available_weight=available_weight,
    )


def finalize_health(
    *, risk_score: float, anomaly_score: float, data_gap_rate: float, comm_failure_rate: float
) -> float:
    penalty = 8.0 * data_gap_rate + 6.0 * max(0.0, comm_failure_rate - 0.10)
    health = 100.0 - 0.45 * risk_score - 0.35 * anomaly_score - penalty
    return round(float(np.clip(health, 0.0, 100.0)), 1)


def risk_contributions_from_components(components: list[dict]) -> list[dict]:
    return [
        {
            "key": component["key"],
            "label": component["label"],
            "available": component["available"],
            "contribution": component["contribution"],
            "severity_pct": component["severity_pct"],
            "observed": component["observed"],
            "reference": component["reference"],
            "unit": component["unit"],
        }
        for component in components
    ]


