from __future__ import annotations

import hmac
from typing import Any

from fastapi import APIRouter, Body, Depends, Header
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_runtime
from app.core.exceptions import ConflictError, UnauthorizedError, ValidationAppError
from app.core.time import utcnow
from app.providers.external import ExternalTelemetryProvider
from app.providers.mapping import MappingError, normalize_payload
from app.runtime import AppRuntime
from app.schemas.api import IngestResponse, PoseIngestResponse
from app.services.baseline_calibration import calibrate_baselines_from_db
from app.services.ingestion import ingest_samples
from app.services.pose_stream import LivePose

router = APIRouter(prefix="/integration", tags=["integration"])


def _authorize(runtime: AppRuntime, token: str | None) -> ExternalTelemetryProvider:
    if runtime.provider.kind != "external":
        raise ConflictError(
            "External ingestion is disabled while the mock telemetry provider is selected."
        )
    if runtime.settings.ingest_token and not (
        token and hmac.compare_digest(token, runtime.settings.ingest_token)
    ):
        raise UnauthorizedError("A valid X-Ingest-Token header is required.")
    provider = runtime.provider
    if not isinstance(provider, ExternalTelemetryProvider):
        raise ConflictError("The configured provider does not expose an external field map.")
    return provider


def _normalize(payload: Any, provider: ExternalTelemetryProvider):
    try:
        return normalize_payload(payload, provider.field_map)
    except MappingError as exc:
        raise ValidationAppError(str(exc)) from exc


def _maybe_evaluate(db: Session, runtime: AppRuntime) -> bool:
    """Throttle full-window assessments for high-rate external ingestion."""

    now = utcnow()
    interval = runtime.settings.external_assessment_interval_seconds
    with runtime.assessment_gate:
        last = runtime.last_external_assessment_at
        if last is not None and (now - last).total_seconds() < interval:
            return False
        runtime.assessment_service.evaluate_all(db, now, create_alerts=True, commit=True)
        runtime.last_external_assessment_at = now
        return True


@router.post("/telemetry/ingest", response_model=IngestResponse)
def ingest_external_telemetry(
    payload: Any = Body(...),
    x_ingest_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> IngestResponse:
    """Persist normalized telemetry and refresh scored assessments.

    This endpoint is enabled only when DT_TELEMETRY_PROVIDER=external. High-rate
    pose updates should use `/telemetry/pose`; this endpoint is for the lower-rate
    samples that should be stored, scored, and shown in history.
    """

    provider = _authorize(runtime, x_ingest_token)
    batch = _normalize(payload, provider)
    for sample in batch.samples:
        # AGV-only rows carry placeholder zero joints and must not overwrite
        # the arm's live pose (otherwise the 3D twin snaps to zero every post).
        if sample.component == "agv":
            continue
        runtime.pose_hub.update(LivePose.from_sample(sample))
    accepted, skipped, robot_ids = ingest_samples(db, batch.samples)
    assessed = _maybe_evaluate(db, runtime) if accepted else False
    warnings = [*batch.warnings]
    if accepted and assessed:
        warnings.append("Assessments were refreshed for ingested telemetry.")
    elif accepted:
        warnings.append(
            "Telemetry was stored; assessments are throttled to the configured interval."
        )
    return IngestResponse(
        accepted=accepted,
        skipped_duplicates=skipped,
        rejected=batch.rejected,
        warnings=warnings,
        robots_updated=robot_ids,
    )


@router.post("/telemetry/pose", response_model=PoseIngestResponse)
def ingest_external_pose(
    payload: Any = Body(...),
    x_ingest_token: str | None = Header(default=None),
    runtime: AppRuntime = Depends(get_runtime),
) -> PoseIngestResponse:
    """Update the in-memory live pose without writing every frame to SQLite.

    The Pi agent sends joint angles here at 10 Hz. The normal ingest endpoint is
    still used at a lower rate for persistence, history, and assessments.
    """

    provider = _authorize(runtime, x_ingest_token)
    batch = _normalize(payload, provider)
    robot_ids: set[str] = set()
    accepted = 0
    for sample in batch.samples:
        if sample.component == "agv":
            continue
        if runtime.pose_hub.update(LivePose.from_sample(sample)):
            accepted += 1
            robot_ids.add(sample.robot_id)
    return PoseIngestResponse(
        accepted=accepted,
        rejected=batch.rejected,
        warnings=batch.warnings,
        robots_updated=sorted(robot_ids),
    )


@router.post("/baselines/recalibrate")
def recalibrate_external_baselines(
    x_ingest_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> dict:
    """Recalibrate field baselines from stored external telemetry.

    Run this after mounting or removing an end effector, then restart the
    assessment path or wait for the next throttled assessment.
    """

    _authorize(runtime, x_ingest_token)
    calibrated = calibrate_baselines_from_db(db, runtime.analytics)
    return {
        "calibrated": [
            {
                "robot_id": robot_id,
                "configuration_id": baseline.configuration_id,
                "tool_id": baseline.tool_id,
                "baseline_source": baseline.baseline_source,
                "temperature_mean_c": round(baseline.temperature_mean_c, 3),
                "temperature_std_c": round(baseline.temperature_std_c, 3),
                "calibration_samples": baseline.calibration_samples,
                "calibrated_at": baseline.calibrated_at,
            }
            for robot_id, baseline in calibrated.items()
        ],
        "message": "Baselines calibrated from stored external telemetry.",
    }
