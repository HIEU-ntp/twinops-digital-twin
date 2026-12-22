from __future__ import annotations

from typing import Any

import httpx

from app.core.config import Settings
from app.providers.base import TelemetryProvider
from app.providers.mapping import FieldMap, MappingError, NormalizedBatch, normalize_payload


class ExternalProviderError(RuntimeError):
    pass


class ExternalTelemetryProvider(TelemetryProvider):
    """Example adapter for an external telemetry owner.

    The adapter assumes a configurable HTTP endpoint returning JSON records.
    WebSocket, MQTT, ROS 2 bridge, or file-export adapters should expose the
    same normalized records to the ingestion service. No transport method is
    assumed by the rest of the application.
    """

    name = "External telemetry adapter"
    kind = "external"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.field_map = FieldMap.from_json(
            settings.external_field_map_json, settings.external_default_timezone
        )

    async def fetch_payload(self) -> Any:
        if not self.settings.external_telemetry_url:
            raise ExternalProviderError(
                "DT_EXTERNAL_TELEMETRY_URL is not configured for the external provider."
            )
        headers = {"Accept": "application/json"}
        if self.settings.external_api_key:
            headers["Authorization"] = f"Bearer {self.settings.external_api_key}"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(self.settings.external_telemetry_url, headers=headers)
                response.raise_for_status()
                return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ExternalProviderError(f"External telemetry fetch failed: {exc}") from exc

    async def fetch_normalized(self) -> NormalizedBatch:
        payload = await self.fetch_payload()
        try:
            return normalize_payload(payload, self.field_map)
        except MappingError as exc:
            raise ExternalProviderError(str(exc)) from exc

    async def health(self) -> dict:
        return {
            "provider": "external",
            "status": "configured" if self.settings.external_telemetry_url else "not_configured",
            "endpoint": self.settings.external_telemetry_url,
            "transport": "HTTP JSON adapter (example)",
            "field_map": self.field_map.fields,
        }
