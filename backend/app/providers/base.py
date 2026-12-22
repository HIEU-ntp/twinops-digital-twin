from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class TelemetrySample:
    robot_id: str
    timestamp: datetime
    joints: tuple[float, float, float, float, float, float]
    velocities: tuple[float, float, float, float, float, float] | None
    tracking_error_deg: float | None
    current_a: float | None
    temperature_c: float | None
    vibration_mm_s: float | None
    latency_ms: float | None
    connection_ok: bool
    mode: str
    task: str
    synthetic_anomaly: str | None = None
    data_source: str = "simulated"
    data_quality: str = "simulated"
    component: str = "both"
    metadata: dict = field(default_factory=dict)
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

    def as_record_dict(self) -> dict:
        record = {
            "robot_id": self.robot_id,
            "timestamp": self.timestamp,
            "tracking_error_deg": self.tracking_error_deg,
            "current_a": self.current_a,
            "temperature_c": self.temperature_c,
            "vibration_mm_s": self.vibration_mm_s,
            "latency_ms": self.latency_ms,
            "connection_ok": self.connection_ok,
            "mode": self.mode,
            "task": self.task,
            "synthetic_anomaly": self.synthetic_anomaly,
            "data_source": self.data_source,
            "data_quality": self.data_quality,
            "component": self.component,
            "pose_x_m": self.pose_x_m,
            "pose_y_m": self.pose_y_m,
            "pose_yaw_rad": self.pose_yaw_rad,
            "linear_speed_m_s": self.linear_speed_m_s,
            "angular_speed_rad_s": self.angular_speed_rad_s,
            "battery_pct": self.battery_pct,
            "charging": self.charging,
            "nav_state": self.nav_state,
            "lidar_ok": self.lidar_ok,
            "classification_label": self.classification_label,
            "classification_confidence": self.classification_confidence,
        }
        for index in range(6):
            record[f"j{index + 1}"] = float(self.joints[index])
            record[f"v{index + 1}"] = (
                float(self.velocities[index]) if self.velocities is not None else None
            )
        return record


class TelemetryProvider(ABC):
    """Boundary between telemetry acquisition and the digital-twin application.

    The mock provider is used by the simulator. External integrations should
    implement this interface (or use ExternalTelemetryProvider) and write
    normalized records into the same telemetry store.
    """

    name: str
    kind: str

    @abstractmethod
    async def health(self) -> dict:
        raise NotImplementedError
