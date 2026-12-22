from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.api.deps import get_runtime
from app.core.exceptions import NotFoundError
from app.domain.constants import ROBOT_BY_ID
from app.runtime import AppRuntime

router = APIRouter(prefix="/stream", tags=["stream"])

HEARTBEAT_SECONDS = 15.0
POLL_SECONDS = 0.05


@router.get("/robots/{robot_id}")
async def stream_robot_pose(
    robot_id: str,
    request: Request,
    runtime: AppRuntime = Depends(get_runtime),
) -> StreamingResponse:
    """Server-Sent Events stream with the latest live joint pose.

    This endpoint is read-only and intentionally separate from the scored
    telemetry endpoint. A high-rate pose stream must not trigger database writes
    or anomaly assessments for every frame.
    """

    if robot_id not in ROBOT_BY_ID:
        raise NotFoundError(f"Robot {robot_id} was not found.")

    async def events():
        last_timestamp = None
        last_emit = asyncio.get_running_loop().time()
        yield "retry: 1000\n\n"
        while True:
            if await request.is_disconnected():
                break
            pose = runtime.pose_hub.get(robot_id)
            now = asyncio.get_running_loop().time()
            if pose is not None and pose.timestamp != last_timestamp:
                last_timestamp = pose.timestamp
                last_emit = now
                payload = json.dumps(pose.as_event(), separators=(",", ":"))
                yield f"event: pose\ndata: {payload}\n\n"
            elif now - last_emit >= HEARTBEAT_SECONDS:
                last_emit = now
                yield ": keep-alive\n\n"
            await asyncio.sleep(POLL_SECONDS)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
