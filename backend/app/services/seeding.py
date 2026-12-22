from __future__ import annotations

import json
from datetime import datetime, timedelta

from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from app.analytics.engine import AnalyticsEngine
from app.core.config import Settings
from app.core.time import utcnow
from app.db.models import (
    Alert,
    AnomalyAssessment,
    MaintenanceEvent,
    ModelVersion,
    Robot,
    SimulationConfig,
    TelemetryRecord,
)
from app.domain.constants import JOINT_LIMITS_NOTE, ROBOT_BY_ID, ROBOT_DEFINITIONS
from app.services.assessments import AssessmentService
from app.services.serializers import explanation_from_assessment
from app.services.telemetry import latest_telemetry
from app.simulator.generator import MockTelemetryGenerator, build_history_timestamps


def seed_robots(db: Session, now: datetime | None = None) -> None:
    created = now or utcnow()
    existing = {robot.id for robot in db.scalars(select(Robot)).all()}
    known = set(ROBOT_BY_ID)
    for robot_id in sorted(existing - known):
        db.execute(delete(Robot).where(Robot.id == robot_id))
    for definition in ROBOT_DEFINITIONS:
        if definition.id in existing:
            robot = db.get(Robot, definition.id)
            if robot is not None:
                robot.profile = definition.profile
                robot.scenario_key = definition.scenario_key
                robot.scenario_description = definition.scenario_description
                robot.joint_limits_note = JOINT_LIMITS_NOTE
                robot.model = definition.display_model
            continue
        db.add(
            Robot(
                id=definition.id,
                name=definition.id,
                model=definition.display_model,
                dof=6,
                profile=definition.profile,
                scenario_key=definition.scenario_key,
                scenario_description=definition.scenario_description,
                joint_limits_note=JOINT_LIMITS_NOTE,
                created_at=created,
            )
        )
    db.commit()


def ensure_simulation_config(
    db: Session, settings: Settings, now: datetime | None = None
) -> SimulationConfig:
    config = db.get(SimulationConfig, 1)
    if config is None:
        current = now or utcnow()
        config = SimulationConfig(
            id=1,
            running=True,
            paused=False,
            seed=settings.demo_seed,
            interval_seconds=settings.sim_interval_seconds,
            anchor_at=current - timedelta(hours=24),
            last_tick_at=None,
            last_assessment_at=None,
            manual_events_json="[]",
            updated_at=current,
        )
        db.add(config)
        db.commit()
        db.refresh(config)
    return config


def ensure_model_version(db: Session, analytics: AnalyticsEngine, now: datetime | None = None) -> None:
    info = analytics.model_info
    existing = db.scalar(select(ModelVersion).where(ModelVersion.version == info.version))
    if existing is not None:
        return
    metadata = info.as_metadata()
    db.add(
        ModelVersion(
            name=info.name,
            version=info.version,
            trained_at=now or utcnow(),
            training_source=info.training_source,
            feature_names_json=json.dumps(list(info.feature_names)),
            params_json=json.dumps(
                {
                    "contamination": info.contamination,
                    "n_estimators": 220,
                    "training_windows": info.training_windows,
                    "random_state": 42,
                }
            ),
            metrics_json=json.dumps(metadata["calibration"]),
            notes=info.notes,
        )
    )
    db.commit()


def _profile_alert_text(scenario_key: str) -> tuple[str, str, str, str]:
    mapping = {
        "communication": (
            "communication",
            "warning",
            "Recurring communication failures",
            "Synthetic telemetry recorded repeated connection failures and latency spikes. "
            "Check the network and acquisition service before diagnosing the arm.",
        ),
        "temperature": (
            "anomaly",
            "warning",
            "Temperature trend above baseline",
            "Synthetic temperature remained above the robot baseline. Review duty cycle, "
            "cooling, ambient conditions, and sensor placement.",
        ),
        "vibration": (
            "anomaly",
            "warning",
            "Vibration trend above baseline",
            "Synthetic vibration increased above baseline. Inspect joints and mounting and "
            "verify the simulated sensor signal.",
        ),
        "tracking": (
            "anomaly",
            "warning",
            "Joint tracking error excursion",
            "Synthetic joint tracking error exceeded its normal envelope. Review recent "
            "trajectories, calibration, and mechanical obstruction.",
        ),
        "current": (
            "anomaly",
            "warning",
            "Intermittent current spikes",
            "Synthetic motor-current spikes were generated for this robot. Inspect load, "
            "friction, and cabling, and validate the current estimate.",
        ),
        "mixed": (
            "maintenance_risk",
            "critical",
            "Mixed degradation indicators",
            "Several synthetic indicators were elevated together during a high-risk period. "
            "Use the XAI page to review the feature-level explanation.",
        ),
    }
    return mapping.get(scenario_key, ("info", "info", "Synthetic maintenance notice", "Demo record."))


