from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

EventType = Literal["inspection", "preventive", "corrective", "calibration", "part_replacement"]


class APIModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Any | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class LatestTelemetryOut(APIModel):
    timestamp: datetime
    j1: float
    j2: float
    j3: float
    j4: float
    j5: float
    j6: float
    v1: float | None = None
    v2: float | None = None
    v3: float | None = None
    v4: float | None = None
    v5: float | None = None
    v6: float | None = None
    tracking_error_deg: float | None = None
    current_a: float | None = None
    temperature_c: float | None = None
    vibration_mm_s: float | None = None
    latency_ms: float | None = None
    connection_ok: bool
    mode: str
    task: str
    synthetic_anomaly: str | None = None
    data_source: str
    data_quality: str
    component: str = "both"
    pose_x_m: float | None = None
    pose_y_m: float | None = None
    pose_yaw_rad: float | None = None
    linear_speed_m_s: float | None = None
    angular_speed_rad_s: float | None = None
    battery_pct: float | None = None
    charging: bool | None = None
    nav_state: str | None = None
    lidar_ok: bool | None = None
    classification_label: str | None = None
    classification_confidence: float | None = None


class BaselineOut(BaseModel):
    temperature_mean_c: float
    vibration_mean_mm_s: float
    current_mean_a: float
    current_spike_threshold_a: float
    latency_mean_ms: float
    tracking_error_mean_deg: float
    configuration_id: str = "mycobot_280_pi"
    tool_id: str = "none"
    baseline_source: str = "synthetic"
    calibrated_at: datetime | None = None
    calibration_samples: int = 0


class JointLimitOut(BaseModel):
    joint: str
    min: float
    max: float


class RobotSnapshot(APIModel):
    robot_id: str
    name: str
    model: str
    dof: int
    profile: str
    platform: str = "arm"
    scenario_key: str
    scenario_description: str
    online: bool
    status: str
    mode: str | None = None
    task: str | None = None
    health_score: float | None = None
    anomaly_score: float | None = None
    anomaly_threshold: float | None = None
    maintenance_risk_score: float | None = None
    risk_category: str = "Unknown"
    anomaly_frequency: float | None = None
    active_alerts: int = 0
    last_telemetry_at: datetime | None = None
    last_assessment_at: datetime | None = None
    connection_ok: bool | None = None
    latest_synthetic_label: str | None = None
    data_source: str = "simulated"
    simulated: bool = True


class RobotDetail(RobotSnapshot):
    latest_telemetry: LatestTelemetryOut | None = None
    baseline: BaselineOut | None = None
    joint_limits: list[JointLimitOut] = Field(default_factory=list)
    joint_limits_note: str = ""


class RobotListResponse(BaseModel):
    items: list[RobotSnapshot]
    total: int
    generated_at: datetime


class SignalCatalogItem(BaseModel):
    key: str
    label: str
    unit: str
    group: str


class TelemetryPointOut(BaseModel):
    timestamp: datetime
    j1: float | None = None
    j2: float | None = None
    j3: float | None = None
    j4: float | None = None
    j5: float | None = None
    j6: float | None = None
    v1: float | None = None
    v2: float | None = None
    v3: float | None = None
    v4: float | None = None
    v5: float | None = None
    v6: float | None = None
    tracking_error_deg: float | None = None
    current_a: float | None = None
    temperature_c: float | None = None
    vibration_mm_s: float | None = None
    latency_ms: float | None = None
    connection_ok_ratio: float | None = None
    sample_count: int = 0


class TelemetryResponse(BaseModel):
    robot_id: str
    from_timestamp: datetime
    to_timestamp: datetime
    bucket_seconds: int
    range_label: str
    source: str
    simulated: bool
    points: list[TelemetryPointOut]
    signals: list[SignalCatalogItem]
    sample_count: int
    coverage_note: str


class AnomalyContributionOut(BaseModel):
    key: str
    label: str
    available: bool
    score_impact: float | None = None
    contribution_pct: float | None = None


class RiskComponentOut(BaseModel):
    key: str
    label: str
    weight: float
    severity_pct: float | None = None
    observed: float | None = None
    reference: float | None = None
    unit: str
    available: bool
    note: str | None = None
    contribution: float | None = None
    weight_pct: float | None = None


