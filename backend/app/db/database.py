from __future__ import annotations

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, ensure_sqlite_directory
from app.db.models import Base


def create_db_engine(settings: Settings) -> Engine:
    if settings.is_sqlite:
        ensure_sqlite_directory(settings.database_url)
        kwargs: dict = {"connect_args": {"check_same_thread": False}}
        if ":memory:" in settings.database_url:
            kwargs["poolclass"] = StaticPool
        engine = create_engine(settings.database_url, **kwargs)

        @event.listens_for(engine, "connect")
        def set_sqlite_pragma(dbapi_connection, connection_record):  # noqa: ANN001
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

        return engine
    return create_engine(settings.database_url, pool_pre_ping=True)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


AGV_TELEMETRY_COLUMNS: tuple[tuple[str, str], ...] = (
    ("pose_x_m", "REAL"),
    ("pose_y_m", "REAL"),
    ("pose_yaw_rad", "REAL"),
    ("linear_speed_m_s", "REAL"),
    ("angular_speed_rad_s", "REAL"),
    ("battery_pct", "REAL"),
    ("charging", "BOOLEAN"),
    ("nav_state", "VARCHAR(24)"),
    ("lidar_ok", "BOOLEAN"),
    ("classification_label", "VARCHAR(64)"),
    ("classification_confidence", "REAL"),
    # Dual-agent component tag: "arm" | "agv" | "both" (default both).
    ("component", "VARCHAR(8) DEFAULT 'both'"),
)


def _ensure_agv_columns(engine: Engine) -> None:
    """Additive migration for pre-existing SQLite telemetry tables."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "telemetry_records" not in inspector.get_table_names():
        return
    existing = {column["name"] for column in inspector.get_columns("telemetry_records")}
    with engine.begin() as connection:
        for name, ddl_type in AGV_TELEMETRY_COLUMNS:
            if name not in existing:
                connection.execute(
                    text(f"ALTER TABLE telemetry_records ADD COLUMN {name} {ddl_type}")
                )


def init_database(engine: Engine) -> None:
    Base.metadata.create_all(bind=engine)
    _ensure_agv_columns(engine)
