from __future__ import annotations

from datetime import datetime

from app.analytics.features import (
    AGV_FEATURE_DEFINITIONS,
    FEATURE_DEFINITIONS,
    WindowFeatures,
)
from app.analytics.risk import RiskResult
from app.core.time import iso_utc
from app.domain.constants import MODEL_LIMITATIONS

RISK_KEY_BY_FEATURE = {
    "temperature_deviation_c": "temperature",
    "vibration_deviation_mm_s": "vibration",
    "current_spike_rate": "current",
    "tracking_error_mean_deg": "tracking",
    "latency_mean_ms": None,
    "comm_failure_rate": "communication",
    "data_gap_rate": "data_gap",
    "agv_battery_pct": "agv_battery",
    "agv_lidar_failure_rate": "agv_lidar",
    "agv_nav_fault_rate": "agv_nav",
    "agv_classification_low_conf_rate": "agv_classification",
}

RECOMMENDATIONS = {
    "temperature_deviation_c": (
        "Verify the temperature reading and sensor placement, then inspect motor duty "
        "cycle, ambient conditions, and cooling."
    ),
    "vibration_deviation_mm_s": (
        "Inspect joints, gearbox, fasteners, and mounting. Verify the vibration reading "
        "before concluding that a mechanical fault exists."
    ),
    "current_spike_rate": (
        "Inspect joint load, friction, cabling, and the current-estimation source. "
        "Compare the behavior with the normal task cycle."
    ),
    "tracking_error_mean_deg": (
        "Check calibration, backlash, mechanical obstruction, and recent commanded "
        "trajectories. Validate the tracking-error source."
    ),
    "latency_mean_ms": (
        "Check the network link, ROS 2 bridge, and data-acquisition service before "
        "diagnosing the robot itself."
    ),
    "comm_failure_rate": (
        "Check the network link, ROS 2 bridge, and telemetry collector. Communication "
        "failures are reported separately from hardware indicators."
    ),
    "data_gap_rate": (
        "Verify the telemetry pipeline, timestamp discipline, and sampling continuity "
        "before treating missing data as a robot fault."
    ),
    "agv_battery_pct": (
        "Check the myAGV battery charge level, charger contact, and duty cycle. "
        "Dock or charge the mobile base before further autonomous runs."
    ),
    "agv_lidar_failure_rate": (
        "Inspect the myAGV lidar window for dust/obstruction, verify the sensor power "
        "and connector, and recalibrate localization if the scan is intermittent."
    ),
    "agv_nav_fault_rate": (
        "Review myAGV navigation logs for stuck/blocked/error states, clear the path, "
        "and verify wheel odometry and localization before resuming auto mode."
    ),
    "agv_classification_low_conf_rate": (
        "Re-check the vision/classification pipeline and scene lighting; low confidence "
        "may indicate occlusion or a model that needs retraining for the current task."
    ),
    "anomaly_frequency": (
        "Review recent telemetry and repeat the assessment. No single signal dominated "
        "the model score."
    ),
}

RECOMMENDATION_ORDER = (
    "temperature_deviation_c",
    "vibration_deviation_mm_s",
    "current_spike_rate",
    "tracking_error_mean_deg",
    "latency_mean_ms",
    "comm_failure_rate",
    "data_gap_rate",
    "agv_battery_pct",
    "agv_lidar_failure_rate",
    "agv_nav_fault_rate",
    "agv_classification_low_conf_rate",
)


def format_value(value: float | None, unit: str) -> str:
    if value is None:
        return "unavailable"
    if unit == "%":
        return f"{value * 100.0:.1f}%"
    if unit == "°C":
        return f"{value:.1f} °C"
    if unit == "mm/s":
        return f"{value:.2f} mm/s"
    if unit == "ms":
        return f"{value:.0f} ms"
    if unit == "°":
        return f"{value:.2f}°"
    return f"{value:.2f}"


def _feature_signal_phrase(label: str) -> str:
    return label[0].lower() + label[1:] if label else label


