from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select

from app.analytics.engine import build_analytics
from app.api.routes import alerts, health, integration, maintenance, robots, simulation, stream
from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.time import utcnow
from app.db.database import create_db_engine, create_session_factory, init_database
from app.db.models import TelemetryRecord
from app.providers.external import ExternalTelemetryProvider
from app.providers.mock import MockTelemetryProvider
from app.runtime import AppRuntime
from app.services.assessments import AssessmentService
from app.services.baseline_calibration import calibrate_baselines_from_db
from app.services.seeding import (
    ensure_model_version,
    ensure_simulation_config,
    seed_demo_data,
    seed_robots,
)
from app.services.simulation import SimulationRunner
from app.simulator.generator import MockTelemetryGenerator

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or Settings()
    logging.basicConfig(
        level=getattr(logging, resolved_settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        started_at = utcnow()
        engine = create_db_engine(resolved_settings)
        session_factory = create_session_factory(engine)
        init_database(engine)

        with session_factory() as db:
            seed_robots(db, started_at)
            config = ensure_simulation_config(db, resolved_settings, started_at)
            analytics = build_analytics(
                resolved_settings.demo_seed, resolved_settings.model_seed
            )
            generator = MockTelemetryGenerator(
                seed=config.seed,
                anchor_at=config.anchor_at,
                baselines=analytics.baselines,
            )
            provider = (
                MockTelemetryProvider(generator)
                if resolved_settings.telemetry_provider == "mock"
                else ExternalTelemetryProvider(resolved_settings)
            )
            assessment_service = AssessmentService(resolved_settings, analytics)
            runtime = AppRuntime(
                settings=resolved_settings,
                engine=engine,
                session_factory=session_factory,
                analytics=analytics,
                generator=generator,
                provider=provider,
                assessment_service=assessment_service,
            )
            app.state.runtime = runtime
            ensure_model_version(db, analytics, started_at)

            if provider.kind == "external":
                calibrated = calibrate_baselines_from_db(db, analytics, now=started_at)
                if calibrated:
                    logger.info(
                        "Field-calibrated baselines: %s",
                        ", ".join(sorted(calibrated)),
                    )
                refreshed = assessment_service.refresh_latest_assessments(db)
                if refreshed:
                    logger.info(
                        "Re-scored latest samples with %s: %s",
                        analytics.model_info.version,
                        ", ".join(sorted({item.robot_id for item in refreshed})),
                    )

            if provider.kind == "mock":
                telemetry_rows = int(
                    db.scalar(select(func.count(TelemetryRecord.id))) or 0
                )
                if telemetry_rows == 0:
                    logger.info("Empty database detected; generating mock history...")
                    generator = seed_demo_data(
                        db,
                        settings=resolved_settings,
                        analytics=analytics,
                        now=started_at,
                        wipe=False,
                    )
                    runtime.generator = generator
                    provider.generator = generator
                    logger.info(
                        "Mock dataset ready: %s telemetry rows",
                        db.scalar(select(func.count(TelemetryRecord.id))),
                    )
                else:
                    assessment_service.evaluate_all(
                        db, started_at, create_alerts=True, commit=True
                    )

            runner: SimulationRunner | None = None
            if (
                resolved_settings.sim_enabled
                and provider.kind == "mock"
                and runtime.generator is not None
            ):
                runner = SimulationRunner(runtime)
                runtime.runner = runner
                runner.start()
            logger.info(
                "Application ready (provider=%s, simulation_enabled=%s)",
                provider.kind,
                resolved_settings.sim_enabled and provider.kind == "mock",
            )

        try:
            yield
        finally:
            if runtime.runner is not None:
                await runtime.runner.stop()
            engine.dispose()
            logger.info("Application shutdown complete")

    app = FastAPI(
        title=resolved_settings.app_name,
        version="0.1.0",
        description=(
            "Digital twin, telemetry, anomaly detection, predictive-maintenance risk, "
            "and explainable AI APIs for seven myCobot 280 Pi robots. "
            "Telemetry is synthetic by default and must not be interpreted as physical hardware data."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": jsonable_encoder(exc.details),
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "Request validation failed.",
                    "details": jsonable_encoder(exc.errors()),
                }
            },
        )

    @app.exception_handler(HTTPException)
    async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": "http_error",
                    "message": str(exc.detail),
                    "details": None,
                }
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled request error on %s", request.url.path)
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "internal_error",
                    "message": "An unexpected server error occurred.",
                    "details": None,
                }
            },
        )

    prefix = resolved_settings.api_prefix
    app.include_router(health.router, prefix=prefix)
    app.include_router(robots.router, prefix=prefix)
    app.include_router(alerts.router, prefix=prefix)
    app.include_router(maintenance.router, prefix=prefix)
    app.include_router(simulation.router, prefix=prefix)
    app.include_router(integration.router, prefix=prefix)
    app.include_router(stream.router, prefix=prefix)

    @app.get("/", include_in_schema=False)
    def root() -> dict:
        return {
            "service": resolved_settings.app_name,
            "api_docs": "/docs",
            "health": f"{prefix}/health",
            "telemetry_disclaimer": "Synthetic mock telemetry by default; not physical robot data.",
        }

    return app


app = create_app()
