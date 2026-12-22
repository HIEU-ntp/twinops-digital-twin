from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.providers.mapping import FieldMap, normalize_payload, normalize_record


def base_record(robot_id: str = "Robot-01", timestamp: str | None = None) -> dict:
    return {
        "robot_id": robot_id,
        "timestamp": timestamp or datetime.now(timezone.utc).isoformat(),
        "joints": [1, 2, 3, 4, 5, 6],
        "velocities": [0.1, 0.2, 0.3, 0.4, 0.5, 0.6],
        "tracking_error_deg": 0.12,
        "current_a": 1.1,
        "temperature_c": 40.0,
        "vibration_mm_s": 0.6,
        "latency_ms": 30.0,
        "connection_ok": True,
        "mode": "AUTO",
        "task": "pick_and_place",
        "fault_label": None,
        "data_quality": "ok",
    }


def test_normalize_record_and_field_map() -> None:
    record = base_record()
    mapping = FieldMap(fields={**FieldMap().fields, "robot_id": "robot.id", "joints": "data.q"})
    wrapped = {"robot": {"id": "Robot-02"}, "data": {"q": [10, 20, 30, 40, 50, 60]}, **record}
    sample = normalize_record(wrapped, mapping)
    assert sample.robot_id == "Robot-02"
    assert sample.joints == (10.0, 20.0, 30.0, 40.0, 50.0, 60.0)
    assert sample.data_source == "external"


def test_duplicate_out_of_order_and_delayed_handling() -> None:
    old_time = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    new_time = datetime.now(timezone.utc).isoformat()
    payload = {
        "records": [
            base_record("Robot-01", new_time),
            base_record("Robot-01", old_time),
            base_record("Robot-01", old_time),
            base_record("Robot-99", new_time),
            {**base_record("Robot-02", new_time), "joints": [1, 2, 3]},
        ]
    }
    batch = normalize_payload(payload, FieldMap())
    assert len(batch.samples) == 2
    assert batch.duplicate_count == 1
    assert batch.out_of_order_count == 1
    assert batch.delayed_count == 1
    assert len(batch.rejected) == 2
    assert [sample.timestamp for sample in batch.samples] == sorted(
        sample.timestamp for sample in batch.samples
    )
    delayed = next(sample for sample in batch.samples if sample.robot_id == "Robot-01")
    assert delayed.data_quality == "delayed"


def test_naive_timestamp_uses_configured_timezone() -> None:
    record = base_record(timestamp="2026-01-01T12:00:00")
    mapping = FieldMap(default_timezone="Europe/Copenhagen")
    sample = normalize_record(record, mapping)
    assert sample.timestamp.tzinfo is not None
    assert sample.timestamp.utcoffset() == timedelta(0)


def test_invalid_records_rejected_with_reasons() -> None:
    payload = {"records": [{"robot_id": "Robot-01", "timestamp": "not-a-date", "joints": []}]}
    batch = normalize_payload(payload, FieldMap())
    assert batch.samples == []
    assert batch.rejected
    assert "timestamp" in batch.rejected[0]["reason"]


def test_agv_component_allows_missing_joints() -> None:
    record = base_record()
    del record["joints"]
    record["component"] = "agv"
    record["pose_x_m"] = 1.25
    record["battery_pct"] = 88.0
    sample = normalize_record(record, FieldMap())
    assert sample.component == "agv"
    assert sample.joints == (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    assert sample.pose_x_m == 1.25
    assert sample.battery_pct == 88.0


def test_component_defaults_to_both_and_rejects_unknown() -> None:
    sample = normalize_record(base_record(), FieldMap())
    assert sample.component == "both"
    bad = base_record()
    bad["component"] = "wheel"
    try:
        normalize_record(bad, FieldMap())
    except Exception as exc:
        assert "component" in str(exc)
    else:
        raise AssertionError("unknown component should be rejected")


def test_arm_and_agv_same_timestamp_are_not_duplicates() -> None:
    ts = datetime.now(timezone.utc).isoformat()
    arm = base_record("Robot-03", ts)
    arm["component"] = "arm"
    agv = base_record("Robot-03", ts)
    del agv["joints"]
    agv["component"] = "agv"
    agv["pose_x_m"] = 0.5
    batch = normalize_payload({"records": [arm, agv]}, FieldMap())
    assert len(batch.samples) == 2
    assert batch.duplicate_count == 0
    assert {s.component for s in batch.samples} == {"arm", "agv"}