def _seed_extras(db: Session, settings: Settings, now: datetime) -> None:
    resolved_titles = {
        "Robot-02": ("Temperature trend investigation", "anomaly"),
    }
    for offset, robot_id in enumerate(sorted(resolved_titles), start=1):
        title, source = resolved_titles[robot_id]
        triggered = now - timedelta(hours=6 + offset * 5)
        db.add(
            Alert(
                robot_id=robot_id,
                severity="warning",
                source=source,
                title=title,
                message=(
                    "Synthetic historical alert seeded for demonstration. "
                    "This record does not describe a physical robot event."
                ),
                status="resolved",
                triggered_at=triggered,
                acknowledged_at=triggered + timedelta(minutes=8),
                resolved_at=triggered + timedelta(minutes=40),
                note="Closed during demo seed; root cause not established.",
                dedupe_key=f"seed-history:{robot_id}",
            )
        )

    maintenance_seeds = (
        ("Robot-01", "inspection", "Routine inspection", 6 * 24),
        ("Robot-02", "preventive", "Thermal review (synthetic)", 2 * 24),
        ("Robot-03", "inspection", "Mobile cell inspection", 36),
    )
    for robot_id, event_type, title, hours_ago in maintenance_seeds:
        performed = now - timedelta(hours=hours_ago)
        db.add(
            MaintenanceEvent(
                robot_id=robot_id,
                event_type=event_type,
                title=title,
                technician="Demo technician",
                notes=(
                    "Synthetic maintenance record seeded for the prototype. "
                    "No physical maintenance action is implied."
                ),
                performed_at=performed,
                created_at=performed,
            )
        )

    counts = dict(
        db.execute(
            select(Alert.robot_id, func.count(Alert.id))
            .where(Alert.status.in_(("open", "acknowledged")))
            .group_by(Alert.robot_id)
        ).all()
    )
    for robot_id, definition in ROBOT_BY_ID.items():
        if definition.scenario_key == "healthy" or counts.get(robot_id, 0) > 0:
            continue
        source, severity, title, message = _profile_alert_text(definition.scenario_key)
        triggered = now - timedelta(minutes=8)
        db.add(
            Alert(
                robot_id=robot_id,
                severity=severity,
                source=source,
                title=title,
                message=message + " (Synthetic demo alert.)",
                status="open",
                triggered_at=triggered,
                note=None,
                dedupe_key=f"seed-active:{robot_id}",
            )
        )
    db.commit()


def seed_demo_data(
    db: Session,
    *,
    settings: Settings,
    analytics: AnalyticsEngine,
    now: datetime | None = None,
    wipe: bool = False,
) -> MockTelemetryGenerator:
    """Generate the historical mock dataset and initial assessments.

    The dataset is persisted; it is not regenerated on every API request.
    """

    seeded_at = now or utcnow()
    if wipe:
        db.execute(delete(AnomalyAssessment))
        db.execute(delete(Alert))
        db.execute(delete(MaintenanceEvent))
        db.execute(delete(TelemetryRecord))
        db.commit()

    config = ensure_simulation_config(db, settings, seeded_at)
    anchor_at = seeded_at - timedelta(hours=24)
    generator = MockTelemetryGenerator(
        seed=settings.demo_seed, anchor_at=anchor_at, baselines=analytics.baselines
    )

    timestamps = build_history_timestamps(
        now=seeded_at,
        history_days=settings.sim_history_days,
        history_interval_seconds=settings.sim_history_interval_seconds,
        recent_hours=settings.sim_recent_hours,
        recent_interval_seconds=settings.sim_recent_interval_seconds,
        dense_minutes=settings.sim_dense_minutes,
        dense_interval_seconds=settings.sim_dense_interval_seconds,
    )
    records: list[dict] = []
    for timestamp in timestamps:
        for robot_id in ROBOT_BY_ID:
            sample = generator.sample(robot_id, timestamp, manual_events=[])
            if sample is not None:
                records.append(sample.as_record_dict())
                if len(records) >= 4000:
                    db.execute(insert(TelemetryRecord), records)
                    db.commit()
                    records = []
    if records:
        db.execute(insert(TelemetryRecord), records)
        db.commit()

    assessment_service = AssessmentService(settings, analytics)
    history_start = seeded_at - timedelta(hours=settings.sim_assessment_history_hours)
    assessment_time = history_start + timedelta(
        seconds=settings.sim_assessment_history_interval_seconds
    )
    while assessment_time < seeded_at - timedelta(
        seconds=settings.sim_assessment_history_interval_seconds / 2
    ):
        assessment_service.evaluate_all(
            db, assessment_time, create_alerts=False, commit=False
        )
        db.commit()
        assessment_time += timedelta(
            seconds=settings.sim_assessment_history_interval_seconds
        )

    assessment_service.evaluate_all(db, seeded_at, create_alerts=True, commit=True)
    _seed_extras(db, settings, seeded_at)

    config.running = True
    config.paused = False
    config.seed = settings.demo_seed
    config.interval_seconds = settings.sim_interval_seconds
    config.anchor_at = anchor_at
    config.last_tick_at = seeded_at
    config.last_assessment_at = seeded_at
    config.manual_events_json = "[]"
    config.updated_at = seeded_at
    db.commit()
    return generator


def latest_sample_timestamp(db: Session) -> datetime | None:
    return db.scalar(select(func.max(TelemetryRecord.timestamp)))


def current_latest_telemetry(db: Session, robot_id: str):
    return latest_telemetry(db, robot_id)


def explanation_for_latest(db: Session, robot_id: str):
    assessment = db.scalar(
        select(AnomalyAssessment)
        .where(AnomalyAssessment.robot_id == robot_id)
        .order_by(AnomalyAssessment.timestamp.desc())
        .limit(1)
    )
    return explanation_from_assessment(assessment) if assessment else None
