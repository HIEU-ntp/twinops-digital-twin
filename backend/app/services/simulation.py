from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.core.time import utcnow
from app.db.models import SimulationConfig, TelemetryRecord
from app.domain.constants import (
    MANUAL_SCENARIOS,
    ROBOT_BY_ID,
    SIMULATION_ONLY_WITH_MOCK,
)
from app.runtime import AppRuntime
from app.schemas.api import (
    ManualEventOut,
    ScenarioOut,
    SimulationStatus,
    TriggerAnomalyRequest,
)
from app.services.seeding import seed_demo_data
from app.simulator.generator import ManualAnomaly

logger = logging.getLogger(__name__)


def _manual_events(config: SimulationConfig) -> list[ManualAnomaly]:
    try:
        raw = json.loads(config.manual_events_json or "[]")
    except json.JSONDecodeError:
        return []
    events: list[ManualAnomaly] = []
    for item in raw:
        try:
            events.append(ManualAnomaly.from_dict(item))
        except (KeyError, TypeError, ValueError):
            continue
    return events


def _write_manual_events(config: SimulationConfig, events: list[ManualAnomaly]) -> None:
    config.manual_events_json = json.dumps([event.to_dict() for event in events])


def _prune_manual_events(events: list[ManualAnomaly], now: datetime) -> list[ManualAnomaly]:
    return [event for event in events if event.expires_at > now - timedelta(hours=1)]


def build_simulation_status(
    db: Session, runtime: AppRuntime, config: SimulationConfig | None = None
) -> SimulationStatus:
    settings = runtime.settings
    cfg = config or db.get(SimulationConfig, 1)
    now = utcnow()
    provider_kind = runtime.provider.kind
    available = provider_kind == "mock"
    if cfg is None:
        return SimulationStatus(
            running=False,
            paused=True,
            available=available,
            provider=runtime.provider.name,
            provider_kind=provider_kind,
            seed=settings.demo_seed,
            interval_seconds=settings.sim_interval_seconds,
            anchor_at=None,
            last_tick_at=None,
            last_assessment_at=None,
            telemetry_rows=int(db.scalar(select(func.count(TelemetryRecord.id))) or 0),
            manual_events=[],
            scenarios=[ScenarioOut(**scenario.__dict__) for scenario in MANUAL_SCENARIOS],
            anomaly_threshold=settings.anomaly_threshold,
            risk_medium_threshold=settings.risk_medium_threshold,
            risk_high_threshold=settings.risk_high_threshold,
            message=SIMULATION_ONLY_WITH_MOCK if not available else "Simulation not initialized.",
        )
    events = _manual_events(cfg)
    manual_events_out = [
        ManualEventOut(
            robot_id=event.robot_id,
            scenario=event.scenario,
            magnitude=event.magnitude,
            started_at=event.started_at,
            expires_at=event.expires_at,
            label=event.label,
            active=event.started_at <= now <= event.expires_at,
        )
        for event in events
    ]
    rows = int(db.scalar(select(func.count(TelemetryRecord.id))) or 0)
    if not available:
        message = SIMULATION_ONLY_WITH_MOCK
    elif cfg.paused:
        message = "Simulation paused. Telemetry timestamps will age until resumed."
    elif cfg.running:
        message = f"Simulation active. A telemetry sample is generated every {cfg.interval_seconds:g}s."
    else:
        message = "Simulation stopped."
    return SimulationStatus(
        running=cfg.running,
        paused=cfg.paused,
        available=available,
        provider=runtime.provider.name,
        provider_kind=provider_kind,
        seed=cfg.seed,
        interval_seconds=cfg.interval_seconds,
        anchor_at=cfg.anchor_at,
        last_tick_at=cfg.last_tick_at,
        last_assessment_at=cfg.last_assessment_at,
        telemetry_rows=rows,
        manual_events=manual_events_out,
        scenarios=[ScenarioOut(**scenario.__dict__) for scenario in MANUAL_SCENARIOS],
        anomaly_threshold=settings.anomaly_threshold,
        risk_medium_threshold=settings.risk_medium_threshold,
        risk_high_threshold=settings.risk_high_threshold,
        message=message,
    )


