from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np

from app.domain.constants import ROBOT_DEFINITIONS


@dataclass(frozen=True)
class BaselineProfile:
    robot_id: str
    temperature_mean_c: float
    temperature_std_c: float
    vibration_mean_mm_s: float
    vibration_std_mm_s: float
    current_mean_a: float
    current_std_a: float
    latency_mean_ms: float
    latency_std_ms: float
    tracking_error_mean_deg: float
    tracking_error_std_deg: float
    configuration_id: str = "mycobot_280_pi"
    tool_id: str = "none"
    baseline_source: str = "synthetic"
    calibrated_at: datetime | None = None
    calibration_samples: int = 0

    @property
    def current_spike_threshold_a(self) -> float:
        return self.current_mean_a + 3.0 * self.current_std_a


def build_baselines(seed: int) -> dict[str, BaselineProfile]:
    """Deterministic per-robot synthetic baselines.

    These values are simulator assumptions, not measured myCobot specifications.
    """

    baselines: dict[str, BaselineProfile] = {}
    for index, robot in enumerate(ROBOT_DEFINITIONS):
        rng = np.random.default_rng(seed * 100 + index * 17 + 3)
        temperature = float(37.5 + rng.uniform(0.2, 2.4))
        vibration = float(0.38 + rng.uniform(0.0, 0.22))
        current = float(0.9 + rng.uniform(0.0, 0.45))
        latency = float(28.0 + rng.uniform(0.0, 16.0))
        tracking = float(0.08 + rng.uniform(0.0, 0.07))
        baselines[robot.id] = BaselineProfile(
            robot_id=robot.id,
            temperature_mean_c=temperature,
            temperature_std_c=float(0.6 + rng.uniform(0.0, 0.35)),
            vibration_mean_mm_s=vibration,
            vibration_std_mm_s=float(0.035 + rng.uniform(0.0, 0.025)),
            current_mean_a=current,
            current_std_a=float(0.12 + rng.uniform(0.0, 0.05)),
            latency_mean_ms=latency,
            latency_std_ms=float(3.0 + rng.uniform(0.0, 3.0)),
            tracking_error_mean_deg=tracking,
            tracking_error_std_deg=float(0.025 + rng.uniform(0.0, 0.02)),
            configuration_id=robot.configuration_id,
            tool_id=robot.tool_id,
        )
    return baselines
