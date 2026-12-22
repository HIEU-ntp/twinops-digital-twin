from __future__ import annotations

from datetime import timedelta

import numpy as np

from app.analytics.baselines import build_baselines
from app.core.time import utcnow
from app.domain.constants import ROBOT_BY_ID, ROBOT_DEFINITIONS
from app.simulator.generator import ManualAnomaly, MockTelemetryGenerator, build_history_timestamps


def make_generator(rich_history: bool = False) -> tuple[MockTelemetryGenerator, object]:
    anchor = utcnow() - timedelta(hours=24)
    baselines = build_baselines(7)
    return MockTelemetryGenerator(seed=7, anchor_at=anchor, baselines=baselines), anchor


def test_generator_is_deterministic() -> None:
    generator, _ = make_generator()
    timestamp = utcnow()
    first = generator.sample("Robot-01", timestamp)
    second = generator.sample("Robot-01", timestamp)
    assert first is not None and second is not None
    assert first.joints == second.joints
    assert first.temperature_c == second.temperature_c
    assert first.velocities == second.velocities


def test_all_three_robots_generate_finite_telemetry() -> None:
    generator, _ = make_generator()
    timestamp = utcnow()
    assert len(ROBOT_DEFINITIONS) == 3
    for robot in ROBOT_DEFINITIONS:
        sample = generator.sample(robot.id, timestamp)
        assert sample is not None
        assert len(sample.joints) == 6
        assert np.all(np.isfinite(sample.joints))
        assert sample.velocities is not None and np.all(np.isfinite(sample.velocities))
        assert sample.timestamp.tzinfo is not None
        assert sample.data_source == "simulated"
        assert sample.mode in {"AUTO", "MANUAL", "IDLE", "MAINTENANCE"}
        assert sample.synthetic_anomaly is None or isinstance(sample.synthetic_anomaly, str)


def test_scenario_profiles_produce_expected_signals() -> None:
    generator, anchor = make_generator()
    now = anchor + timedelta(hours=24)
    baseline = generator.baselines

    robot2 = generator.sample("Robot-02", now)
    assert robot2 and robot2.temperature_c is not None
    assert robot2.temperature_c > baseline["Robot-02"].temperature_mean_c + 8
    assert robot2.synthetic_anomaly == "temperature_drift"

    robot1 = generator.sample("Robot-01", now)
    robot3 = generator.sample("Robot-03", now)
    assert robot1 and robot3
    assert robot1.synthetic_anomaly is None
    assert robot3.synthetic_anomaly is None


def test_manual_anomaly_increases_target_signal() -> None:
    generator, anchor = make_generator()
    now = anchor + timedelta(hours=24, minutes=10)
    baseline_sample = generator.sample("Robot-01", now)
    event = ManualAnomaly(
        robot_id="Robot-01",
        scenario="temperature",
        magnitude=1.0,
        started_at=now - timedelta(seconds=5),
        expires_at=now + timedelta(seconds=60),
        label="manual_temperature",
    )
    injected = generator.sample("Robot-01", now, manual_events=[event])
    assert baseline_sample is not None and injected is not None
    assert injected.temperature_c > baseline_sample.temperature_c + 5
    assert injected.synthetic_anomaly == "manual_temperature"


def test_history_timestamps_cover_requested_range_and_are_sorted() -> None:
    now = utcnow()
    timestamps = build_history_timestamps(
        now=now,
        history_days=1,
        history_interval_seconds=300,
        recent_hours=2,
        recent_interval_seconds=60,
        dense_minutes=5,
        dense_interval_seconds=5,
    )
    assert len(timestamps) == len(set(timestamps))
    assert timestamps == sorted(timestamps)
    assert timestamps[-1] == now.replace(microsecond=0)
    assert timestamps[0] >= now.replace(microsecond=0) - timedelta(days=1)


def test_unknown_robot_rejected() -> None:
    generator, _ = make_generator()
    try:
        generator.sample("Robot-99", utcnow())
    except KeyError:
        pass
    else:
        raise AssertionError("Unknown robot should raise KeyError")
    assert "Robot-03" in ROBOT_BY_ID
    assert "Robot-07" not in ROBOT_BY_ID


def test_robot3_composite_sample_has_agv_fields() -> None:
    generator, _ = make_generator()
    sample = generator.sample("Robot-03", utcnow())
    assert sample is not None
    assert sample.pose_x_m is not None
    assert sample.pose_y_m is not None
    assert sample.battery_pct is not None
    assert sample.nav_state is not None
    assert sample.component == "both"
    arm = generator.sample("Robot-01", utcnow())
    assert arm is not None
    assert arm.pose_x_m is None
    assert arm.battery_pct is None
