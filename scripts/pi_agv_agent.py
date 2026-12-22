#!/usr/bin/env python3
"""AGV-side TwinOps agent for a myAGV on Raspberry Pi.

Reads the AGV serial frame protocol (FE FE … 29 bytes @115200) and pushes
component="agv" samples to TwinOps. No joints are sent; the backend stores
placeholder zeros and merges with component=arm rows for Robot-03.

Frame layout (payload after FE FE header):
  b[0] vx  = (b[0]-128)*0.01 m/s
  b[1] vy  = (b[1]-128)*0.01 m/s
  b[2] vth = (b[2]-128)*0.01 rad/s
  checksum: sum(payload[:26]) & 0xFF == payload[26]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

try:
    import serial
except ImportError as exc:  # pragma: no cover
    raise SystemExit(
        "pyserial is required: python3 -m pip install pyserial\n" + str(exc)
    )

DEFAULT_PORT = os.environ.get("TWINOPS_AGV_SERIAL_PORT", "/dev/ttyAMA2")
DEFAULT_BAUD = int(os.environ.get("TWINOPS_AGV_BAUD", "115200"))
DEFAULT_ROBOT_ID = os.environ.get("TWINOPS_ROBOT_ID", "Robot-03")
DEFAULT_INGEST_URL = os.environ.get("TWINOPS_INGEST_URL", "")
DEFAULT_INGEST_TOKEN = os.environ.get("TWINOPS_INGEST_TOKEN", "")

ROBOT_IDS = {"Robot-01", "Robot-02", "Robot-03"}
FRAME_HEADER = b"\xfe\xfe"
FRAME_LEN = 29


def decode_frame(raw: bytes) -> Optional[Dict[str, float]]:
    """Decode one AGV frame; returns motion fields or None if invalid."""
    if len(raw) < FRAME_LEN or raw[:2] != FRAME_HEADER:
        return None
    payload = raw[2:29]
    if len(payload) < 27:
        return None
    if (sum(payload[:26]) & 0xFF) != payload[26]:
        return None
    vx = (payload[0] - 128) * 0.01
    vy = (payload[1] - 128) * 0.01
    vth = (payload[2] - 128) * 0.01
    # accel/gyro: u16 big-endian around 10000 → m/s² / rad/s (best-effort)
    def u16(offset: int) -> int:
        return (payload[offset] << 8) | payload[offset + 1]

    ax = (u16(3) - 10000) / 1000.0
    ay = (u16(5) - 10000) / 1000.0
    az = (u16(7) - 10000) / 1000.0
    return {
        "vx": vx,
        "vy": vy,
        "vth": vth,
        "ax": ax,
        "ay": ay,
        "az": az,
    }


class PoseIntegrator:
    """Dead-reckon x/y/yaw from body-frame velocities (odom stand-in)."""

    def __init__(self) -> None:
        self.x = 0.0
        self.y = 0.0
        self.yaw = 0.0
        self._last_t: Optional[float] = None

    def update(self, vx: float, vy: float, vth: float, now: Optional[float] = None) -> None:
        t = now if now is not None else time.monotonic()
        if self._last_t is None:
            self._last_t = t
            return
        dt = t - self._last_t
        self._last_t = t
        if dt <= 0 or dt > 1.0:
            return
        # Body → world (yaw rotates body x toward world x)
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        self.x += (vx * c - vy * s) * dt
        self.y += (vx * s + vy * c) * dt
        self.yaw = (self.yaw + vth * dt + math.pi) % (2 * math.pi) - math.pi


def build_agv_record(
    motion: Dict[str, float],
    integrator: PoseIntegrator,
    robot_id: str,
    *,
    battery_pct: Optional[float] = None,
    nav_state: Optional[str] = None,
    charging: Optional[bool] = None,
    lidar_ok: Optional[bool] = None,
) -> Dict[str, Any]:
    speed = math.hypot(motion.get("vx", 0.0), motion.get("vy", 0.0))
    if nav_state is None:
        nav_state = "navigating" if speed > 0.02 else "idle"
    record: Dict[str, Any] = {
        "robot_id": robot_id,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        # No joints on the AGV Pi — backend accepts zeros for component=agv.
        "component": "agv",
        "pose_x_m": round(integrator.x, 3),
        "pose_y_m": round(integrator.y, 3),
        "pose_yaw_rad": round(integrator.yaw, 4),
        "linear_speed_m_s": round(speed, 3),
        "angular_speed_rad_s": round(motion.get("vth", 0.0), 3),
        "nav_state": nav_state,
        "connection_ok": True,
        "mode": "AUTO",
        "task": "transport",
    }
    if battery_pct is not None:
        record["battery_pct"] = battery_pct
    if charging is not None:
        record["charging"] = charging
    if lidar_ok is not None:
        record["lidar_ok"] = lidar_ok
    return record


def post_record(url: str, token: str, record: Dict[str, Any], timeout: float = 5.0) -> Tuple[int, str]:
    body = json.dumps({"records": [record]}).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Ingest-Token"] = token
    request = Request(url, data=body, headers=headers, method="POST")
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", errors="replace")
    except HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")
    except URLError as exc:
        raise RuntimeError(f"Cannot reach {url}: {exc.reason}") from exc


def read_frame(ser: "serial.Serial", read_timeout: float = 2.0) -> Optional[Dict[str, float]]:
    """Read until a valid frame or timeout."""
    deadline = time.monotonic() + read_timeout
    buf = bytearray()
    while time.monotonic() < deadline:
        chunk = ser.read(1)
        if not chunk:
            continue
        buf.extend(chunk)
        # Resync on header
        while len(buf) >= 2 and not (buf[0] == 0xFE and buf[1] == 0xFE):
            del buf[0]
        if len(buf) >= FRAME_LEN:
            frame = bytes(buf[:FRAME_LEN])
            del buf[:FRAME_LEN]
            motion = decode_frame(frame)
            if motion is not None:
                return motion
    return None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Read myAGV serial telemetry and push component=agv samples to TwinOps."
    )
    parser.add_argument("--port", default=DEFAULT_PORT)
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD)
    parser.add_argument("--robot-id", default=DEFAULT_ROBOT_ID)
    parser.add_argument("--url", default=DEFAULT_INGEST_URL, help="TwinOps ingest URL")
    parser.add_argument("--token", default=DEFAULT_INGEST_TOKEN)
    parser.add_argument("--interval", type=float, default=2.0, help="POST every N seconds")
    parser.add_argument("--loop", type=float, default=0.0, help="0 = run forever")
    parser.add_argument("--timeout", type=float, default=5.0, help="HTTP timeout")
    parser.add_argument("--raw", action="store_true", help="print one decoded frame and exit")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--battery", type=float, default=None, help="override battery_pct")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.robot_id not in ROBOT_IDS:
        print(f"robot_id must be one of {sorted(ROBOT_IDS)}", file=sys.stderr)
        return 2
    if not args.url and not args.raw:
        print("--url or TWINOPS_INGEST_URL is required unless --raw", file=sys.stderr)
        return 2

    try:
        ser = serial.Serial(args.port, args.baud, timeout=0.2)
    except Exception as exc:
        print(f"Cannot open {args.port}: {exc}", file=sys.stderr)
        return 1
    time.sleep(0.3)
    ser.reset_input_buffer()

    integrator = PoseIntegrator()

    if args.raw:
        motion = read_frame(ser, read_timeout=3.0)
        print(json.dumps(motion, indent=2) if motion else json.dumps({"error": "no frame"}))
        return 0 if motion else 1

    next_post = time.monotonic()
    last_motion: Dict[str, float] = {"vx": 0.0, "vy": 0.0, "vth": 0.0}
    cycles = 0
    while True:
        try:
            motion = read_frame(ser, read_timeout=1.0)
            if motion:
                last_motion = motion
                integrator.update(motion["vx"], motion["vy"], motion["vth"])
            now = time.monotonic()
            if now >= next_post:
                record = build_agv_record(
                    last_motion,
                    integrator,
                    args.robot_id,
                    battery_pct=args.battery,
                )
                if args.url:
                    status, body = post_record(args.url, args.token, record, timeout=args.timeout)
                    if not args.quiet or status >= 400:
                        print(
                            json.dumps(
                                {"kind": "agv", "status": status, "request": record, "response": body},
                                indent=2,
                            )
                        )
                elif not args.quiet:
                    print(json.dumps(record, indent=2))
                next_post = now + args.interval
                cycles += 1
        except Exception as exc:
            print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
            # Transient network/backend errors must not stop a continuous run.
            time.sleep(1.0)
        if args.loop > 0 and cycles * args.interval >= args.loop:
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
