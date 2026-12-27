"""SQLAlchemy ORM models mirroring all 8 tables in db/schema_postgis.sql."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, utc_now


def _uuid() -> str:
    return str(uuid.uuid4())


class UserRole(str, Enum):
    DRIVER = "DRIVER"
    OPERATOR = "OPERATOR"
    ADMIN = "ADMIN"


class ConnectorType(str, Enum):
    CCS2 = "CCS2"
    TYPE2 = "TYPE2"
    CHADEMO = "CHADEMO"
    GB_T = "GB_T"


class ChargerStatus(str, Enum):
    AVAILABLE = "AVAILABLE"
    CHARGING = "CHARGING"
    RESERVED = "RESERVED"
    SUSPECTED_FAULT = "SUSPECTED_FAULT"
    FAULTY = "FAULTY"
    OFFLINE = "OFFLINE"


class BookingStatus(str, Enum):
    HELD = "HELD"
    CONFIRMED = "CONFIRMED"
    CHECKED_IN = "CHECKED_IN"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"
    NO_SHOW = "NO_SHOW"


ACTIVE_BOOKING_STATUSES = (
    BookingStatus.HELD.value,
    BookingStatus.CONFIRMED.value,
    BookingStatus.CHECKED_IN.value,
)


class FaultCategory(str, Enum):
    WONT_START = "WONT_START"
    BROKEN_CABLE = "BROKEN_CABLE"
    SCREEN_DEAD = "SCREEN_DEAD"
    BLOCKED_ICED = "BLOCKED_ICED"
    SLOW_CHARGING = "SLOW_CHARGING"
    OTHER = "OTHER"


class FaultStatus(str, Enum):
    OPEN = "OPEN"
    CONFIRMED = "CONFIRMED"
    RESOLVED = "RESOLVED"
    DISMISSED = "DISMISSED"


class StatusSource(str, Enum):
    OCPP = "OCPP"
    USER_REPORT = "USER_REPORT"
    SYSTEM = "SYSTEM"
    OPERATOR = "OPERATOR"


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(30))
    role: Mapped[str] = mapped_column(String(20), nullable=False, default=UserRole.DRIVER.value)
    reporter_trust_score: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    vehicles: Mapped[list[Vehicle]] = relationship(back_populates="owner", cascade="all, delete-orphan")


class Vehicle(Base):
    __tablename__ = "vehicles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    connector_type: Mapped[str] = mapped_column(String(20), nullable=False)
    battery_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    max_charge_kw: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    owner: Mapped[User] = relationship(back_populates="vehicles")


class Station(Base):
    __tablename__ = "stations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    operator_name: Mapped[str] = mapped_column(String(120), nullable=False)
    address: Mapped[str] = mapped_column(Text, nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    longitude: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    geohash_5: Mapped[str] = mapped_column(String(8), nullable=False, index=True)
    reliability_score: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    amenities: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    chargers: Mapped[list[Charger]] = relationship(back_populates="station", cascade="all, delete-orphan")


class Charger(Base):
    __tablename__ = "chargers"
    __table_args__ = (
        UniqueConstraint("station_id", "label", name="uq_charger_station_label"),
        Index("idx_chargers_station_status", "station_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    station_id: Mapped[str] = mapped_column(String(36), ForeignKey("stations.id", ondelete="CASCADE"))
    label: Mapped[str] = mapped_column(String(40), nullable=False)
    connector_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    max_kw: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=ChargerStatus.AVAILABLE.value)
    price_per_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    station: Mapped[Station] = relationship(back_populates="chargers")
    bookings: Mapped[list[Booking]] = relationship(back_populates="charger", cascade="all, delete-orphan")
    sessions: Mapped[list[ChargingSession]] = relationship(back_populates="charger", cascade="all, delete-orphan")
    fault_reports: Mapped[list[FaultReport]] = relationship(back_populates="charger", cascade="all, delete-orphan")


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        Index("idx_bookings_hold_expiry", "status", "hold_expires_at"),
        Index("idx_bookings_charger_time", "charger_id", "start_time", "end_time"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    charger_id: Mapped[str] = mapped_column(String(36), ForeignKey("chargers.id", ondelete="CASCADE"))
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=BookingStatus.HELD.value)
    hold_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checkin_code: Mapped[str] = mapped_column(String(12), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    charger: Mapped[Charger] = relationship(back_populates="bookings")


class ChargingSession(Base):
    __tablename__ = "charging_sessions"
    __table_args__ = (
        Index("idx_sessions_charger_active", "charger_id", "ended_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    booking_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("bookings.id", ondelete="SET NULL"), unique=True
    )
    charger_id: Mapped[str] = mapped_column(String(36), ForeignKey("chargers.id", ondelete="CASCADE"))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    estimated_end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    start_soc: Mapped[float | None] = mapped_column(Float)
    current_soc: Mapped[float | None] = mapped_column(Float)
    target_soc: Mapped[float] = mapped_column(Float, nullable=False, default=80.0)
    energy_kwh: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    charger: Mapped[Charger] = relationship(back_populates="sessions")


class FaultReport(Base):
    __tablename__ = "fault_reports"
    __table_args__ = (
        Index("idx_faults_charger_status", "charger_id", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    charger_id: Mapped[str] = mapped_column(String(36), ForeignKey("chargers.id", ondelete="CASCADE"))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"))
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    photo_url: Mapped[str | None] = mapped_column(Text)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=FaultStatus.OPEN.value)
    confirm_votes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fixed_votes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    charger: Mapped[Charger] = relationship(back_populates="fault_reports")


class ChargerStatusLog(Base):
    __tablename__ = "charger_status_logs"
    __table_args__ = (
        Index("idx_status_logs_charger_time", "charger_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    charger_id: Mapped[str] = mapped_column(String(36), ForeignKey("chargers.id", ondelete="CASCADE"))
    previous_status: Mapped[str | None] = mapped_column(String(20))
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
