from __future__ import annotations

from collections.abc import Generator

from fastapi import Request
from sqlalchemy.orm import Session

from app.runtime import AppRuntime


def get_runtime(request: Request) -> AppRuntime:
    return request.app.state.runtime


def get_db(request: Request) -> Generator[Session, None, None]:
    runtime: AppRuntime = request.app.state.runtime
    db = runtime.session_factory()
    try:
        yield db
    finally:
        db.close()