class SimulationRunner:
    def __init__(self, runtime: AppRuntime) -> None:
        self.runtime = runtime
        self._stopped = False
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="mock-simulation")
            self.runtime.runner_task = self._task

    async def stop(self) -> None:
        self._stopped = True
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _run(self) -> None:
        interval = max(1.0, self.runtime.settings.sim_interval_seconds)
        while not self._stopped:
            try:
                async with self.runtime.lock:
                    await asyncio.to_thread(self._tick)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Mock simulation tick failed")
            await asyncio.sleep(interval)

    def _tick(self) -> None:
        runtime = self.runtime
        settings = runtime.settings
        if runtime.provider.kind != "mock" or runtime.generator is None:
            return
        now = utcnow()
        with runtime.session_factory() as db:
            cfg = db.get(SimulationConfig, 1)
            if cfg is None or not cfg.running or cfg.paused:
                return
            manual_events = _prune_manual_events(_manual_events(cfg), now)
            records: list[dict] = []
            for robot_id in ROBOT_BY_ID:
                sample = runtime.generator.sample(robot_id, now, manual_events=manual_events)
                if sample is not None:
                    records.append(sample.as_record_dict())
            if records:
                db.execute(insert(TelemetryRecord), records)
            cfg.last_tick_at = now
            cfg.updated_at = now
            should_assess = (
                cfg.last_assessment_at is None
                or (now - cfg.last_assessment_at).total_seconds()
                >= settings.sim_assessment_interval_seconds
            )
            _write_manual_events(cfg, manual_events)
            db.commit()
            if should_assess:
                runtime.assessment_service.evaluate_all(
                    db, now, create_alerts=True, commit=False
                )
                cfg.last_assessment_at = now
                cfg.updated_at = now
                db.commit()


def start_simulation(db: Session, runtime: AppRuntime) -> SimulationStatus:
    if runtime.provider.kind != "mock":
        raise ConflictError(SIMULATION_ONLY_WITH_MOCK)
    cfg = db.get(SimulationConfig, 1)
    if cfg is None:
        raise NotFoundError("Simulation configuration was not found.")
    cfg.running = True
    cfg.paused = False
    cfg.updated_at = utcnow()
    db.commit()
    if runtime.runner is not None and runtime.runner._task is None:
        runtime.runner.start()
    return build_simulation_status(db, runtime, cfg)


def pause_simulation(db: Session, runtime: AppRuntime) -> SimulationStatus:
    if runtime.provider.kind != "mock":
        raise ConflictError(SIMULATION_ONLY_WITH_MOCK)
    cfg = db.get(SimulationConfig, 1)
    if cfg is None:
        raise NotFoundError("Simulation configuration was not found.")
    cfg.paused = True
    cfg.updated_at = utcnow()
    db.commit()
    return build_simulation_status(db, runtime, cfg)


def reset_simulation(db: Session, runtime: AppRuntime) -> SimulationStatus:
    if runtime.provider.kind != "mock":
        raise ConflictError(SIMULATION_ONLY_WITH_MOCK)
    now = utcnow()
    generator = seed_demo_data(
        db,
        settings=runtime.settings,
        analytics=runtime.analytics,
        now=now,
        wipe=True,
    )
    runtime.generator = generator
    cfg = db.get(SimulationConfig, 1)
    return build_simulation_status(db, runtime, cfg)


def trigger_anomaly(
    db: Session, runtime: AppRuntime, payload: TriggerAnomalyRequest
) -> SimulationStatus:
    if runtime.provider.kind != "mock":
        raise ConflictError(SIMULATION_ONLY_WITH_MOCK)
    if payload.robot_id not in ROBOT_BY_ID:
        raise NotFoundError(f"Robot {payload.robot_id} was not found.")
    cfg = db.get(SimulationConfig, 1)
    if cfg is None:
        raise NotFoundError("Simulation configuration was not found.")
    now = utcnow()
    events = _prune_manual_events(_manual_events(cfg), now)
    events.append(
        ManualAnomaly(
            robot_id=payload.robot_id,
            scenario=payload.scenario,
            magnitude=payload.magnitude,
            started_at=now,
            expires_at=now + timedelta(seconds=payload.duration_seconds),
            label=f"manual_{payload.scenario}",
        )
    )
    _write_manual_events(cfg, events)
    cfg.updated_at = now
    db.commit()
    return build_simulation_status(db, runtime, cfg)
