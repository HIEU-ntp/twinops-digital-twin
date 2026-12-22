from __future__ import annotations

import logging
from dataclasses import replace
from datetime import datetime

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.baselines import BaselineProfile
from app.analytics.engine import AnalyticsEngine
from app.core.time import utcnow
from app.db.models import TelemetryRecord

logger = logging.getLogger(__name__)


def _robust_center_scale(
    values: list[float],
    *,
    minimum: int,
    fallback_center: float,
    fallback_scale: float,
) -> tuple[float, float] | None:
    if len(values) < minimum:
        return None
    array = np.asarray(values, dtype=float)
    center = float(np.median(array))
    mad = float(np.median(np.abs(array - center)))
    # A floor keeps a near-constant sensor from producing a zero-width baseline.
    scale = max(mad * 1.4826, abs(fallback_scale) * 0.25, 0.05)
    if not np.isfinite(center) or not np.isfinite(scale):
        return None
    return center, scale


def calibrate_baseline_from_rows(
    baseline: BaselineProfile,
    rows: list[TelemetryRecord],
    *,
    now: datetime | None = None,
    minimum_samples: int = 30,
) -> BaselineProfile:
    """Fit a robust field baseline from real telemetry for one robot.

    This is a commissioning baseline, not continuous adaptation. Using the
    median over recent normal history makes the profile insensitive to short
    spikes while still reflecting the actual arm + end-effector configuration.
    Missing physical signals keep their synthetic fallback; they are not set to
    zero.
    """

    temperatures = [float(row.temperature_c) for row in rows if row.temperature_c is not None]
    temperature = _robust_center_scale(
        temperatures,
        minimum=minimum_samples,
        fallback_center=baseline.temperature_mean_c,
        fallback_scale=baseline.temperature_std_c,
    )
    if temperature is None:
        return baseline

    vibrations = [float(row.vibration_mm_s) for row in rows if row.vibration_mm_s is not None]
    vibration = _robust_center_scale(
        vibrations,
        minimum=minimum_samples,
        fallback_center=baseline.vibration_mean_mm_s,
        fallback_scale=baseline.vibration_std_mm_s,
    )
    currents = [float(row.current_a) for row in rows if row.current_a is not None]
    current = _robust_center_scale(
        currents,
        minimum=minimum_samples,
        fallback_center=baseline.current_mean_a,
        fallback_scale=baseline.current_std_a,
    )
    latencies = [float(row.latency_ms) for row in rows if row.latency_ms is not None]
    latency = _robust_center_scale(
        latencies,
        minimum=minimum_samples,
        fallback_center=baseline.latency_mean_ms,
        fallback_scale=baseline.latency_std_ms,
    )
    tracking_errors = [
        float(row.tracking_error_deg)
        for row in rows
        if row.tracking_error_deg is not None
    ]
    tracking = _robust_center_scale(
        tracking_errors,
        minimum=minimum_samples,
        fallback_center=baseline.tracking_error_mean_deg,
        fallback_scale=baseline.tracking_error_std_deg,
    )

    return replace(
        baseline,
        temperature_mean_c=temperature[0],
        temperature_std_c=temperature[1],
        vibration_mean_mm_s=vibration[0] if vibration else baseline.vibration_mean_mm_s,
        vibration_std_mm_s=vibration[1] if vibration else baseline.vibration_std_mm_s,
        current_mean_a=current[0] if current else baseline.current_mean_a,
        current_std_a=current[1] if current else baseline.current_std_a,
        latency_mean_ms=latency[0] if latency else baseline.latency_mean_ms,
        latency_std_ms=latency[1] if latency else baseline.latency_std_ms,
        tracking_error_mean_deg=(
            tracking[0] if tracking else baseline.tracking_error_mean_deg
        ),
        tracking_error_std_deg=(
            tracking[1] if tracking else baseline.tracking_error_std_deg
        ),
        baseline_source="field-calibrated",
        calibrated_at=now or utcnow(),
        calibration_samples=len(temperatures),
    )


def calibrate_baselines_from_db(
    db: Session,
    analytics: AnalyticsEngine,
    *,
    now: datetime | None = None,
    history_limit: int = 500,
    minimum_samples: int = 30,
) -> dict[str, BaselineProfile]:
    """Calibrate external robot baselines from their most recent real samples."""

    calibrated: dict[str, BaselineProfile] = {}
    for robot_id, baseline in list(analytics.baselines.items()):
        rows = list(
            db.scalars(
                select(TelemetryRecord)
                .where(
                    TelemetryRecord.robot_id == robot_id,
                    TelemetryRecord.data_source == "external",
                    TelemetryRecord.temperature_c.is_not(None),
                )
                .order_by(TelemetryRecord.timestamp.desc())
                .limit(history_limit)
            ).all()
        )
        updated = calibrate_baseline_from_rows(
            baseline,
            rows,
            now=now,
            minimum_samples=minimum_samples,
        )
        if updated is baseline:
            continue
        analytics.baselines[robot_id] = updated
        calibrated[robot_id] = updated
        logger.info(
            "Calibrated %s baseline from %s external samples: temp %.2f ± %.2f °C, tool=%s",
            robot_id,
            updated.calibration_samples,
            updated.temperature_mean_c,
            updated.temperature_std_c,
            updated.tool_id,
        )
    return calibrated
