from __future__ import annotations

from datetime import datetime
from typing import Iterable

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.db.models import TelemetryRecord
from app.domain.constants import ROBOT_BY_ID
from app.providers.base import TelemetrySample


def ingest_samples(
    db: Session, samples: Iterable[TelemetrySample]
) -> tuple[int, int, list[str]]:
    valid = [sample for sample in samples if sample.robot_id in ROBOT_BY_ID]
    if not valid:
        return 0, 0, []
    robot_ids = sorted({sample.robot_id for sample in valid})
    min_timestamp = min(sample.timestamp for sample in valid)
    max_timestamp = max(sample.timestamp for sample in valid)
    existing_rows = db.execute(
        select(
            TelemetryRecord.robot_id,
            TelemetryRecord.timestamp,
            TelemetryRecord.component,
        ).where(
            TelemetryRecord.robot_id.in_(robot_ids),
            TelemetryRecord.timestamp >= min_timestamp,
            TelemetryRecord.timestamp <= max_timestamp,
        )
    ).all()
    # Dedup per (robot, timestamp, component) so dual-Pi arm+AGV samples can coexist.
    existing = {
        (robot_id, timestamp, component or "both")
        for robot_id, timestamp, component in existing_rows
    }
    accepted: list[TelemetrySample] = []
    skipped = 0
    for sample in valid:
        key = (sample.robot_id, sample.timestamp, sample.component)
        if key in existing:
            skipped += 1
            continue
        existing.add(key)
        accepted.append(sample)
    if accepted:
        try:
            db.execute(
                insert(TelemetryRecord),
                [sample.as_record_dict() for sample in accepted],
            )
            db.commit()
        except Exception:
            db.rollback()
            raise
    return len(accepted), skipped, robot_ids


def record_timestamps(
    db: Session, robot_ids: list[str], start: datetime, end: datetime
) -> set[tuple[str, datetime]]:
    rows = db.execute(
        select(TelemetryRecord.robot_id, TelemetryRecord.timestamp).where(
            TelemetryRecord.robot_id.in_(robot_ids),
            TelemetryRecord.timestamp >= start,
            TelemetryRecord.timestamp <= end,
        )
    ).all()
    return {(robot_id, timestamp) for robot_id, timestamp in rows}
