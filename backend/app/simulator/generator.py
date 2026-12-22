from __future__ import annotations

import math
import zlib
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np

from app.analytics.baselines import BaselineProfile, build_baselines
from app.core.time import ensure_utc
from app.domain.constants import JOINT_LIMITS_DEG, ROBOT_BY_ID, ROBOT_DEFINITIONS
from app.providers.base import TelemetrySample


@dataclass
class ManualAnomaly:
    robot_id: str
    scenario: str
    magnitude: float
    started_at: datetime
    expires_at: datetime
    label: str = "manual_injection"

    def active(self, timestamp: datetime) -> bool:
        return self.started_at <= timestamp <= self.expires_at

    def to_dict(self) -> dict:
        return {
            "robot_id": self.robot_id,
            "scenario": self.scenario,
            "magnitude": self.magnitude,
            "started_at": self.started_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
            "label": self.label,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ManualAnomaly":
        return cls(
            robot_id=data["robot_id"],
            scenario=data["scenario"],
            magnitude=float(data.get("magnitude", 1.0)),
            started_at=ensure_utc(datetime.fromisoformat(data["started_at"])),
            expires_at=ensure_utc(datetime.fromisoformat(data["expires_at"])),
            label=data.get("label", "manual_injection"),
        )


AUTO_TASKS = ("pick_and_place", "palletizing", "inspection")
ROBOT_MODES = {
    "Robot-01": ("AUTO", None),
    "Robot-02": ("AUTO", None),
    "Robot-03": ("AUTO", None),
}


def _clip_joint(value: float, index: int) -> float:
    low, high = JOINT_LIMITS_DEG[index]
    margin = 0.02 * (high - low)
    return float(np.clip(value, low + margin, high - margin))


class MockTelemetryGenerator:
    """Profile-driven, reproducible synthetic telemetry generator.

    Every sample is derived from the simulation seed, robot ID and timestamp.
    Re-running the generator with the same inputs yields the same output.
    """

    def __init__(
        self,
        *,
        seed: int,
        anchor_at: datetime,
        baselines: dict[str, BaselineProfile] | None = None,
    ) -> None:
        self.seed = int(seed)
        self.anchor_at = ensure_utc(anchor_at)
        self.baselines = baselines or build_baselines(seed)
        self._robot_index = {
            definition.id: index for index, definition in enumerate(ROBOT_DEFINITIONS)
        }

    def _rng(self, robot_id: str, timestamp: datetime) -> np.random.Generator:
        tick = int(ensure_utc(timestamp).timestamp() // 5)
        checksum = zlib.crc32(f"{self.seed}:{robot_id}:{tick}".encode("utf-8"))
        return np.random.default_rng(checksum)

    def _mode_and_task(
        self, robot_id: str, timestamp: datetime, index: int
    ) -> tuple[str, str]:
        mode, fixed_task = ROBOT_MODES[robot_id]
        if fixed_task:
            return mode, fixed_task
        slot = int(timestamp.timestamp() // 7200)
        return mode, AUTO_TASKS[(index + slot) % len(AUTO_TASKS)]

    def _motion(
        self,
        *,
        robot_id: str,
        index: int,
        timestamp: datetime,
        rng: np.random.Generator,
        mode: str,
        anomaly_scale: float,
        irregular_motion: bool,
    ) -> tuple[tuple[float, ...], tuple[float, ...]]:
        t = timestamp.timestamp()
        phase = index * 0.73 + 0.4
        amplitudes = np.array([54.0, 38.0, 33.0, 46.0, 27.0, 58.0])
        frequencies = np.array([0.030, 0.041, 0.036, 0.052, 0.060, 0.073])
        centers = np.array([2.0, -8.0, 4.0, 0.0, 10.0, -3.0])
        motion_scale = 1.0
        if mode == "IDLE":
            motion_scale = 0.25
        elif mode == "MAINTENANCE":
            motion_scale = 0.05
        elif mode == "MANUAL":
            motion_scale = 0.75

        joints = []
        velocities = []
        for joint_index in range(6):
            omega = frequencies[joint_index]
            angle = (
                centers[joint_index]
                + amplitudes[joint_index]
                * motion_scale
                * math.sin(omega * t + phase + joint_index * 0.9)
                + rng.normal(0.0, 0.16)
            )
            velocity = (
                amplitudes[joint_index]
                * motion_scale
                * omega
                * math.cos(omega * t + phase + joint_index * 0.9)
                + rng.normal(0.0, 0.05)
            )
            joints.append(angle)
            velocities.append(velocity)

        if irregular_motion:
            jump = float(np.clip(anomaly_scale * rng.uniform(10.0, 22.0), 7.0, 40.0))
            direction = float(rng.choice([-1.0, 1.0]))
            joints[1] += direction * jump
            joints[2] -= direction * jump * 0.7
            joints[4] += direction * jump * 0.4
            velocities[1] += direction * jump * 2.0
            velocities[2] -= direction * jump * 1.4

        clipped = tuple(_clip_joint(joints[i], i) for i in range(6))
        return clipped, tuple(float(value) for value in velocities)

    def sample(
        self,
        robot_id: str,
        timestamp: datetime,
        manual_events: list[ManualAnomaly] | None = None,
    ) -> TelemetrySample | None:
        if robot_id not in ROBOT_BY_ID:
            raise KeyError(f"Unknown robot: {robot_id}")
        timestamp = ensure_utc(timestamp)
        index = self._robot_index[robot_id]
        domain = ROBOT_BY_ID[robot_id]
        baseline = self.baselines[robot_id]
        rng = self._rng(robot_id, timestamp)
        mode, task = self._mode_and_task(robot_id, timestamp, index)

        elapsed_hours = (timestamp - self.anchor_at).total_seconds() / 3600.0
        progress = float(np.clip(elapsed_hours / 24.0, 0.0, 1.0))

        scenario = domain.scenario_key
        label: str | None = None

        irregular_motion = False
        anomaly_scale = 0.0
        temp_offset = 0.0
        vibration_offset = 0.0
        tracking_offset = 0.0
        current_spike_probability = 0.0
        current_spike_magnitude = 0.0
        drop_probability = 0.0
        connection_fail_probability = 0.004
        latency_extra = 0.0

        ambient = 0.8 * math.sin(2.0 * math.pi * timestamp.timestamp() / 21600.0)
        temperature = float(
            baseline.temperature_mean_c + ambient + rng.normal(0.0, baseline.temperature_std_c * 0.55)
        )
        vibration = float(
            baseline.vibration_mean_mm_s + abs(rng.normal(0.0, baseline.vibration_std_mm_s))
        )

        if scenario == "communication":
            drop_probability = 0.055
            connection_fail_probability = 0.09
            if rng.random() < 0.10:
                latency_extra += float(rng.uniform(120.0, 700.0))
            if rng.random() < 0.025:
                latency_extra += float(rng.uniform(700.0, 1800.0))
        elif scenario == "temperature":
            temp_offset = 14.0 * progress + 0.7 * math.sin(elapsed_hours * 1.9)
            if temp_offset > 3.5:
                label = "temperature_drift"
        elif scenario == "vibration":
            vibration_offset = 4.3 * progress
            if vibration_offset > 1.0:
                label = "vibration_increase"
        elif scenario == "tracking":
            burst_cycle = (elapsed_hours - 23.75) % 3.0
            if burst_cycle < 0.45:
                irregular_motion = True
                anomaly_scale = 1.0
                tracking_offset = float(rng.uniform(1.4, 3.5))
                current_spike_probability = 0.08
                current_spike_magnitude = 1.5
                label = "tracking_error_spike"
        elif scenario == "current":
            current_spike_probability = 0.07 + 0.10 * progress
            current_spike_magnitude = float(rng.uniform(2.2, 4.6))
            if rng.random() < current_spike_probability:
                label = "current_spike"
        elif scenario == "mixed":
            window_scale = 1.5 if 22.0 <= elapsed_hours <= 27.0 else 1.0
            temp_offset = 5.5 * progress * window_scale
            vibration_offset = 1.9 * progress * window_scale
            current_spike_probability = (0.035 + 0.06 * progress) * window_scale
            current_spike_magnitude = float(rng.uniform(1.8, 3.6))
            drop_probability = 0.025
            connection_fail_probability = 0.035
            if rng.random() < 0.06:
                latency_extra += float(rng.uniform(80.0, 450.0))
            burst_cycle = (elapsed_hours - 24.0) % 4.0
            if burst_cycle < 0.25:
                irregular_motion = True
                anomaly_scale = 0.6
                tracking_offset = float(rng.uniform(0.8, 2.2))
            label = "mixed_degradation"

        for event in manual_events or []:
            if event.robot_id != robot_id or not event.active(timestamp):
                continue
            magnitude = max(0.2, event.magnitude)
            label = event.label
            if event.scenario in {"temperature", "mixed"}:
                temp_offset += 9.0 * magnitude
            if event.scenario in {"vibration", "mixed"}:
                vibration_offset += 3.2 * magnitude
            if event.scenario in {"current", "mixed"}:
                current_spike_probability = max(
                    current_spike_probability, 0.35 if event.scenario == "current" else 0.18
                )
                current_spike_magnitude = max(current_spike_magnitude, 3.2 * magnitude)
            if event.scenario in {"tracking", "mixed"}:
                irregular_motion = True
                anomaly_scale = max(anomaly_scale, 0.9 if event.scenario == "tracking" else 0.5)
                tracking_offset += 2.0 * magnitude
            if event.scenario in {"communication", "mixed"}:
                drop_probability = max(
                    drop_probability, 0.25 if event.scenario == "communication" else 0.06
                )
                connection_fail_probability = max(
                    connection_fail_probability,
                    0.35 if event.scenario == "communication" else 0.10,
                )
                latency_extra += (300.0 if event.scenario == "communication" else 120.0) * magnitude

        if drop_probability and rng.random() < drop_probability:
            return None

        joints, velocities = self._motion(
            robot_id=robot_id,
            index=index,
            timestamp=timestamp,
            rng=rng,
            mode=mode,
            anomaly_scale=anomaly_scale,
            irregular_motion=irregular_motion,
        )

        tracking_error = float(
            abs(
                rng.normal(
                    baseline.tracking_error_mean_deg,
                    baseline.tracking_error_std_deg,
                )
            )
            + tracking_offset
        )

        motion_load = 0.015 * sum(abs(value) for value in velocities)
        current = float(
            baseline.current_mean_a
            + motion_load
            + rng.normal(0.0, baseline.current_std_a * 0.55)
        )
        if current_spike_probability and rng.random() < current_spike_probability:
            current += current_spike_magnitude * float(rng.uniform(0.8, 1.2))
            if label is None:
                label = "current_spike"

        connection_ok = True
        if rng.random() < connection_fail_probability:
            connection_ok = False
            latency_extra += float(rng.uniform(250.0, 1200.0))
            if drop_probability > 0.02:
                label = label or "communication_dropout"

        temperature += temp_offset
        vibration = max(0.0, vibration + vibration_offset)
        base_latency = float(
            rng.lognormal(math.log(max(1.0, baseline.latency_mean_ms)), 0.16)
        )
        latency = base_latency + latency_extra
        if latency_extra > 100 and label is None:
            label = "latency_spike"

        data_quality = "simulated"
        if not connection_ok:
            data_quality = "degraded"

        # Composite mobile cell (Robot-03): synthetic AGV pose/battery/nav so the
        # twin strip works in mock mode without a real myAGV.
        pose_x_m = pose_y_m = pose_yaw_rad = None
        linear_speed_m_s = angular_speed_rad_s = None
        battery_pct = charging = nav_state = lidar_ok = None
        classification_label = classification_confidence = None
        if ROBOT_BY_ID[robot_id].platform == "composite":
            t = timestamp.timestamp()
            # Slow square path, ~0.15 m/s equivalent, period ~80 s per leg.
            phase = (t % 320.0) / 80.0
            leg = int(phase) % 4
            frac = phase - int(phase)
            path = [(0.0, 0.0), (1.2, 0.0), (1.2, 0.8), (0.0, 0.8)]
            x0, y0 = path[leg]
            x1, y1 = path[(leg + 1) % 4]
            pose_x_m = round(x0 + (x1 - x0) * frac, 3)
            pose_y_m = round(y0 + (y1 - y0) * frac, 3)
            pose_yaw_rad = round(math.atan2(y1 - y0, x1 - x0), 3)
            linear_speed_m_s = round(0.15 if mode not in {"IDLE", "MAINTENANCE"} else 0.0, 3)
            angular_speed_rad_s = 0.0
            battery_pct = round(72.0 + 20.0 * (0.5 + 0.5 * math.sin(t / 900.0)), 1)
            charging = bool(battery_pct < 75.0 and mode == "IDLE")
            nav_state = {
                "IDLE": "idle",
                "MANUAL": "manual",
                "MAINTENANCE": "idle",
            }.get(mode, "navigating")
            lidar_ok = True
            classification_label = "transport" if mode == "AUTO" else None
            classification_confidence = 0.91 if classification_label else None

        return TelemetrySample(
            robot_id=robot_id,
            timestamp=timestamp,
            joints=joints,
            velocities=velocities,
            tracking_error_deg=round(tracking_error, 4),
            current_a=round(max(0.0, current), 3),
            temperature_c=round(temperature, 2),
            vibration_mm_s=round(vibration, 3),
            latency_ms=round(latency, 1),
            connection_ok=connection_ok,
            mode=mode,
            task=task,
            synthetic_anomaly=label,
            data_source="simulated",
            data_quality=data_quality,
            component="both",
            pose_x_m=pose_x_m,
            pose_y_m=pose_y_m,
            pose_yaw_rad=pose_yaw_rad,
            linear_speed_m_s=linear_speed_m_s,
            angular_speed_rad_s=angular_speed_rad_s,
            battery_pct=battery_pct,
            charging=charging,
            nav_state=nav_state,
            lidar_ok=lidar_ok,
            classification_label=classification_label,
            classification_confidence=classification_confidence,
            metadata={"scenario": scenario},
        )


def build_history_timestamps(
    *,
    now: datetime,
    history_days: float,
    history_interval_seconds: int,
    recent_hours: float,
    recent_interval_seconds: int,
    dense_minutes: float,
    dense_interval_seconds: int,
) -> list[datetime]:
    """Build a non-uniform history ending at now.

    Coarse cadence for old history, medium cadence for the previous day, and
    dense cadence for the recent period used by live analytics.
    """

    now = ensure_utc(now).replace(microsecond=0)
    earliest = now - timedelta(days=max(0.0, history_days))
    recent_start = now - timedelta(hours=max(0.0, recent_hours))
    dense_start = now - timedelta(minutes=max(0.0, dense_minutes))
    timestamps: set[datetime] = set()

    def add_range(start: datetime, end: datetime, step_seconds: int) -> None:
        if step_seconds <= 0 or start > end:
            return
        step = timedelta(seconds=step_seconds)
        current = start
        while current < end:
            timestamps.add(current)
            current += step

    coarse_end = min(recent_start, now)
    if earliest < coarse_end:
        add_range(earliest, coarse_end, history_interval_seconds)
    medium_start = max(earliest, recent_start)
    if medium_start < dense_start:
        add_range(medium_start, dense_start, recent_interval_seconds)
    dense_from = max(earliest, dense_start)
    add_range(dense_from, now, dense_interval_seconds)
    timestamps.add(now)
    return sorted(timestamps)
