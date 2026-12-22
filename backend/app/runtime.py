from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from threading import Lock
from typing import TYPE_CHECKING

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.analytics.engine import AnalyticsEngine
from app.core.config import Settings
from app.providers.base import TelemetryProvider
from app.services.pose_stream import PoseHub
from app.simulator.generator import MockTelemetryGenerator

if TYPE_CHECKING:
    from app.services.assessments import AssessmentService
    from app.services.simulation import SimulationRunner


@dataclass
class AppRuntime:
    settings: Settings
    engine: Engine
    session_factory: sessionmaker[Session]
    analytics: AnalyticsEngine
    generator: MockTelemetryGenerator | None
    provider: TelemetryProvider
    assessment_service: "AssessmentService"
    pose_hub: PoseHub = field(default_factory=PoseHub)
    assessment_gate: Lock = field(default_factory=Lock)
    last_external_assessment_at: datetime | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    runner: "SimulationRunner | None" = None
    runner_task: asyncio.Task | None = None
