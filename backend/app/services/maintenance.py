from __future__ import annotations

from typing import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, ValidationAppError
from app.core.time import utcnow
from app.db.models import MaintenanceEvent, Robot
from app.schemas.api import MaintenanceCreateRequest


def query_maintenance(
    db: Session,
    *,
    robot_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[Sequence[MaintenanceEvent], int]:
    base = select(MaintenanceEvent)
    count_base = select(func.count()).select_from(MaintenanceEvent)
    if robot_id:
        base = base.where(MaintenanceEvent.robot_id == robot_id)
        count_base = count_base.where(MaintenanceEvent.robot_id == robot_id)
    total = int(db.scalar(count_base) or 0)
    rows = db.scalars(
        base.order_by(MaintenanceEvent.performed_at.desc(), MaintenanceEvent.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return rows, total


def create_maintenance(db: Session, payload: MaintenanceCreateRequest) -> MaintenanceEvent:
    robot = db.get(Robot, payload.robot_id)
    if robot is None:
        raise NotFoundError(f"Robot {payload.robot_id} was not found.")
    if payload.performed_at > utcnow():
        raise ValidationAppError("performed_at cannot be in the future.")
    event = MaintenanceEvent(
        robot_id=payload.robot_id,
        event_type=payload.event_type,
        title=payload.title.strip(),
        technician=payload.technician.strip() if payload.technician else None,
        notes=payload.notes.strip(),
        performed_at=payload.performed_at,
        created_at=utcnow(),
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event
