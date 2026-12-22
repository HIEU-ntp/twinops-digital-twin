from __future__ import annotations

from dataclasses import dataclass

from app.analytics.baselines import BaselineProfile, build_baselines
from app.analytics.model import AnomalyModelInfo, AnomalyScorer


@dataclass
class AnalyticsEngine:
    baselines: dict[str, BaselineProfile]
    scorer: AnomalyScorer

    @property
    def model_info(self) -> AnomalyModelInfo:
        return self.scorer.info

    def rebuild(self) -> None:
        """No-op hook for future model reload support."""


def build_analytics(seed: int, model_seed: int) -> AnalyticsEngine:
    baselines = build_baselines(seed)
    scorer = AnomalyScorer.train(baselines, seed=model_seed)
    return AnalyticsEngine(baselines=baselines, scorer=scorer)
