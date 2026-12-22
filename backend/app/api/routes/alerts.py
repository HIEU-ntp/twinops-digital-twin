from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.api import AlertActionRequest, AlertListResponse, AlertOut
from app.services.alerts import acknowledge_alert, query_alerts, resolve_alert

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("", response_model=AlertListResponse)
def list_alerts(
    robot_id: str | None = Query(default=None),
    severity: Literal["info", "warning", "critical"] | None = Query(default=None),
    status: Literal["open", "acknowledged", "resolved", "active"] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> AlertListResponse:
    rows, total = query_alerts(
        db,
        robot_id=robot_id,
        severity=severity,
        status=status,
        limit=limit,
        offset=offset,
    )
    return AlertListResponse(
        items=[AlertOut.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/{alert_id}/acknowledge", response_model=AlertOut)
def acknowledge(
    alert_id: int,
    payload: AlertActionRequest | None = None,
    db: Session = Depends(get_db),
) -> AlertOut:
    alert = acknowledge_alert(db, alert_id, payload.note if payload else None)
    return AlertOut.model_validate(alert)


@router.post("/{alert_id}/resolve", response_model=AlertOut)
def resolve(
    alert_id: int,
    payload: AlertActionRequest | None = None,
    db: Session = Depends(get_db),
) -> AlertOut:
    alert = resolve_alert(db, alert_id, payload.note if payload else None)
    return AlertOut.model_validate(alert)
