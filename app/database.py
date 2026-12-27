"""Database engine, session factory, and UTC helpers."""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timezone

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class Base(DeclarativeBase):
    pass


is_sqlite = settings.database_url.startswith("sqlite")
connect_args = {"check_same_thread": False} if is_sqlite else {}

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    future=True,
    pool_pre_ping=not is_sqlite,
)

if is_sqlite:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


import threading

_init_lock = threading.Lock()
_db_ready = False


def init_db() -> None:
    from app import models  # noqa: F401
    Base.metadata.create_all(bind=engine)


def ensure_seeded() -> None:
    """Idempotent cold-start guard for serverless environments like Vercel."""
    global _db_ready
    if _db_ready and not settings.database_url.startswith("sqlite:////tmp"):
        return
    with _init_lock:
        if _db_ready:
            return
        init_db()
        from app.seed import seed_demo_data
        with SessionLocal() as seed_db:
            seed_demo_data(seed_db)
        _db_ready = True


def get_db() -> Generator[Session, None, None]:
    if not _db_ready:
        ensure_seeded()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
