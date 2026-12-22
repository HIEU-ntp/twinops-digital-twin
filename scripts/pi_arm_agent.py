#!/usr/bin/env python3
"""Arm-side TwinOps agent for a myCobot on Raspberry Pi.

Reads joint angles over serial (pymycobot) and pushes:
  - component="arm" full telemetry to /api/integration/telemetry/ingest
  - high-rate joint poses to /api/integration/telemetry/pose

For composite Robot-03 run this on the arm Pi together with pi_agv_agent.py
on the AGV Pi; the backend merges component=arm and component=agv samples.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_PORT = os.environ.get("TWINOPS_SERIAL_PORT", "/dev/ttyAMA0")
DEFAULT_BAUD = int(os.environ.get("TWINOPS_BAUD", "1000000"))
DEFAULT_ROBOT_ID = os.environ.get("TWINOPS_ROBOT_ID", "Robot-01")
DEFAULT_INGEST_URL = os.environ.get("TWINOPS_INGEST_URL", "")
DEFAULT_POSE_URL = os.environ.get("TWINOPS_POSE_URL", "")
DEFAULT_INGEST_TOKEN = os.environ.get("TWINOPS_INGEST_TOKEN", "")

ROBOT_IDS = {"Robot-01", "Robot-02", "Robot-03"}


class ReadTimeoutError(Exception):
    """Raised when a serial read exceeds the hard timeout."""


def _alarm_handler(signum, frame):  # noqa: ARG001
    raise ReadTimeoutError("serial read exceeded time limit")


def read_with_timeout(seconds: float, function: Callable[..., Any], *args: Any) -> Any:
    if not hasattr(signal, "setitimer"):
        return function(*args)
    previous = signal.signal(signal.SIGALRM, _alarm_handler)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        return function(*args)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0.0)
        signal.signal(signal.SIGALRM, previous)


def load_robot_class() -> Tuple[Callable[..., Any], str]:
    errors: List[str] = []
    try:
        from pymycobot.mycobot280 import MyCobot280

        return MyCobot280, "MyCobot280"
    except ImportError as exc:
        errors.append(str(exc))
    try:
        from pymycobot import MyCobot280

        return MyCobot280, "MyCobot280"
    except ImportError as exc:
        errors.append(str(exc))
    try:
        from pymycobot.mycobot import MyCobot

        return MyCobot, "MyCobot"
    except ImportError as exc:
        errors.append(str(exc))
    raise SystemExit(
        "Cannot import pymycobot. Install it on the robot with: "
        "python3 -m pip install pymycobot\n" + "\n".join(errors)
    )


def is_six_numbers(value: Any) -> bool:
    return (
        isinstance(value, (list, tuple))
        and len(value) == 6
        and all(isinstance(item, (int, float)) for item in value)
    )


def finite_number(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def max_number(values: Any) -> Optional[float]:
    if not isinstance(values, (list, tuple)):
        return None
    numbers = [finite_number(item) for item in values]
    present = [number for number in numbers if number is not None]
    if not present:
        return None
    return max(present)


def call_with_retry(function: Callable[[], Any], attempts: int = 3, delay: float = 0.2) -> Any:
    last_error: Optional[Exception] = None
    for _ in range(attempts):
        try:
            return function()
        except ReadTimeoutError:
            raise
        except Exception as exc:
            last_error = exc
            time.sleep(delay)
    if last_error is not None:
        raise last_error
    return None


def collect_raw(robot: Any) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    calls: List[Tuple[str, Optional[Callable[[], Any]]]] = [
        ("angles", getattr(robot, "get_angles", None)),
        ("coords", getattr(robot, "get_coords", None)),
        ("servo_temps", getattr(robot, "get_servo_temps", None)),
        ("servo_currents", getattr(robot, "get_servo_currents", None)),
        ("servo_speeds", getattr(robot, "get_servo_speeds", None)),
    ]
    for name, function in calls:
        if function is None:
            result[name] = {"error": "method not available"}
            continue
        try:
            result[name] = call_with_retry(function)
        except Exception as exc:
            result[name] = {"error": str(exc)}
    return result


def derive_pose_url(ingest_url: str) -> str:
    suffix = "/telemetry/ingest"
    if ingest_url.endswith(suffix):
        return ingest_url[: -len(suffix)] + "/telemetry/pose"
    return ""


def build_pose_record(robot: Any, robot_id: str) -> Dict[str, Any]:
    angles = call_with_retry(robot.get_angles)
    if not is_six_numbers(angles):
        raise RuntimeError(f"get_angles did not return six numbers: {angles!r}")
    return {
        "robot_id": robot_id,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "joints": [float(value) for value in angles],
        "component": "arm",
        "mode": "UNKNOWN",
        "task": "idle",
        "connection_ok": True,
    }


def build_record(robot: Any, robot_id: str) -> Dict[str, Any]:
    record = build_pose_record(robot, robot_id)
    temperature_function = getattr(robot, "get_servo_temps", None)
    if temperature_function is not None:
        try:
            temperature = max_number(call_with_retry(temperature_function))
        except Exception:
            temperature = None
        if temperature is not None and temperature > 0:
            record["temperature_c"] = temperature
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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Read myCobot arm telemetry and push component=arm samples to TwinOps."
    )
    parser.add_argument("--port", default=DEFAULT_PORT, help="serial port, default /dev/ttyAMA0")
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD, help="serial baud, default 1000000")
    parser.add_argument("--robot-id", default=DEFAULT_ROBOT_ID, help="TwinOps robot ID, default Robot-01")
    parser.add_argument("--raw", action="store_true", help="print all readable raw values and exit")
    parser.add_argument("--post", action="store_true", help="push the normalized record to TwinOps")
    parser.add_argument("--url", default=DEFAULT_INGEST_URL, help="TwinOps ingest URL")
    parser.add_argument(
        "--pose-url",
        default=DEFAULT_POSE_URL,
        help="TwinOps pose stream ingest URL; defaults to --url with /telemetry/pose",
    )
    parser.add_argument("--token", default=DEFAULT_INGEST_TOKEN, help="TwinOps X-Ingest-Token")
    parser.add_argument(
        "--pose-hz",
        type=float,
        default=0.0,
        help="send joint poses at this rate for the live 3D twin; 0 disables pose streaming",
    )
    parser.add_argument(
        "--telemetry-interval",
        type=float,
        default=2.0,
        help="when pose streaming is enabled, persist full telemetry every N seconds",
    )
    parser.add_argument("--loop", type=float, default=0.0, help="repeat every N seconds; 0 means once")
    parser.add_argument("--timeout", type=float, default=5.0, help="HTTP timeout in seconds")
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="suppress successful per-sample logs; errors are still printed",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.robot_id not in ROBOT_IDS:
        print(f"robot_id must be one of {sorted(ROBOT_IDS)}", file=sys.stderr)
        return 2
    if args.loop < 0:
        print("--loop must be zero or positive", file=sys.stderr)
        return 2
    if args.pose_hz < 0:
        print("--pose-hz must be zero or positive", file=sys.stderr)
        return 2
    if args.telemetry_interval <= 0:
        print("--telemetry-interval must be positive", file=sys.stderr)
        return 2
    pose_url = args.pose_url or derive_pose_url(args.url)
    if args.pose_hz > 0 and args.post and not pose_url:
        print(
            "--pose-hz requires --pose-url or an ingest URL ending in /telemetry/ingest",
            file=sys.stderr,
        )
        return 2
    if args.post and not args.url:
        print("--post requires --url or TWINOPS_INGEST_URL", file=sys.stderr)
        return 2

    robot_class, _ = load_robot_class()
    robot = robot_class(args.port, args.baud)
    time.sleep(1.0)

    if args.raw:
        print(json.dumps(collect_raw(robot), indent=2, default=str))
        return 0

    if args.pose_hz > 0:
        pose_period = 1.0 / args.pose_hz
        read_timeout = 10.0
        next_pose = time.monotonic()
        next_telemetry = time.monotonic()
        last_success = time.monotonic()
        last_recreate = 0.0
        while True:
            now = time.monotonic()
            try:
                if now >= next_telemetry:
                    record = read_with_timeout(read_timeout, build_record, robot, args.robot_id)
                    last_success = time.monotonic()
                    if args.post:
                        status, response_body = post_record(
                            args.url, args.token, record, timeout=args.timeout
                        )
                        if not args.quiet or status >= 400:
                            print(
                                json.dumps(
                                    {
                                        "kind": "telemetry",
                                        "status": status,
                                        "request": record,
                                        "response": response_body,
                                    },
                                    indent=2,
                                )
                            )
                    elif not args.quiet:
                        print(json.dumps({"kind": "telemetry", "request": record}, indent=2))
                    next_telemetry = now + args.telemetry_interval
                elif now >= next_pose:
                    pose = read_with_timeout(read_timeout, build_pose_record, robot, args.robot_id)
                    last_success = time.monotonic()
                    if args.post:
                        status, response_body = post_record(
                            pose_url, args.token, pose, timeout=args.timeout
                        )
                        if not args.quiet or status >= 400:
                            print(
                                json.dumps(
                                    {
                                        "kind": "pose",
                                        "status": status,
                                        "request": pose,
                                        "response": response_body,
                                    },
                                    indent=2,
                                )
                            )
                    elif not args.quiet:
                        print(json.dumps({"kind": "pose", "request": pose}, indent=2))
                    next_pose = now + pose_period
            except Exception as exc:
                print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
                now = time.monotonic()
                next_pose = now + pose_period
                next_telemetry = now + args.telemetry_interval
                if now - last_recreate >= 15.0:
                    last_recreate = now
                    try:
                        robot = robot_class(args.port, args.baud)
                        time.sleep(1.0)
                        print(
                            json.dumps({"event": "serial_reconnected"}),
                            file=sys.stderr,
                        )
                    except Exception as recreate_exc:
                        print(
                            json.dumps(
                                {"error": f"serial reconnect failed: {recreate_exc}"}
                            ),
                            file=sys.stderr,
                        )
                if now - last_success >= 180.0:
                    print(
                        json.dumps(
                            {"error": "no successful read for 180s; exiting for systemd restart"}
                        ),
                        file=sys.stderr,
                    )
                    return 1
            sleep_for = min(next_pose, next_telemetry) - time.monotonic()
            if sleep_for > 0:
                time.sleep(sleep_for)

    while True:
        try:
            record = build_record(robot, args.robot_id)
            if args.post:
                status, response_body = post_record(
                    args.url, args.token, record, timeout=args.timeout
                )
                if not args.quiet or status >= 400:
                    print(
                        json.dumps(
                            {
                                "status": status,
                                "request": record,
                                "response": response_body,
                            },
                            indent=2,
                        )
                    )
            elif not args.quiet:
                print(json.dumps(record, indent=2))
        except Exception as exc:
            print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        if args.loop <= 0:
            return 0
        time.sleep(args.loop)


if __name__ == "__main__":
    raise SystemExit(main())
