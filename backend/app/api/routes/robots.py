from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_runtime
from app.core.exceptions import NotFoundError, ValidationAppError
from app.core.time import utcnow
from app.db.models import AnomalyAssessment, Robot
from app.analytics.baselines import BaselineProfile
from app.runtime import AppRuntime
from app.schemas.api import (
    BaselineOut,
    ExplanationListResponse,
    JointLimitOut,
    LatestTelemetryOut,
    RobotDetail,
    RobotHealthResponse,
    RobotListResponse,
    RobotSnapshot,
    TelemetryResponse,
)
from app.services.alerts import active_alert_count_for_robot
from app.services.robots import build_all_robot_snapshots, latest_assessment
from app.services.serializers import explanation_from_assessment, trend_point
from app.services.telemetry import SIGNAL_KEYS, latest_telemetry, query_bucketed_telemetry
from app.domain.constants import JOINT_LIMITS_DEG

router = APIRouter(prefix="/robots", tags=["robots"])


def _get_robot(db: Session, robot_id: str) -> Robot:
    robot = db.get(Robot, robot_id)
    if robot is None:
        raise NotFoundError(f"Robot {robot_id} was not found.")
    return robot


def _baseline_out(baseline: BaselineProfile) -> BaselineOut:
    return BaselineOut(
        temperature_mean_c=baseline.temperature_mean_c,
        vibration_mean_mm_s=baseline.vibration_mean_mm_s,
        current_mean_a=baseline.current_mean_a,
        current_spike_threshold_a=baseline.current_spike_threshold_a,
        latency_mean_ms=baseline.latency_mean_ms,
        tracking_error_mean_deg=baseline.tracking_error_mean_deg,
        configuration_id=baseline.configuration_id,
        tool_id=baseline.tool_id,
        baseline_source=baseline.baseline_source,
        calibrated_at=baseline.calibrated_at,
        calibration_samples=baseline.calibration_samples,
    )


@router.get("", response_model=RobotListResponse)
def list_robots(
    db: Session = Depends(get_db), runtime: AppRuntime = Depends(get_runtime)
) -> RobotListResponse:
    snapshots = build_all_robot_snapshots(db, runtime.settings)
    return RobotListResponse(
        items=snapshots, total=len(snapshots), generated_at=utcnow()
    )


@router.get("/{robot_id}", response_model=RobotDetail)
def get_robot(
    robot_id: str,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> RobotDetail:
    robot = _get_robot(db, robot_id)
    snapshot: RobotSnapshot = next(
        item
        for item in build_all_robot_snapshots(db, runtime.settings)
        if item.robot_id == robot_id
    )
    latest = latest_telemetry(db, robot_id)
    baseline = runtime.analytics.baselines.get(robot_id)
    joint_limits = [
        JointLimitOut(
            joint=f"J{index + 1}",
            min=limits[0],
            max=limits[1],
        )
        for index, limits in enumerate(JOINT_LIMITS_DEG)
    ]
    return RobotDetail(
        **snapshot.model_dump(),
        latest_telemetry=LatestTelemetryOut.model_validate(latest) if latest else None,
        baseline=_baseline_out(baseline) if baseline else None,
        joint_limits=joint_limits,
        joint_limits_note=robot.joint_limits_note,
    )


@router.get("/{robot_id}/telemetry", response_model=TelemetryResponse)
def get_robot_telemetry(
    robot_id: str,
    range_label: Literal["15m", "1h", "24h", "7d"] = Query(default="1h", alias="range"),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    signals: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> TelemetryResponse:
    _get_robot(db, robot_id)
    signal_keys = None
    if signals:
        signal_keys = [item.strip() for item in signals.split(",") if item.strip()]
        unknown = set(signal_keys) - SIGNAL_KEYS
        if unknown:
            raise ValidationAppError(
                f"Unknown telemetry signals: {', '.join(sorted(unknown))}",
                {"allowed": sorted(SIGNAL_KEYS)},
            )
    return query_bucketed_telemetry(
        db,
        robot_id=robot_id,
        range_label=range_label,
        start=start,
        end=end,
        signals=signal_keys,
    )


@router.get("/{robot_id}/health", response_model=RobotHealthResponse)
def get_robot_health(
    robot_id: str,
    hours: int = Query(default=24, ge=1, le=168),
    db: Session = Depends(get_db),
) -> RobotHealthResponse:
    _get_robot(db, robot_id)
    now = utcnow()
    cutoff = now - timedelta(hours=hours)
    assessments = list(
        db.scalars(
            select(AnomalyAssessment)
            .where(
                AnomalyAssessment.robot_id == robot_id,
                AnomalyAssessment.timestamp >= cutoff,
            )
            .order_by(AnomalyAssessment.timestamp.asc())
            .limit(1000)
        ).all()
    )
    latest = latest_assessment(db, robot_id)
    return RobotHealthResponse(
        robot_id=robot_id,
        generated_at=now,
        current=explanation_from_assessment(latest) if latest else None,
        trend=[trend_point(item) for item in assessments],
        active_alerts=active_alert_count_for_robot(db, robot_id),
        assessment_interval_note=(
            "Assessments are generated every configured simulation assessment interval. "
            "Scores are relative indicators, not failure probabilities."
        ),
    )


@router.get("/{robot_id}/explanations", response_model=ExplanationListResponse)
def get_robot_explanations(
    robot_id: str,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ExplanationListResponse:
    _get_robot(db, robot_id)
    total = int(
        db.scalar(
            select(func.count(AnomalyAssessment.id)).where(
                AnomalyAssessment.robot_id == robot_id
            )
        )
        or 0
    )
    assessments = list(
        db.scalars(
            select(AnomalyAssessment)
            .where(AnomalyAssessment.robot_id == robot_id)
            .order_by(AnomalyAssessment.timestamp.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return ExplanationListResponse(
        items=[explanation_from_assessment(item) for item in assessments],
        total=total,
        limit=limit,
        offset=offset,
    )
