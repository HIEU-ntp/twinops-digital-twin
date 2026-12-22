from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.time import utcnow
from app.db.models import AnomalyAssessment, Robot
from app.domain.constants import ROBOT_BY_ID
from app.schemas.api import RobotSnapshot
from app.services.alerts import active_alert_counts
from app.services.telemetry import latest_telemetry


def list_robots(db: Session) -> list[Robot]:
    return list(db.scalars(select(Robot).order_by(Robot.id)).all())


def latest_assessment(db: Session, robot_id: str) -> AnomalyAssessment | None:
    return db.scalar(
        select(AnomalyAssessment)
        .where(AnomalyAssessment.robot_id == robot_id)
        .order_by(AnomalyAssessment.timestamp.desc())
        .limit(1)
    )


def _stale_after(settings: Settings) -> timedelta:
    if settings.telemetry_provider == "mock":
        return timedelta(seconds=max(30.0, settings.sim_interval_seconds * 6))
    return timedelta(minutes=5)


def build_robot_snapshot(
    db: Session,
    robot: Robot,
    settings: Settings,
    alert_or_counts: int | dict[str, int] | None = None,
) -> RobotSnapshot:
    now = utcnow()
    latest = latest_telemetry(db, robot.id)
    assessment = latest_assessment(db, robot.id)
    if isinstance(alert_or_counts, dict):
        active_alerts = alert_or_counts.get(robot.id, 0)
    elif isinstance(alert_or_counts, int):
        active_alerts = alert_or_counts
    else:
        from app.services.alerts import active_alert_count_for_robot

        active_alerts = active_alert_count_for_robot(db, robot.id)

    recent = latest is not None and (now - latest.timestamp) <= _stale_after(settings)
    online = bool(recent and latest and latest.connection_ok)
    if not recent:
        status = "Offline"
    elif latest is not None and not latest.connection_ok:
        status = "Degraded"
    elif active_alerts > 0 or (assessment and assessment.risk_category in {"Medium", "High"}):
        status = "Degraded"
    else:
        status = "Online"

    definition = ROBOT_BY_ID.get(robot.id)
    return RobotSnapshot(
        robot_id=robot.id,
        name=robot.name,
        model=robot.model,
        dof=robot.dof,
        profile=robot.profile,
        platform=definition.platform if definition else "arm",
        scenario_key=robot.scenario_key,
        scenario_description=robot.scenario_description,
        online=online,
        status=status,
        mode=latest.mode if latest else None,
        task=latest.task if latest else None,
        health_score=assessment.health_score if assessment else None,
        anomaly_score=assessment.anomaly_score if assessment else None,
        anomaly_threshold=assessment.anomaly_threshold if assessment else None,
        maintenance_risk_score=assessment.maintenance_risk_score if assessment else None,
        risk_category=assessment.risk_category if assessment else "Unknown",
        anomaly_frequency=assessment.anomaly_frequency if assessment else None,
        active_alerts=active_alerts,
        last_telemetry_at=latest.timestamp if latest else None,
        last_assessment_at=assessment.timestamp if assessment else None,
        connection_ok=latest.connection_ok if latest else None,
        latest_synthetic_label=latest.synthetic_anomaly if latest else None,
        data_source=latest.data_source if latest else settings.telemetry_provider,
        simulated=(latest.data_source if latest else settings.telemetry_provider) == "simulated",
    )


def build_all_robot_snapshots(db: Session, settings: Settings) -> list[RobotSnapshot]:
    counts = active_alert_counts(db)
    return [
        build_robot_snapshot(db, robot, settings, counts) for robot in list_robots(db)
    ]
