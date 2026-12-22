from __future__ import annotations

from app.providers.base import TelemetryProvider
from app.simulator.generator import MockTelemetryGenerator


class MockTelemetryProvider(TelemetryProvider):
    name = "Mock telemetry simulator"
    kind = "mock"

    def __init__(self, generator: MockTelemetryGenerator) -> None:
        self.generator = generator

    async def health(self) -> dict:
        return {
            "provider": "mock",
            "status": "ok",
            "seed": self.generator.seed,
            "anchor_at": self.generator.anchor_at,
            "detail": "Deterministic synthetic telemetry; no physical robot connection.",
        }
