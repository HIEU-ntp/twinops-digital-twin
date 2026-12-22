from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.time import ensure_utc, utcnow
from app.domain.constants import ROBOT_BY_ID
from app.providers.base import TelemetrySample

DEFAULT_FIELD_MAP: dict[str, str] = {
    "robot_id": "robot_id",
    "timestamp": "timestamp",
    "joints": "joints",
    "velocities": "velocities",
    "tracking_error_deg": "tracking_error_deg",
    "current_a": "current_a",
    "temperature_c": "temperature_c",
    "vibration_mm_s": "vibration_mm_s",
    "latency_ms": "latency_ms",
    "connection_ok": "connection_ok",
    "mode": "mode",
    "task": "task",
    "fault_label": "fault_label",
    "data_quality": "data_quality",
    "component": "component",
    "pose_x_m": "pose_x_m",
    "pose_y_m": "pose_y_m",
    "pose_yaw_rad": "pose_yaw_rad",
    "linear_speed_m_s": "linear_speed_m_s",
    "angular_speed_rad_s": "angular_speed_rad_s",
    "battery_pct": "battery_pct",
    "charging": "charging",
    "nav_state": "nav_state",
    "lidar_ok": "lidar_ok",
    "classification_label": "classification_label",
    "classification_confidence": "classification_confidence",
}


class MappingError(ValueError):
    pass


def resolve_path(data: Any, path: str) -> Any:
    current = data
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None
    return current


@dataclass
class FieldMap:
    fields: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_FIELD_MAP))
    default_timezone: str = "UTC"
    delayed_after_seconds: float = 120.0

    @classmethod
    def from_json(cls, value: str | None, default_timezone: str = "UTC") -> "FieldMap":
        if not value:
            return cls(default_timezone=default_timezone)
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise MappingError(f"External field map is not valid JSON: {exc}") from exc
        if not isinstance(parsed, dict):
            raise MappingError("External field map must be a JSON object")
        fields = dict(DEFAULT_FIELD_MAP)
        fields.update({key: str(mapping) for key, mapping in parsed.items()})
        return cls(fields=fields, default_timezone=default_timezone)


@dataclass
class NormalizedBatch:
    samples: list[TelemetrySample]
    rejected: list[dict]
    warnings: list[str]
    duplicate_count: int
    out_of_order_count: int
    delayed_count: int


def _parse_timestamp(value: Any, default_timezone: str) -> datetime:
    if isinstance(value, (int, float)):
        seconds = float(value)
        if seconds > 10_000_000_000:
            seconds /= 1000.0
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    if not isinstance(value, str) or not value.strip():
        raise MappingError("timestamp is required")
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise MappingError(f"timestamp is not ISO-8601: {value}") from exc
    if parsed.tzinfo is None:
        try:
            timezone_info = ZoneInfo(default_timezone)
        except ZoneInfoNotFoundError as exc:
            raise MappingError(f"Unknown default timezone: {default_timezone}") from exc
        parsed = parsed.replace(tzinfo=timezone_info)
    return ensure_utc(parsed)


def _optional_float(value: Any, name: str) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise MappingError(f"{name} must be numeric") from exc
    if not math.isfinite(number):
        raise MappingError(f"{name} must be finite")
    return number


def _vector(value: Any, name: str, required: bool) -> tuple[float, ...] | None:
    if value is None:
        if required:
            raise MappingError(f"{name} is required")
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 6:
        raise MappingError(f"{name} must contain exactly six values")
    vector: list[float] = []
    for item in value:
        number = _optional_float(item, name)
        if number is None:
            raise MappingError(f"{name} must not contain null values")
        vector.append(number)
    return tuple(vector)


