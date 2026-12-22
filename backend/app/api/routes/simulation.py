from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_runtime
from app.runtime import AppRuntime
from app.schemas.api import (
    SimulationActionResponse,
    SimulationStatus,
    TriggerAnomalyRequest,
)
from app.services.simulation import (
    build_simulation_status,
    pause_simulation,
    reset_simulation,
    start_simulation,
    trigger_anomaly,
)

router = APIRouter(prefix="/simulation", tags=["simulation"])


@router.get("/status", response_model=SimulationStatus)
def get_status(
    db: Session = Depends(get_db), runtime: AppRuntime = Depends(get_runtime)
) -> SimulationStatus:
    return build_simulation_status(db, runtime)


@router.post("/start", response_model=SimulationActionResponse)
def start(
    db: Session = Depends(get_db), runtime: AppRuntime = Depends(get_runtime)
) -> SimulationActionResponse:
    simulation = start_simulation(db, runtime)
    return SimulationActionResponse(status=simulation, message="Simulation started.")


@router.post("/pause", response_model=SimulationActionResponse)
def pause(
    db: Session = Depends(get_db), runtime: AppRuntime = Depends(get_runtime)
) -> SimulationActionResponse:
    simulation = pause_simulation(db, runtime)
    return SimulationActionResponse(status=simulation, message="Simulation paused.")


@router.post("/reset", response_model=SimulationActionResponse)
def reset(
    db: Session = Depends(get_db), runtime: AppRuntime = Depends(get_runtime)
) -> SimulationActionResponse:
    simulation = reset_simulation(db, runtime)
    return SimulationActionResponse(
        status=simulation,
        message="Mock data was reset and regenerated from the configured seed.",
    )


@router.post("/trigger-anomaly", response_model=SimulationActionResponse)
def trigger(
    payload: TriggerAnomalyRequest,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> SimulationActionResponse:
    simulation = trigger_anomaly(db, runtime, payload)
    return SimulationActionResponse(
        status=simulation,
        message=(
            f"Injected {payload.scenario} anomaly into {payload.robot_id} for "
            f"{payload.duration_seconds} seconds."
        ),
    )
