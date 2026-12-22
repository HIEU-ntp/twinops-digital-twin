from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.api import (
    MaintenanceCreateRequest,
    MaintenanceListResponse,
    MaintenanceOut,
)
from app.services.maintenance import create_maintenance, query_maintenance

router = APIRouter(prefix="/maintenance", tags=["maintenance"])


@router.get("", response_model=MaintenanceListResponse)
def list_maintenance(
    robot_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> MaintenanceListResponse:
    rows, total = query_maintenance(db, robot_id=robot_id, limit=limit, offset=offset)
    return MaintenanceListResponse(
        items=[MaintenanceOut.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=MaintenanceOut, status_code=status.HTTP_201_CREATED)
def add_maintenance(
    payload: MaintenanceCreateRequest, db: Session = Depends(get_db)
) -> MaintenanceOut:
    event = create_maintenance(db, payload)
    return MaintenanceOut.model_validate(event)
