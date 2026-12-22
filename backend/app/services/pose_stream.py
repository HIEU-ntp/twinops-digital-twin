from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from threading import Lock

from app.core.time import iso_utc
from app.providers.base import TelemetrySample


@dataclass(frozen=True)
class LivePose:
    """Latest joint pose received from the physical arm.

    This is intentionally ephemeral: high-rate poses are not written to SQLite.
    They are broadcast to the twin and periodically persisted through the normal
    telemetry ingestion path.
    """

    robot_id: str
    timestamp: datetime
    joints: tuple[float, float, float, float, float, float]
    connection_ok: bool
    mode: str
    task: str
    data_source: str

    @classmethod
    def from_sample(cls, sample: TelemetrySample) -> "LivePose":
        return cls(
            robot_id=sample.robot_id,
            timestamp=sample.timestamp,
            joints=sample.joints,
            connection_ok=sample.connection_ok,
            mode=sample.mode,
            task=sample.task,
            data_source=sample.data_source,
        )

    def as_event(self) -> dict:
        return {
            "robot_id": self.robot_id,
            "timestamp": iso_utc(self.timestamp),
            "j1": self.joints[0],
            "j2": self.joints[1],
            "j3": self.joints[2],
            "j4": self.joints[3],
            "j5": self.joints[4],
            "j6": self.joints[5],
            "connection_ok": self.connection_ok,
            "mode": self.mode,
            "task": self.task,
            "data_source": self.data_source,
        }


class PoseHub:
    """Thread-safe in-memory store for the latest pose per robot."""

    def __init__(self) -> None:
        self._latest: dict[str, LivePose] = {}
        self._lock = Lock()

    def update(self, pose: LivePose) -> bool:
        """Store a pose if it is newer than the current one.

        Returns True when the hub changed. Out-of-order samples are ignored so
        a delayed retry cannot make the 3D arm jump backwards.
        """

        with self._lock:
            current = self._latest.get(pose.robot_id)
            if current is not None and pose.timestamp <= current.timestamp:
                return False
            self._latest[pose.robot_id] = pose
            return True

    def get(self, robot_id: str) -> LivePose | None:
        with self._lock:
            return self._latest.get(robot_id)

    def latest_timestamp(self, robot_id: str) -> datetime | None:
        with self._lock:
            pose = self._latest.get(robot_id)
            return pose.timestamp if pose else None
