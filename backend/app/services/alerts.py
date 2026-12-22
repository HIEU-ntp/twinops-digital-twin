from __future__ import annotations

from datetime import datetime, timedelta
from typing import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.core.time import utcnow
from app.db.models import Alert


def _apply_filters(stmt, robot_id: str | None, severity: str | None, status: str | None):
    if robot_id:
        stmt = stmt.where(Alert.robot_id == robot_id)
    if severity:
        stmt = stmt.where(Alert.severity == severity)
    if status == "active":
        stmt = stmt.where(Alert.status.in_(("open", "acknowledged")))
    elif status:
        stmt = stmt.where(Alert.status == status)
    return stmt


def query_alerts(
    db: Session,
    *,
    robot_id: str | None = None,
    severity: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[Sequence[Alert], int]:
    base = select(Alert)
    base = _apply_filters(base, robot_id, severity, status)
    total = db.scalar(
        _apply_filters(select(func.count()).select_from(Alert), robot_id, severity, status)
    )
    rows = db.scalars(
        base.order_by(Alert.triggered_at.desc(), Alert.id.desc()).limit(limit).offset(offset)
    ).all()
    return rows, int(total or 0)


def active_alert_counts(db: Session) -> dict[str, int]:
    rows = db.execute(
        select(Alert.robot_id, func.count(Alert.id))
        .where(Alert.status.in_(("open", "acknowledged")))
        .group_by(Alert.robot_id)
    ).all()
    return {robot_id: int(count) for robot_id, count in rows}


def active_alert_count_for_robot(db: Session, robot_id: str) -> int:
    return int(
        db.scalar(
            select(func.count(Alert.id)).where(
                Alert.robot_id == robot_id,
                Alert.status.in_(("open", "acknowledged")),
            )
        )
        or 0
    )


def acknowledge_alert(db: Session, alert_id: int, note: str | None = None) -> Alert:
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise NotFoundError(f"Alert {alert_id} was not found.")
    if alert.status == "resolved":
        raise ConflictError("A resolved alert cannot be acknowledged.")
    if alert.status == "open":
        alert.status = "acknowledged"
        alert.acknowledged_at = utcnow()
    if note:
        alert.note = note
    db.commit()
    db.refresh(alert)
    return alert


def resolve_alert(db: Session, alert_id: int, note: str | None = None) -> Alert:
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise NotFoundError(f"Alert {alert_id} was not found.")
    if alert.status == "resolved":
        return alert
    alert.status = "resolved"
    alert.resolved_at = utcnow()
    if alert.acknowledged_at is None:
        alert.acknowledged_at = alert.resolved_at
    if note:
        alert.note = note
    db.commit()
    db.refresh(alert)
    return alert


def maybe_emit_alert(
    db: Session,
    *,
    robot_id: str,
    severity: str,
    source: str,
    title: str,
    message: str,
    dedupe_key: str,
    triggered_at: datetime | None = None,
    cooldown_minutes: int = 60,
) -> Alert | None:
    """Create an alert unless an equivalent one is active or within cooldown."""

    now = triggered_at or utcnow()
    active = db.scalar(
        select(Alert.id).where(
            Alert.dedupe_key == dedupe_key,
            Alert.status.in_(("open", "acknowledged")),
        ).limit(1)
    )
    if active is not None:
        return None
    cooldown_start = now - timedelta(minutes=cooldown_minutes)
    recent = db.scalar(
        select(Alert.id)
        .where(Alert.dedupe_key == dedupe_key, Alert.triggered_at >= cooldown_start)
        .order_by(Alert.triggered_at.desc())
        .limit(1)
    )
    if recent is not None:
        return None
    alert = Alert(
        robot_id=robot_id,
        severity=severity,
        source=source,
        title=title,
        message=message,
        status="open",
        triggered_at=now,
        dedupe_key=dedupe_key,
    )
    db.add(alert)
    return alert
