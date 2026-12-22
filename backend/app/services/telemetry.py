from __future__ import annotations

from datetime import datetime, timedelta
from typing import Sequence

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.orm import Session

from app.core.time import ensure_utc, utcnow
from app.db.models import TelemetryRecord
from app.schemas.api import SignalCatalogItem, TelemetryPointOut, TelemetryResponse

RANGE_DELTAS = {
    "15m": timedelta(minutes=15),
    "1h": timedelta(hours=1),
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
}
RANGE_LABELS = {
    "15m": "Last 15 minutes",
    "1h": "Last hour",
    "24h": "Last 24 hours",
    "7d": "Last 7 days",
}
BUCKET_CANDIDATES = (
    5,
    10,
    15,
    30,
    60,
    120,
    300,
    600,
    900,
    1800,
    3600,
    7200,
    14400,
    21600,
    43200,
)

SIGNAL_CATALOG: tuple[SignalCatalogItem, ...] = (
    *(
        SignalCatalogItem(key=f"j{index}", label=f"J{index} angle", unit="deg", group="Joint angles")
        for index in range(1, 7)
    ),
    *(
        SignalCatalogItem(
            key=f"v{index}", label=f"J{index} velocity", unit="deg/s", group="Joint velocities"
        )
        for index in range(1, 7)
    ),
    SignalCatalogItem(
        key="tracking_error_deg",
        label="Joint tracking error",
        unit="deg",
        group="Tracking error",
    ),
    SignalCatalogItem(
        key="current_a", label="Motor current (simulated)", unit="A", group="Current"
    ),
    SignalCatalogItem(
        key="temperature_c", label="Temperature (simulated)", unit="°C", group="Temperature"
    ),
    SignalCatalogItem(
        key="vibration_mm_s",
        label="Vibration (simulated)",
        unit="mm/s",
        group="Vibration",
    ),
    SignalCatalogItem(
        key="latency_ms", label="Communication latency", unit="ms", group="Communication"
    ),
    SignalCatalogItem(
        key="connection_ok_ratio",
        label="Connection success",
        unit="%",
        group="Connection & data quality",
    ),
    SignalCatalogItem(
        key="sample_count",
        label="Samples per interval",
        unit="samples",
        group="Connection & data quality",
    ),
)

SIGNAL_KEYS = {signal.key for signal in SIGNAL_CATALOG}


def choose_bucket(range_seconds: float, target_points: int = 400) -> int:
    for candidate in BUCKET_CANDIDATES:
        if range_seconds / candidate <= target_points:
            return candidate
    return BUCKET_CANDIDATES[-1]


def latest_telemetry(db: Session, robot_id: str) -> TelemetryRecord | None:
    """Latest representative sample for a robot.

    Dual-Pi composite robots (Robot-03) stream ``component="arm"`` and
    ``component="agv"`` as separate rows. Merge them so the twin sees one
    logical latest sample: joints/metrics from the arm row, mobile-base
    fields from the AGV row. Single-component robots are unchanged.
    """

    def _latest(*components: str) -> TelemetryRecord | None:
        return db.scalar(
            select(TelemetryRecord)
            .where(
                TelemetryRecord.robot_id == robot_id,
                TelemetryRecord.component.in_(components),
            )
            .order_by(TelemetryRecord.timestamp.desc())
            .limit(1)
        )

    arm = _latest("arm", "both")
    agv = _latest("agv", "both")
    if arm is None:
        return agv
    if agv is None or arm is agv:
        return arm

    # Detached merge: arm is the base; overlay AGV mobile fields.
    merged = TelemetryRecord(
        id=arm.id,
        robot_id=arm.robot_id,
        timestamp=max(arm.timestamp, agv.timestamp),
        j1=arm.j1,
        j2=arm.j2,
        j3=arm.j3,
        j4=arm.j4,
        j5=arm.j5,
        j6=arm.j6,
        v1=arm.v1,
        v2=arm.v2,
        v3=arm.v3,
        v4=arm.v4,
        v5=arm.v5,
        v6=arm.v6,
        tracking_error_deg=arm.tracking_error_deg,
        current_a=arm.current_a,
        temperature_c=arm.temperature_c,
        vibration_mm_s=arm.vibration_mm_s,
        latency_ms=arm.latency_ms,
        connection_ok=bool(arm.connection_ok and agv.connection_ok),
        mode=arm.mode,
        task=arm.task,
        synthetic_anomaly=arm.synthetic_anomaly or agv.synthetic_anomaly,
        data_source=arm.data_source,
        data_quality=arm.data_quality,
        component="both",
        pose_x_m=agv.pose_x_m if agv.pose_x_m is not None else arm.pose_x_m,
        pose_y_m=agv.pose_y_m if agv.pose_y_m is not None else arm.pose_y_m,
        pose_yaw_rad=agv.pose_yaw_rad if agv.pose_yaw_rad is not None else arm.pose_yaw_rad,
        linear_speed_m_s=(
            agv.linear_speed_m_s
            if agv.linear_speed_m_s is not None
            else arm.linear_speed_m_s
        ),
        angular_speed_rad_s=(
            agv.angular_speed_rad_s
            if agv.angular_speed_rad_s is not None
            else arm.angular_speed_rad_s
        ),
        battery_pct=agv.battery_pct if agv.battery_pct is not None else arm.battery_pct,
        charging=agv.charging if agv.charging is not None else arm.charging,
        nav_state=agv.nav_state if agv.nav_state is not None else arm.nav_state,
        lidar_ok=agv.lidar_ok if agv.lidar_ok is not None else arm.lidar_ok,
        classification_label=(
            agv.classification_label
            if agv.classification_label is not None
            else arm.classification_label
        ),
        classification_confidence=(
            agv.classification_confidence
            if agv.classification_confidence is not None
            else arm.classification_confidence
        ),
    )
    return merged


