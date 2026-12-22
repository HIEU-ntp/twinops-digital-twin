"""One-shot external telemetry pull for the example HTTP adapter.

Usage (from backend/):
    python -m app.integrations.external_pull

The command requires DT_TELEMETRY_PROVIDER=external and a configured
DT_EXTERNAL_TELEMETRY_URL. It validates and persists records, then refreshes
assessments. Production integrations may instead call the ingestion endpoint
or write normalized records from a ROS 2 bridge / MQTT consumer.
"""

from __future__ import annotations

import asyncio


from app.analytics.engine import build_analytics
from app.core.config import Settings
from app.core.time import utcnow
from app.db.database import create_db_engine, create_session_factory, init_database
from app.db.models import Robot
from app.providers.external import ExternalTelemetryProvider
from app.services.assessments import AssessmentService
from app.services.ingestion import ingest_samples


async def main() -> None:
    settings = Settings()
    if settings.telemetry_provider != "external":
        raise SystemExit("Set DT_TELEMETRY_PROVIDER=external before running this command.")
    engine = create_db_engine(settings)
    init_database(engine)
    session_factory = create_session_factory(engine)
    provider = ExternalTelemetryProvider(settings)
    batch = await provider.fetch_normalized()
    with session_factory() as db:
        accepted, skipped, robot_ids = ingest_samples(db, batch.samples)
        analytics = build_analytics(settings.demo_seed, settings.model_seed)
        service = AssessmentService(settings, analytics)
        for robot_id in robot_ids:
            if db.get(Robot, robot_id) is not None:
                service.evaluate_robot(db, robot_id, utcnow(), create_alerts=True)
        db.commit()
        print(
            f"accepted={accepted} skipped_duplicates={skipped} "
            f"rejected={len(batch.rejected)} robots={','.join(robot_ids) or 'none'}"
        )
        for warning in batch.warnings:
            print(f"warning: {warning}")
    engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