def normalize_record(
    raw: dict, field_map: FieldMap, now: datetime | None = None
) -> TelemetrySample:
    fields = field_map.fields
    robot_value = resolve_path(raw, fields["robot_id"])
    robot_id = str(robot_value).strip() if robot_value is not None else ""
    if robot_id not in ROBOT_BY_ID:
        raise MappingError(f"unknown robot_id: {robot_id or '<missing>'}")

    timestamp = _parse_timestamp(resolve_path(raw, fields["timestamp"]), field_map.default_timezone)
    component_raw = resolve_path(raw, fields.get("component", "component"))
    component = str(component_raw).strip().lower() if component_raw is not None else "both"
    if component not in {"arm", "agv", "both"}:
        raise MappingError(f"component must be arm, agv, or both: {component}")
    # AGV-only samples (dual-Pi composite) carry no joints; store placeholder zeros.
    joints = _vector(resolve_path(raw, fields["joints"]), "joints", required=component != "agv")
    if joints is None:
        joints = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    velocities = _vector(resolve_path(raw, fields["velocities"]), "velocities", required=False)
    connection_value = resolve_path(raw, fields["connection_ok"])
    connection_ok = True if connection_value is None else bool(connection_value)
    data_quality = resolve_path(raw, fields["data_quality"])
    data_quality = str(data_quality) if data_quality is not None else "ok"
    if now is not None and (ensure_utc(now) - timestamp).total_seconds() > field_map.delayed_after_seconds:
        data_quality = "delayed"
    fault_value = resolve_path(raw, fields["fault_label"])
    return TelemetrySample(
        robot_id=robot_id,
        timestamp=timestamp,
        joints=joints,  # type: ignore[arg-type]
        velocities=velocities,  # type: ignore[arg-type]
        tracking_error_deg=_optional_float(
            resolve_path(raw, fields["tracking_error_deg"]), "tracking_error_deg"
        ),
        current_a=_optional_float(resolve_path(raw, fields["current_a"]), "current_a"),
        temperature_c=_optional_float(
            resolve_path(raw, fields["temperature_c"]), "temperature_c"
        ),
        vibration_mm_s=_optional_float(
            resolve_path(raw, fields["vibration_mm_s"]), "vibration_mm_s"
        ),
        latency_ms=_optional_float(resolve_path(raw, fields["latency_ms"]), "latency_ms"),
        connection_ok=connection_ok,
        mode=str(resolve_path(raw, fields["mode"]) or "UNKNOWN"),
        task=str(resolve_path(raw, fields["task"]) or "unknown"),
        synthetic_anomaly=str(fault_value) if fault_value is not None else None,
        data_source="external",
        data_quality=data_quality,
        component=component,
        pose_x_m=_optional_float(resolve_path(raw, fields["pose_x_m"]), "pose_x_m"),
        pose_y_m=_optional_float(resolve_path(raw, fields["pose_y_m"]), "pose_y_m"),
        pose_yaw_rad=_optional_float(resolve_path(raw, fields["pose_yaw_rad"]), "pose_yaw_rad"),
        linear_speed_m_s=_optional_float(
            resolve_path(raw, fields["linear_speed_m_s"]), "linear_speed_m_s"
        ),
        angular_speed_rad_s=_optional_float(
            resolve_path(raw, fields["angular_speed_rad_s"]), "angular_speed_rad_s"
        ),
        battery_pct=_optional_float(resolve_path(raw, fields["battery_pct"]), "battery_pct"),
        charging=(
            None
            if resolve_path(raw, fields["charging"]) is None
            else bool(resolve_path(raw, fields["charging"]))
        ),
        nav_state=(
            None
            if resolve_path(raw, fields["nav_state"]) is None
            else str(resolve_path(raw, fields["nav_state"]))
        ),
        lidar_ok=(
            None
            if resolve_path(raw, fields["lidar_ok"]) is None
            else bool(resolve_path(raw, fields["lidar_ok"]))
        ),
        classification_label=(
            None
            if resolve_path(raw, fields["classification_label"]) is None
            else str(resolve_path(raw, fields["classification_label"]))
        ),
        classification_confidence=_optional_float(
            resolve_path(raw, fields["classification_confidence"]),
            "classification_confidence",
        ),
    )


def normalize_payload(
    payload: Any, field_map: FieldMap, now: datetime | None = None
) -> NormalizedBatch:
    now = now or utcnow()
    if isinstance(payload, dict):
        raw_records = payload.get("records", [payload] if "robot_id" in payload else [])
    elif isinstance(payload, list):
        raw_records = payload
    else:
        raise MappingError("Payload must be a JSON object or a list of records")
    if not isinstance(raw_records, list):
        raise MappingError("'records' must be a list")

    rejected: list[dict] = []
    parsed: list[TelemetrySample] = []
    duplicate_count = 0
    out_of_order_count = 0
    for index, raw in enumerate(raw_records):
        if not isinstance(raw, dict):
            rejected.append({"index": index, "reason": "record must be an object"})
            continue
        try:
            parsed.append(normalize_record(raw, field_map, now=now))
        except (MappingError, ValueError, TypeError) as exc:
            rejected.append({"index": index, "reason": str(exc)})

    for previous, current in zip(parsed, parsed[1:]):
        if current.timestamp < previous.timestamp:
            out_of_order_count += 1

    seen: dict[tuple[str, datetime, str], TelemetrySample] = {}
    for sample in parsed:
        key = (sample.robot_id, sample.timestamp, sample.component)
        if key in seen:
            duplicate_count += 1
        seen[key] = sample

    unique_samples = list(seen.values())
    unique_samples.sort(key=lambda sample: (sample.timestamp, sample.robot_id))
    delayed_count = sum(1 for sample in unique_samples if sample.data_quality == "delayed")
    warnings: list[str] = []
    if rejected:
        warnings.append(f"{len(rejected)} record(s) rejected by validation.")
    if duplicate_count:
        warnings.append(f"{duplicate_count} duplicate record(s) collapsed (last value wins).")
    if out_of_order_count:
        warnings.append(f"{out_of_order_count} out-of-order record(s) sorted by timestamp.")
    if delayed_count:
        warnings.append(f"{delayed_count} delayed record(s) marked with data_quality=delayed.")

    return NormalizedBatch(
        samples=unique_samples,
        rejected=rejected,
        warnings=warnings,
        duplicate_count=duplicate_count,
        out_of_order_count=out_of_order_count,
        delayed_count=delayed_count,
    )