def build_explanation(
    *,
    robot_id: str,
    timestamp: datetime,
    anomaly_score: float,
    anomaly_threshold: float,
    risk_result: RiskResult,
    health_score: float,
    features: WindowFeatures,
    anomaly_contributions: list[dict],
    anomaly_frequency: float,
    onset_at: datetime | None,
    data_source: str,
    sample_count: int,
) -> dict:
    risk_by_key = {component["key"]: component for component in risk_result.components}
    anomalies_by_key = {item["key"]: item for item in anomaly_contributions}

    top_features: list[dict] = []
    for definition in (*FEATURE_DEFINITIONS, *AGV_FEATURE_DEFINITIONS):
        if definition.key not in features.observations:
            continue
        observation = features.observations[definition.key]
        # Hide AGV slots on arm-only robots so the UI does not show phantom gaps.
        if definition.key.startswith("agv_") and not observation.available:
            agv_signal_present = any(
                features.observations[key].sample_count > 0
                for key in (
                    "agv_battery_pct",
                    "agv_lidar_failure_rate",
                    "agv_nav_fault_rate",
                    "agv_classification_low_conf_rate",
                )
                if key in features.observations
            )
            if not agv_signal_present:
                continue
        anomaly_item = anomalies_by_key.get(definition.key, {})
        risk_key = RISK_KEY_BY_FEATURE.get(definition.key)
        risk_item = risk_by_key.get(risk_key) if risk_key else None
        rank_value = (anomaly_item.get("contribution_pct") or 0.0) + (
            (risk_item or {}).get("contribution") or 0.0
        )
        top_features.append(
            {
                "key": definition.key,
                "label": definition.label,
                "unit": definition.unit,
                "available": observation.available,
                "observed": observation.observed,
                "reference": observation.reference,
                "anomaly_contribution_pct": anomaly_item.get("contribution_pct"),
                "anomaly_score_impact": anomaly_item.get("score_impact"),
                "risk_contribution": (risk_item or {}).get("contribution"),
                "risk_severity_pct": (risk_item or {}).get("severity_pct"),
                "rank": round(rank_value, 2),
            }
        )
    top_features.sort(key=lambda item: (item["available"], item["rank"]), reverse=True)

    positive_anomaly = [
        item
        for item in top_features
        if item["available"]
        and (item["anomaly_contribution_pct"] or 0) > 0
        and (item["anomaly_score_impact"] or 0) > 0
    ]
    positive_anomaly.sort(
        key=lambda item: item["anomaly_contribution_pct"] or 0.0, reverse=True
    )

    risk_components = sorted(
        [component for component in risk_result.components if component["available"]],
        key=lambda component: component["contribution"] or 0.0,
        reverse=True,
    )
    positive_risk = [
        component for component in risk_components if (component["contribution"] or 0) > 0
    ]

    simulated_prefix = "simulated " if data_source == "simulated" else ""
    anomaly_above_threshold = anomaly_score >= anomaly_threshold
    risk_elevated = risk_result.category in {"Medium", "High"}

    if anomaly_above_threshold:
        detected = (
            f"Elevated anomaly score: {anomaly_score:.1f}/100, above the configured "
            f"threshold of {anomaly_threshold:.0f}."
        )
    elif risk_elevated:
        detected = (
            f"No above-threshold anomaly score at this assessment ({anomaly_score:.1f}/100, "
            f"threshold {anomaly_threshold:.0f}), but maintenance risk is "
            f"{risk_result.category.lower()} ({risk_result.score:.1f}/100)."
        )
    else:
        detected = (
            f"No significant anomaly detected. Anomaly score {anomaly_score:.1f}/100 vs "
            f"threshold {anomaly_threshold:.0f}; maintenance risk {risk_result.score:.1f}/100 "
            f"({risk_result.category})."
        )

    if onset_at is not None:
        onset_text = (
            f"Sustained elevated behavior was first detected in the last 24 hours at "
            f"{iso_utc(onset_at)} UTC. This is the earliest stored assessment above a "
            "threshold, not the exact physical start of a fault."
        )
    else:
        onset_text = (
            "No sustained above-threshold behavior was found in the stored 24-hour "
            "assessment window."
        )

    narrative_parts: list[str] = [detected]
    top_contribution = positive_anomaly[0]["anomaly_contribution_pct"] if positive_anomaly else 0.0
    if positive_anomaly and (anomaly_above_threshold or risk_elevated or top_contribution >= 40):
        driver = positive_anomaly[0]
        narrative_parts.append(
            f"The largest estimated model contribution comes from {simulated_prefix}"
            f"{_feature_signal_phrase(driver['label'])}: observed "
            f"{format_value(driver['observed'], driver['unit'])} versus baseline "
            f"{format_value(driver['reference'], driver['unit'])} "
            f"({driver['anomaly_contribution_pct']:.1f}% of positive anomaly contribution, "
            f"{driver['anomaly_score_impact']:.1f} score points)."
        )
        if len(positive_anomaly) > 1:
            second = positive_anomaly[1]
            narrative_parts.append(
                f"{second['label']} was the next contributor "
                f"({second['anomaly_contribution_pct']:.1f}%)."
            )
    elif anomaly_score > 50.0:
        narrative_parts.append(
            "No single feature dominated the anomaly score above a meaningful level. "
            "This can happen with sparse data or with several small deviations acting together."
        )
    else:
        narrative_parts.append(
            "Feature values are close to the synthetic reference distribution; no dominant "
            "anomaly driver was identified. Small contributions reflect ordinary variation."
        )

    if positive_risk:
        risk_parts = []
        for component in positive_risk[:3]:
            risk_parts.append(
                f"{component['label']} ({component['contribution']:.1f} points)"
            )
        narrative_parts.append(
            f"Maintenance risk is {risk_result.score:.1f}/100 ({risk_result.category}). "
            f"Largest available risk components: {', '.join(risk_parts)}."
        )
    else:
        narrative_parts.append(
            f"Maintenance risk is {risk_result.score:.1f}/100 ({risk_result.category}); "
            "no positive risk components were recorded."
        )

    communication_severity = (risk_by_key.get("communication") or {}).get("severity_pct") or 0
    if communication_severity >= 20:
        narrative_parts.append(
            "Communication failures are reported separately because they can originate in "
            "the network or data pipeline rather than in the robot."
        )

    narrative_parts.append(
        "Feature contributions explain changes in the model output and do not establish "
        "cause and effect."
    )

    recommendations: list[str] = []
    for key in RECOMMENDATION_ORDER:
        if key not in features.observations:
            continue
        observation = features.observations[key]
        matching = anomalies_by_key.get(key, {})
        risk_key = RISK_KEY_BY_FEATURE.get(key)
        risk_item = risk_by_key.get(risk_key) if risk_key else None
        anomaly_hot = (matching.get("contribution_pct") or 0) >= 15 and (
            matching.get("score_impact") or 0
        ) > 0
        risk_hot = ((risk_item or {}).get("contribution") or 0) >= 8
        if observation.available and (anomaly_hot or risk_hot):
            recommendations.append(RECOMMENDATIONS[key])
    if anomaly_frequency >= 0.5:
        recommendations.append(RECOMMENDATIONS["anomaly_frequency"])
    if risk_result.category == "High":
        recommendations.insert(
            0,
            "Schedule a maintenance inspection and review this explanation with the robot "
            "operator. This is a risk-prioritization recommendation, not a failure prediction.",
        )
    elif risk_result.category == "Medium":
        recommendations.insert(
            0,
            "Plan an inspection if the elevated indicators persist across several assessments.",
        )
    if not recommendations:
        recommendations.append(
            "No specific inspection is indicated by this assessment. Continue routine "
            "monitoring and validate sensor data quality."
        )

    warnings: list[str] = []
    if data_source == "simulated":
        warnings.append(
            "All values are simulated. They are not measurements from physical myCobot hardware."
        )
    for warning in [*features.warnings, *risk_result.warnings]:
        if warning not in warnings:
            warnings.append(warning)
    if sample_count < 5:
        warnings.append("Fewer than five samples were used; treat the score as low confidence.")

    return {
        "robot_id": robot_id,
        "assessment_timestamp": timestamp,
        "anomaly_score": round(anomaly_score, 1),
        "anomaly_threshold": anomaly_threshold,
        "maintenance_risk_score": risk_result.score,
        "risk_category": risk_result.category,
        "health_score": health_score,
        "detected": detected,
        "onset_at": onset_at,
        "onset_text": onset_text,
        "top_features": top_features,
        "anomaly_contributions": anomaly_contributions,
        "risk_components": risk_result.components,
        "narrative": " ".join(narrative_parts),
        "recommended_inspection": recommendations,
        "data_warnings": warnings,
        "model_notes": list(MODEL_LIMITATIONS),
        "data_source": data_source,
        "anomaly_frequency": round(anomaly_frequency, 3),
        "window_start": features.window_start,
        "window_end": features.window_end,
        "sample_count": sample_count,
    }