class TopFeatureOut(BaseModel):
    key: str
    label: str
    unit: str
    available: bool
    observed: float | None = None
    reference: float | None = None
    anomaly_contribution_pct: float | None = None
    anomaly_score_impact: float | None = None
    risk_contribution: float | None = None
    risk_severity_pct: float | None = None
    rank: float = 0.0


class ExplanationOut(BaseModel):
    id: int | None = None
    robot_id: str
    assessment_timestamp: datetime
    anomaly_score: float
    anomaly_threshold: float
    maintenance_risk_score: float
    risk_category: str
    health_score: float
    detected: str
    onset_at: datetime | None = None
    onset_text: str
    top_features: list[TopFeatureOut]
    anomaly_contributions: list[AnomalyContributionOut]
    risk_components: list[RiskComponentOut]
    narrative: str
    recommended_inspection: list[str]
    data_warnings: list[str]
    model_notes: list[str]
    data_source: str
    anomaly_frequency: float
    window_start: datetime | None = None
    window_end: datetime | None = None
    sample_count: int


class TrendPointOut(BaseModel):
    timestamp: datetime
    anomaly_score: float
    maintenance_risk_score: float
    risk_category: str
    health_score: float


class RobotHealthResponse(BaseModel):
    robot_id: str
    generated_at: datetime
    current: ExplanationOut | None
    trend: list[TrendPointOut]
    active_alerts: int
    assessment_interval_note: str


class ExplanationListResponse(BaseModel):
    items: list[ExplanationOut]
    total: int
    limit: int
    offset: int


class AlertOut(APIModel):
    id: int
    robot_id: str
    severity: str
    source: str
    title: str
    message: str
    status: str
    triggered_at: datetime
    acknowledged_at: datetime | None = None
    resolved_at: datetime | None = None
    note: str | None = None


class AlertListResponse(BaseModel):
    items: list[AlertOut]
    total: int
    limit: int
    offset: int


class AlertActionRequest(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class MaintenanceCreateRequest(BaseModel):
    robot_id: str = Field(min_length=1, max_length=32)
    event_type: EventType
    title: str = Field(min_length=1, max_length=160)
    technician: str | None = Field(default=None, max_length=80)
    notes: str = Field(default="", max_length=4000)
    performed_at: datetime

    @field_validator("performed_at")
    @classmethod
    def normalize_performed_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class MaintenanceOut(APIModel):
    id: int
    robot_id: str
    event_type: str
    title: str
    technician: str | None = None
    notes: str
    performed_at: datetime
    created_at: datetime


class MaintenanceListResponse(BaseModel):
    items: list[MaintenanceOut]
    total: int
    limit: int
    offset: int


class ManualEventOut(BaseModel):
    robot_id: str
    scenario: str
    magnitude: float
    started_at: datetime
    expires_at: datetime
    label: str
    active: bool


class ScenarioOut(BaseModel):
    key: str
    label: str
    description: str


class SimulationStatus(BaseModel):
    running: bool
    paused: bool
    available: bool
    provider: str
    provider_kind: str
    seed: int
    interval_seconds: float
    anchor_at: datetime | None = None
    last_tick_at: datetime | None = None
    last_assessment_at: datetime | None = None
    telemetry_rows: int
    manual_events: list[ManualEventOut]
    scenarios: list[ScenarioOut]
    anomaly_threshold: float
    risk_medium_threshold: float
    risk_high_threshold: float
    message: str


class SimulationActionResponse(BaseModel):
    status: SimulationStatus
    message: str


class TriggerAnomalyRequest(BaseModel):
    robot_id: str
    scenario: Literal[
        "temperature", "vibration", "current", "tracking", "communication", "mixed"
    ]
    duration_seconds: int = Field(default=120, ge=10, le=3600)
    magnitude: float = Field(default=1.0, ge=0.2, le=3.0)


class ProviderHealthOut(BaseModel):
    provider: str
    status: str
    detail: str | None = None
    extra: dict[str, Any] | None = None


class ServiceHealthResponse(BaseModel):
    status: str
    service: str
    version: str
    time: datetime
    database: str
    robots: int
    telemetry_rows: int
    telemetry_provider: ProviderHealthOut
    simulation: dict[str, Any]
    model: dict[str, Any]


class IngestResponse(BaseModel):
    accepted: int
    skipped_duplicates: int
    rejected: list[dict]
    warnings: list[str]
    robots_updated: list[str]


class PoseIngestResponse(BaseModel):
    accepted: int
    rejected: list[dict]
    warnings: list[str]
    robots_updated: list[str]