def _arm_components_filter():
    """Rows that carry real joint metrics (exclude AGV-only placeholders)."""
    return TelemetryRecord.component != "agv"


def query_bucketed_telemetry(
    db: Session,
    *,
    robot_id: str,
    range_label: str = "1h",
    start: datetime | None = None,
    end: datetime | None = None,
    signals: Sequence[str] | None = None,
) -> TelemetryResponse:
    now = utcnow()
    if range_label not in RANGE_DELTAS:
        range_label = "1h"
    to_timestamp = ensure_utc(end) if end else now
    from_timestamp = (
        ensure_utc(start) if start else to_timestamp - RANGE_DELTAS[range_label]
    )
    if from_timestamp >= to_timestamp:
        from_timestamp = to_timestamp - RANGE_DELTAS["1h"]
        range_label = "1h"
    range_seconds = (to_timestamp - from_timestamp).total_seconds()
    bucket_seconds = choose_bucket(range_seconds)

    bucket_expr = (
        cast(func.strftime("%s", TelemetryRecord.timestamp), Integer) / bucket_seconds
    )
    aggregates = [
        func.avg(getattr(TelemetryRecord, f"j{index}")).label(f"j{index}")
        for index in range(1, 7)
    ] + [
        func.avg(getattr(TelemetryRecord, f"v{index}")).label(f"v{index}")
        for index in range(1, 7)
    ] + [
        func.avg(TelemetryRecord.tracking_error_deg).label("tracking_error_deg"),
        func.avg(TelemetryRecord.current_a).label("current_a"),
        func.avg(TelemetryRecord.temperature_c).label("temperature_c"),
        func.avg(TelemetryRecord.vibration_mm_s).label("vibration_mm_s"),
        func.avg(TelemetryRecord.latency_ms).label("latency_ms"),
        func.avg(TelemetryRecord.connection_ok).label("connection_ok_ratio"),
        func.count(TelemetryRecord.id).label("sample_count"),
    ]

    rows = db.execute(
        select(bucket_expr.label("bucket"), *aggregates)
        .where(
            TelemetryRecord.robot_id == robot_id,
            TelemetryRecord.timestamp >= from_timestamp,
            TelemetryRecord.timestamp <= to_timestamp,
            _arm_components_filter(),
        )
        .group_by(bucket_expr)
        .order_by(bucket_expr)
    ).all()

    points: list[TelemetryPointOut] = []
    for row in rows:
        mapping = dict(row._mapping)
        bucket = int(mapping.pop("bucket"))
        status = mapping.get("connection_ok_ratio")
        points.append(
            TelemetryPointOut(
                timestamp=datetime.fromtimestamp(bucket * bucket_seconds, tz=ensure_utc(now).tzinfo),
                j1=mapping.get("j1"),
                j2=mapping.get("j2"),
                j3=mapping.get("j3"),
                j4=mapping.get("j4"),
                j5=mapping.get("j5"),
                j6=mapping.get("j6"),
                v1=mapping.get("v1"),
                v2=mapping.get("v2"),
                v3=mapping.get("v3"),
                v4=mapping.get("v4"),
                v5=mapping.get("v5"),
                v6=mapping.get("v6"),
                tracking_error_deg=mapping.get("tracking_error_deg"),
                current_a=mapping.get("current_a"),
                temperature_c=mapping.get("temperature_c"),
                vibration_mm_s=mapping.get("vibration_mm_s"),
                latency_ms=mapping.get("latency_ms"),
                connection_ok_ratio=float(status) if status is not None else None,
                sample_count=int(mapping.get("sample_count") or 0),
            )
        )

    sources = db.scalars(
        select(TelemetryRecord.data_source)
        .where(
            TelemetryRecord.robot_id == robot_id,
            TelemetryRecord.timestamp >= from_timestamp,
            TelemetryRecord.timestamp <= to_timestamp,
            _arm_components_filter(),
        )
        .distinct()
    ).all()
    source = ",".join(sorted(set(sources))) if sources else "none"
    simulated = bool(sources) and all(item == "simulated" for item in sources)
    sample_count = sum(point.sample_count for point in points)
    selected_signals = (
        [signal for signal in SIGNAL_CATALOG if signal.key in set(signals)]
        if signals
        else list(SIGNAL_CATALOG)
    )
    return TelemetryResponse(
        robot_id=robot_id,
        from_timestamp=from_timestamp,
        to_timestamp=to_timestamp,
        bucket_seconds=bucket_seconds,
        range_label=RANGE_LABELS[range_label],
        source=source,
        simulated=simulated,
        points=points,
        signals=selected_signals,
        sample_count=sample_count,
        coverage_note=(
            "Points are time-bucket averages. sample_count and connection_ok_ratio reveal "
            "missing data and connection interruptions; no values are fabricated for gaps."
        ),
    )
