from __future__ import annotations

import json
from datetime import datetime, timedelta
from statistics import median

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.analytics.engine import AnalyticsEngine
from app.analytics.features import extract_window_features
from app.analytics.risk import compute_risk, finalize_health
from app.analytics.xai import build_explanation, format_value
from app.core.config import Settings
from app.core.time import iso_utc, utcnow
from app.db.models import AnomalyAssessment, TelemetryRecord
from app.services.alerts import maybe_emit_alert


def _json_default(value):
    if isinstance(value, datetime):
        return iso_utc(value)
    raise TypeError(f"Object of type {type(value)} is not JSON serializable")


class AssessmentService:
    def __init__(self, settings: Settings, analytics: AnalyticsEngine) -> None:
        self.settings = settings
        self.analytics = analytics

    def _window_rows(
        self, db: Session, robot_id: str, timestamp: datetime
    ) -> list[TelemetryRecord]:
        start = timestamp - timedelta(minutes=self.settings.assessment_window_minutes)
        return list(
            db.scalars(
                select(TelemetryRecord)
                .where(
                    TelemetryRecord.robot_id == robot_id,
                    TelemetryRecord.timestamp >= start,
                    TelemetryRecord.timestamp <= timestamp,
                    # AGV-only rows carry placeholder joints; exclude from arm features.
                    TelemetryRecord.component != "agv",
                )
                .order_by(TelemetryRecord.timestamp.asc())
                .limit(400)
            ).all()
        )

    def _agv_window_rows(
        self, db: Session, robot_id: str, timestamp: datetime
    ) -> list[TelemetryRecord]:
        """Rows that carry mobile-base fields (dual-Pi agv rows or mock 'both')."""

        start = timestamp - timedelta(minutes=self.settings.assessment_window_minutes)
        return list(
            db.scalars(
                select(TelemetryRecord)
                .where(
                    TelemetryRecord.robot_id == robot_id,
                    TelemetryRecord.timestamp >= start,
                    TelemetryRecord.timestamp <= timestamp,
                    TelemetryRecord.component.in_(("agv", "both")),
                    (
                        TelemetryRecord.battery_pct.is_not(None)
                        | TelemetryRecord.nav_state.is_not(None)
                        | TelemetryRecord.lidar_ok.is_not(None)
                        | TelemetryRecord.classification_label.is_not(None)
                    ),
                )
                .order_by(TelemetryRecord.timestamp.asc())
                .limit(400)
            ).all()
        )

    def _fleet_interval(
        self, db: Session, start: datetime, end: datetime
    ) -> float | None:
        """Estimate the fleet-wide acquisition cadence in the analysis window.

        Using samples from all fleet robots avoids mistaking a single robot's
        dropped records for a change in sampling cadence.
        """

        timestamps = list(
            db.scalars(
                select(TelemetryRecord.timestamp)
                .where(
                    TelemetryRecord.timestamp >= start,
                    TelemetryRecord.timestamp <= end,
                    TelemetryRecord.component != "agv",
                )
                .distinct()
                .order_by(TelemetryRecord.timestamp.asc())
            ).all()
        )
        deltas = [
            (timestamps[index + 1] - timestamps[index]).total_seconds()
            for index in range(len(timestamps) - 1)
            if (timestamps[index + 1] - timestamps[index]).total_seconds() > 0
        ]
        if not deltas:
            return None
        return float(median(deltas))

    def _anomaly_frequency(
        self, db: Session, robot_id: str, timestamp: datetime, threshold: float
    ) -> tuple[float, bool, int]:
        cutoff = timestamp - timedelta(hours=24)
        rows = db.execute(
            select(
                func.count(AnomalyAssessment.id),
                func.sum(
                    case(
                        (AnomalyAssessment.anomaly_score >= threshold, 1),
                        else_=0,
                    )
                ),
            ).where(
                AnomalyAssessment.robot_id == robot_id,
                AnomalyAssessment.timestamp >= cutoff,
                AnomalyAssessment.timestamp < timestamp,
                AnomalyAssessment.model_version == self.analytics.model_info.version,
            )
        ).one()
        total = int(rows[0] or 0)
        flagged = int(rows[1] or 0)
        if total < 3:
            return 0.0, False, total
        return flagged / total, True, total

    def _onset(
        self, db: Session, robot_id: str, timestamp: datetime
    ) -> datetime | None:
        cutoff = timestamp - timedelta(hours=24)
        return db.scalar(
            select(func.min(AnomalyAssessment.timestamp)).where(
                AnomalyAssessment.robot_id == robot_id,
                AnomalyAssessment.timestamp >= cutoff,
                AnomalyAssessment.timestamp < timestamp,
                AnomalyAssessment.model_version == self.analytics.model_info.version,
                (
                    (AnomalyAssessment.anomaly_score >= self.settings.anomaly_threshold)
                    | (
                        AnomalyAssessment.maintenance_risk_score
                        >= self.settings.risk_medium_threshold
                    )
                ),
            )
        )

    def evaluate_robot(
        self,
        db: Session,
        robot_id: str,
        timestamp: datetime | None = None,
        *,
        create_alerts: bool = True,
        commit: bool = False,
    ) -> AnomalyAssessment | None:
        timestamp = timestamp or utcnow()
        baseline = self.analytics.baselines.get(robot_id)
        if baseline is None:
            return None
        window_start = timestamp - timedelta(minutes=self.settings.assessment_window_minutes)
        rows = self._window_rows(db, robot_id, timestamp)
        if len(rows) < 2:
            return None

        fleet_interval = self._fleet_interval(db, window_start, timestamp)
        agv_rows = self._agv_window_rows(db, robot_id, timestamp)
        features = extract_window_features(
            rows,
            baseline,
            expected_interval_seconds=fleet_interval,
            window_start=window_start,
            window_end=timestamp,
            agv_rows=agv_rows,
        )
        anomaly_score, imputation_warnings = self.analytics.scorer.score(
            features.observations
        )
        anomaly_frequency, frequency_available, assessment_count = self._anomaly_frequency(
            db, robot_id, timestamp, self.settings.anomaly_threshold
        )
        risk = compute_risk(
            features=features,
            baseline=baseline,
            anomaly_frequency=anomaly_frequency,
            anomaly_assessments_available=frequency_available,
            medium_threshold=self.settings.risk_medium_threshold,
            high_threshold=self.settings.risk_high_threshold,
        )
        gap_value = features.value("data_gap_rate") or 0.0
        comm_value = features.value("comm_failure_rate") or 0.0
        health_score = finalize_health(
            risk_score=risk.score,
            anomaly_score=anomaly_score,
            data_gap_rate=gap_value,
            comm_failure_rate=comm_value,
        )

        onset = self._onset(db, robot_id, timestamp)
        currently_abnormal = (
            anomaly_score >= self.settings.anomaly_threshold
            or risk.score >= self.settings.risk_medium_threshold
        )
        if currently_abnormal and onset is None:
            onset = timestamp

        contributions = self.analytics.scorer.contributions(
            features.observations, anomaly_score
        )
        explanation = build_explanation(
            robot_id=robot_id,
            timestamp=timestamp,
            anomaly_score=anomaly_score,
            anomaly_threshold=self.settings.anomaly_threshold,
            risk_result=risk,
            health_score=health_score,
            features=features,
            anomaly_contributions=contributions,
            anomaly_frequency=anomaly_frequency,
            onset_at=onset,
            data_source=rows[-1].data_source,
            sample_count=len(rows),
        )
        warnings = explanation["data_warnings"]
        for warning in imputation_warnings:
            if warning not in warnings:
                warnings.append(warning)

        assessment = AnomalyAssessment(
            robot_id=robot_id,
            timestamp=timestamp,
            anomaly_score=round(anomaly_score, 1),
            anomaly_threshold=self.settings.anomaly_threshold,
            anomaly_flag=anomaly_score >= self.settings.anomaly_threshold,
            maintenance_risk_score=risk.score,
            risk_category=risk.category,
            health_score=health_score,
            anomaly_frequency=round(anomaly_frequency, 4),
            features_json=json.dumps(
                {key: obs.as_dict() for key, obs in features.observations.items()}
            ),
            feature_availability_json=json.dumps(features.availability),
            risk_components_json=json.dumps(risk.components),
            anomaly_contributions_json=json.dumps(contributions),
            risk_contributions_json=json.dumps(
                [
                    {
                        "key": component["key"],
                        "label": component["label"],
                        "contribution": component["contribution"],
                    }
                    for component in risk.components
                ]
            ),
            explanation_json=json.dumps(explanation, default=_json_default),
            explanation_text=explanation["narrative"],
            recommended_actions_json=json.dumps(explanation["recommended_inspection"]),
            data_warnings_json=json.dumps(warnings),
            onset_at=onset,
            sample_count=len(rows),
            model_version=self.analytics.model_info.version,
            data_source=rows[-1].data_source,
        )
        db.add(assessment)

        if create_alerts:
            self._emit_alerts(
                db=db,
                assessment=assessment,
                explanation=explanation,
                features=features,
                risk=risk,
                timestamp=timestamp,
            )
        db.flush()
        if commit:
            db.commit()
            db.refresh(assessment)
        return assessment

    def _emit_alerts(
        self,
        *,
        db: Session,
        assessment: AnomalyAssessment,
        explanation: dict,
        features,
        risk,
        timestamp: datetime,
    ) -> None:
        robot_id = assessment.robot_id
        cooldown = self.settings.alert_cooldown_minutes
        top_available = [
            item
            for item in explanation["top_features"]
            if item["available"] and (item["anomaly_contribution_pct"] or 0) > 0
        ]
        driver_text = ""
        if top_available:
            driver = top_available[0]
            driver_text = (
                f" Largest feature contribution: {driver['label']} "
                f"({format_value(driver['observed'], driver['unit'])} vs baseline "
                f"{format_value(driver['reference'], driver['unit'])})."
            )

        if assessment.anomaly_score >= self.settings.anomaly_threshold:
            driver_key = top_available[0]["key"] if top_available else None
            data_driven = driver_key in {
                "latency_mean_ms",
                "comm_failure_rate",
                "data_gap_rate",
            }
            severity = (
                "critical"
                if assessment.anomaly_score >= 85 and not data_driven
                else "warning"
            )
            maybe_emit_alert(
                db,
                robot_id=robot_id,
                severity=severity,
                source="anomaly",
                title="Anomaly score above threshold",
                message=(
                    f"{explanation['detected']}{driver_text} "
                    "Review the XAI explanation before assigning a physical cause."
                ),
                dedupe_key=f"anomaly:{robot_id}",
                triggered_at=timestamp,
                cooldown_minutes=cooldown,
            )

        if assessment.risk_category == "High":
            top_risk = [
                component
                for component in risk.components
                if component["available"] and (component["contribution"] or 0) > 0
            ][:2]
            risk_text = ", ".join(
                f"{component['label']} ({component['contribution']:.1f} points)"
                for component in top_risk
            )
            severity = "critical" if assessment.maintenance_risk_score >= 85 else "warning"
            maybe_emit_alert(
                db,
                robot_id=robot_id,
                severity=severity,
                source="maintenance_risk",
                title="High maintenance risk",
                message=(
                    f"Transparent risk score {assessment.maintenance_risk_score:.1f}/100 "
                    f"(High). Leading available components: {risk_text or 'none'}. "
                    "This is an inspection priority, not a failure probability."
                ),
                dedupe_key=f"risk-high:{robot_id}",
                triggered_at=timestamp,
                cooldown_minutes=cooldown,
            )

        comm_value = features.value("comm_failure_rate")
        if comm_value is not None and comm_value >= 0.08:
            maybe_emit_alert(
                db,
                robot_id=robot_id,
                severity="warning",
                source="communication",
                title="Communication failures detected",
                message=(
                    f"Connection failure rate {comm_value * 100:.1f}% across "
                    f"{features.sample_count} samples. Check the network link, ROS 2 bridge, "
                    "or telemetry collector separately from robot hardware."
                ),
                dedupe_key=f"communication:{robot_id}",
                triggered_at=timestamp,
                cooldown_minutes=cooldown,
            )

        gap_value = features.value("data_gap_rate")
        if gap_value is not None and gap_value >= 0.25:
            maybe_emit_alert(
                db,
                robot_id=robot_id,
                severity="info",
                source="data_quality",
                title="Telemetry gaps detected",
                message=(
                    f"Estimated data gap {gap_value * 100:.1f}% in the analysis window. "
                    "Verify the ingestion pipeline and timestamps before diagnosing the robot."
                ),
                dedupe_key=f"data-gap:{robot_id}",
                triggered_at=timestamp,
                cooldown_minutes=cooldown,
            )

        # Mobile-base (myAGV) alerts — only when AGV signals are present.
        battery_min = features.observed("agv_battery_pct")
        if battery_min is not None and battery_min < 0.20:
            maybe_emit_alert(
                db,
                robot_id=robot_id,
                severity="warning",
                source="agv_battery",
                title="AGV battery low",
                message=(
                    f"Minimum myAGV battery in the window is {battery_min * 100:.0f}% "
                    "(below 20%). Dock or charge the mobile base before further "
                    "autonomous navigation."
                ),
                dedupe_key=f"agv-battery:{robot_id}",
                triggered_at=timestamp,
                cooldown_minutes=cooldown,
            )

        lidar_rate = features.value("agv_lidar_failure_rate")
        if lidar_rate is not None and lidar_rate >= 0.15:
            maybe_emit_alert(
                db,
                robot_id=robot_id,
                severity="warning",
                source="agv_lidar",
                title="AGV lidar failures detected",
                message=(
                    f"Lidar failure rate {lidar_rate * 100:.1f}% across the analysis "
                    "window. Inspect the sensor window, power, and connector; "
                    "localization may be degraded."
                ),
                dedupe_key=f"agv-lidar:{robot_id}",
                triggered_at=timestamp,
                cooldown_minutes=cooldown,
            )

        nav_rate = features.value("agv_nav_fault_rate")
        if nav_rate is not None and nav_rate >= 0.20:
            maybe_emit_alert(
                db,
                robot_id=robot_id,
                severity="warning",
                source="agv_nav",
                title="AGV navigation faults detected",
                message=(
                    f"Navigation fault rate {nav_rate * 100:.1f}% (error/stuck/blocked "
                    "states). Review path, odometry, and localization logs before "
                    "resuming auto mode."
                ),
                dedupe_key=f"agv-nav:{robot_id}",
                triggered_at=timestamp,
                cooldown_minutes=cooldown,
            )

    def refresh_latest_assessments(
        self,
        db: Session,
        *,
        create_alerts: bool = False,
        commit: bool = True,
    ) -> list[AnomalyAssessment]:
        """Re-score the latest stored sample with the current model version.

        Used after startup calibration so a model/feature change does not leave
        an old score visible indefinitely. Alerts are disabled by default because
        the source sample may be historical.
        """

        refreshed: list[AnomalyAssessment] = []
        for robot_id in self.analytics.baselines:
            latest_row = db.scalar(
                select(TelemetryRecord)
                .where(
                    TelemetryRecord.robot_id == robot_id,
                    TelemetryRecord.component != "agv",
                )
                .order_by(TelemetryRecord.timestamp.desc())
                .limit(1)
            )
            if latest_row is None:
                continue
            latest_current = db.scalar(
                select(AnomalyAssessment)
                .where(
                    AnomalyAssessment.robot_id == robot_id,
                    AnomalyAssessment.model_version == self.analytics.model_info.version,
                )
                .order_by(AnomalyAssessment.timestamp.desc())
                .limit(1)
            )
            if latest_current is not None and latest_current.timestamp >= latest_row.timestamp:
                continue
            assessment = self.evaluate_robot(
                db,
                robot_id,
                latest_row.timestamp + timedelta(seconds=1),
                create_alerts=create_alerts,
                commit=False,
            )
            if assessment is not None:
                refreshed.append(assessment)
        if commit:
            db.commit()
        return refreshed

    def evaluate_all(
        self,
        db: Session,
        timestamp: datetime | None = None,
        *,
        create_alerts: bool = True,
        commit: bool = True,
    ) -> list[AnomalyAssessment]:
        now = timestamp or utcnow()
        evaluations = [
            self.evaluate_robot(
                db,
                robot_id,
                now,
                create_alerts=create_alerts,
                commit=False,
            )
            for robot_id in self.analytics.baselines
        ]
        if commit:
            db.commit()
        return [assessment for assessment in evaluations if assessment is not None]
