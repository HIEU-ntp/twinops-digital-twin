from __future__ import annotations

import json

from app.db.models import AnomalyAssessment
from app.schemas.api import AlertOut, ExplanationOut, MaintenanceOut, TrendPointOut


def explanation_from_assessment(assessment: AnomalyAssessment) -> ExplanationOut:
    data = json.loads(assessment.explanation_json)
    data["id"] = assessment.id
    return ExplanationOut.model_validate(data)


def trend_point(assessment: AnomalyAssessment) -> TrendPointOut:
    return TrendPointOut(
        timestamp=assessment.timestamp,
        anomaly_score=assessment.anomaly_score,
        maintenance_risk_score=assessment.maintenance_risk_score,
        risk_category=assessment.risk_category,
        health_score=assessment.health_score,
    )


def alert_out(alert) -> AlertOut:
    return AlertOut.model_validate(alert)


def maintenance_out(event) -> MaintenanceOut:
    return MaintenanceOut.model_validate(event)
