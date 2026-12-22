from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_runtime
from app.core.time import utcnow
from app.db.models import Robot, TelemetryRecord
from app.runtime import AppRuntime
from app.schemas.api import ProviderHealthOut, ServiceHealthResponse
from app.services.simulation import build_simulation_status

router = APIRouter(tags=["health"])

APP_VERSION = "0.1.0"


@router.get("/health", response_model=ServiceHealthResponse)
async def health(
    db: Session = Depends(get_db), runtime: AppRuntime = Depends(get_runtime)
) -> ServiceHealthResponse:
    provider = await runtime.provider.health()
    simulation = build_simulation_status(db, runtime)
    extra = {
        key: value
        for key, value in provider.items()
        if key not in {"provider", "status", "detail"}
    }
    return ServiceHealthResponse(
        status="ok",
        service=runtime.settings.app_name,
        version=APP_VERSION,
        time=utcnow(),
        database="ok",
        robots=int(db.scalar(select(func.count(Robot.id))) or 0),
        telemetry_rows=int(db.scalar(select(func.count(TelemetryRecord.id))) or 0),
        telemetry_provider=ProviderHealthOut(
            provider=str(provider.get("provider", runtime.provider.kind)),
            status=str(provider.get("status", "ok")),
            detail=provider.get("detail"),
            extra=extra,
        ),
        simulation={
            "running": simulation.running,
            "paused": simulation.paused,
            "available": simulation.available,
            "message": simulation.message,
        },
        model=runtime.analytics.model_info.as_metadata(),
    )
