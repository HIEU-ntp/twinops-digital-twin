from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class UTCDateTime(TypeDecorator):
    """Stores naive UTC in SQLite and always returns timezone-aware UTC values."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc)


class Robot(Base):
    __tablename__ = "robots"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False, default="myCobot 280 Pi")
    dof: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    profile: Mapped[str] = mapped_column(String(80), nullable=False)
    scenario_key: Mapped[str] = mapped_column(String(32), nullable=False)
    scenario_description: Mapped[str] = mapped_column(Text, nullable=False)
    joint_limits_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


class TelemetryRecord(Base):
    __tablename__ = "telemetry_records"
    __table_args__ = (
        Index("ix_telemetry_robot_timestamp", "robot_id", "timestamp"),
        Index("ix_telemetry_timestamp", "timestamp"),
        Index("ix_telemetry_synthetic_anomaly", "synthetic_anomaly"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    robot_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("robots.id", ondelete="CASCADE"), nullable=False
    )
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)

    j1: Mapped[float] = mapped_column(Float, nullable=False)
    j2: Mapped[float] = mapped_column(Float, nullable=False)
    j3: Mapped[float] = mapped_column(Float, nullable=False)
    j4: Mapped[float] = mapped_column(Float, nullable=False)
    j5: Mapped[float] = mapped_column(Float, nullable=False)
    j6: Mapped[float] = mapped_column(Float, nullable=False)

    v1: Mapped[float | None] = mapped_column(Float, nullable=True)
    v2: Mapped[float | None] = mapped_column(Float, nullable=True)
    v3: Mapped[float | None] = mapped_column(Float, nullable=True)
    v4: Mapped[float | None] = mapped_column(Float, nullable=True)
    v5: Mapped[float | None] = mapped_column(Float, nullable=True)
    v6: Mapped[float | None] = mapped_column(Float, nullable=True)

    tracking_error_deg: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_a: Mapped[float | None] = mapped_column(Float, nullable=True)
    temperature_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    vibration_mm_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    connection_ok: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    mode: Mapped[str] = mapped_column(String(24), nullable=False)
    task: Mapped[str] = mapped_column(String(40), nullable=False)
    synthetic_anomaly: Mapped[str | None] = mapped_column(String(64), nullable=True)
    data_source: Mapped[str] = mapped_column(String(24), nullable=False, default="simulated")
    data_quality: Mapped[str] = mapped_column(String(24), nullable=False, default="simulated")
    # "arm" | "agv" | "both" — dual-Pi composite robots stream arm and AGV separately.
    component: Mapped[str] = mapped_column(String(8), nullable=False, default="both")

    pose_x_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    pose_y_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    pose_yaw_rad: Mapped[float | None] = mapped_column(Float, nullable=True)
    linear_speed_m_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    angular_speed_rad_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    battery_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    charging: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    nav_state: Mapped[str | None] = mapped_column(String(24), nullable=True)
    lidar_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    classification_label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    classification_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        Index("ix_alerts_robot_status", "robot_id", "status"),
        Index("ix_alerts_triggered_at", "triggered_at"),
        Index("ix_alerts_dedupe_key", "dedupe_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    robot_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("robots.id", ondelete="CASCADE"), nullable=False
    )
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    triggered_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    dedupe_key: Mapped[str | None] = mapped_column(String(120), nullable=True)


class MaintenanceEvent(Base):
    __tablename__ = "maintenance_events"
    __table_args__ = (
        Index("ix_maintenance_robot_performed", "robot_id", "performed_at"),
        Index("ix_maintenance_performed_at", "performed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    robot_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("robots.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    technician: Mapped[str | None] = mapped_column(String(80), nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    performed_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


class AnomalyAssessment(Base):
    __tablename__ = "anomaly_assessments"
    __table_args__ = (
        Index("ix_assessments_robot_timestamp", "robot_id", "timestamp"),
        Index("ix_assessments_timestamp", "timestamp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    robot_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("robots.id", ondelete="CASCADE"), nullable=False
    )
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    anomaly_score: Mapped[float] = mapped_column(Float, nullable=False)
    anomaly_threshold: Mapped[float] = mapped_column(Float, nullable=False)
    anomaly_flag: Mapped[bool] = mapped_column(Boolean, nullable=False)
    maintenance_risk_score: Mapped[float] = mapped_column(Float, nullable=False)
    risk_category: Mapped[str] = mapped_column(String(16), nullable=False)
    health_score: Mapped[float] = mapped_column(Float, nullable=False)
    anomaly_frequency: Mapped[float] = mapped_column(Float, nullable=False)
    features_json: Mapped[str] = mapped_column(Text, nullable=False)
    feature_availability_json: Mapped[str] = mapped_column(Text, nullable=False)
    risk_components_json: Mapped[str] = mapped_column(Text, nullable=False)
    anomaly_contributions_json: Mapped[str] = mapped_column(Text, nullable=False)
    risk_contributions_json: Mapped[str] = mapped_column(Text, nullable=False)
    explanation_json: Mapped[str] = mapped_column(Text, nullable=False)
    explanation_text: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_actions_json: Mapped[str] = mapped_column(Text, nullable=False)
    data_warnings_json: Mapped[str] = mapped_column(Text, nullable=False)
    onset_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    model_version: Mapped[str] = mapped_column(String(80), nullable=False)
    data_source: Mapped[str] = mapped_column(String(24), nullable=False)


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    version: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    trained_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    training_source: Mapped[str] = mapped_column(String(120), nullable=False)
    feature_names_json: Mapped[str] = mapped_column(Text, nullable=False)
    params_json: Mapped[str] = mapped_column(Text, nullable=False)
    metrics_json: Mapped[str] = mapped_column(Text, nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")


class SimulationConfig(Base):
    __tablename__ = "simulation_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    running: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    paused: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    interval_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    anchor_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    last_tick_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_assessment_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    manual_events_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
