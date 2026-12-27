"""Booking & Slot Lock Service: HOLD -> CONFIRMED -> CHECKED_IN -> CANCELLED.

Simulates the Redis distributed slot lock (`SET NX EX 300`) with a per-charger
mutex and enforces zero-overlap inside the DB transaction (mirroring the
PostgreSQL `EXCLUDE USING gist` constraint in db/schema_postgis.sql).
"""

from __future__ import annotations

import secrets
import threading
from collections import defaultdict
from datetime import datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import ensure_utc, utc_now
from app.models import (
    ACTIVE_BOOKING_STATUSES,
    Booking,
    BookingStatus,
    Charger,
    ChargerStatus,
    ChargerStatusLog,
    ChargingSession,
    StatusSource,
)
from app.schemas import BookingResponse
from app.services.realtime_service import broker

_charger_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)
_locks_guard = threading.Lock()


def _get_charger_lock(charger_id: str) -> threading.Lock:
    with _locks_guard:
        return _charger_locks[charger_id]


def _generate_checkin_code() -> str:
    return "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))


def _expire_stale_holds_for_charger(db: Session, charger_id: str, now: datetime) -> None:
    stale = (
        db.execute(
            select(Booking).where(
                Booking.charger_id == charger_id,
                Booking.status == BookingStatus.HELD.value,
                Booking.hold_expires_at.is_not(None),
                Booking.hold_expires_at <= now,
            )
        )
        .scalars()
        .all()
    )
    for b in stale:
        b.status = BookingStatus.EXPIRED.value
        b.updated_at = now
    if stale:
        db.flush()


def to_booking_response(booking: Booking, charger: Charger) -> BookingResponse:
    return BookingResponse(
        id=booking.id,
        user_id=booking.user_id,
        charger_id=booking.charger_id,
        station_id=charger.station_id,
        station_name=charger.station.name,
        charger_label=charger.label,
        connector_type=charger.connector_type,
        start_time=ensure_utc(booking.start_time),  # type: ignore[arg-type]
        end_time=ensure_utc(booking.end_time),  # type: ignore[arg-type]
        status=BookingStatus(booking.status),
        hold_expires_at=ensure_utc(booking.hold_expires_at),
        checkin_code=booking.checkin_code,
        created_at=ensure_utc(booking.created_at),  # type: ignore[arg-type]
        updated_at=ensure_utc(booking.updated_at),  # type: ignore[arg-type]
    )


def create_booking_hold(
    db: Session,
    *,
    user_id: str,
    charger_id: str,
    start_time: datetime,
    end_time: datetime,
) -> BookingResponse:
    start_utc = ensure_utc(start_time)
    end_utc = ensure_utc(end_time)
    now = utc_now()
    if not start_utc or not end_utc:
        raise HTTPException(status_code=400, detail="Invalid start/end time")
    if start_utc < now - timedelta(minutes=2):
        raise HTTPException(status_code=400, detail="Cannot book a slot in the past")

    lock = _get_charger_lock(charger_id)
    with lock:
        charger = db.get(Charger, charger_id)
        if not charger:
            raise HTTPException(status_code=404, detail="Charger not found")
        if charger.status in (ChargerStatus.FAULTY.value, ChargerStatus.OFFLINE.value):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Charger is currently {charger.status} and cannot be booked",
            )

        _expire_stale_holds_for_charger(db, charger_id, now)

        # Equivalent to PostgreSQL `slot_range && tstzrange(start_utc, end_utc)`
        overlap = db.execute(
            select(Booking.id).where(
                and_(
                    Booking.charger_id == charger_id,
                    Booking.status.in_(ACTIVE_BOOKING_STATUSES),
                    Booking.start_time < end_utc,
                    Booking.end_time > start_utc,
                )
            )
        ).first()
        if overlap:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Slot already held or booked by another driver",
            )

        booking = Booking(
            user_id=user_id,
            charger_id=charger_id,
            start_time=start_utc,
            end_time=end_utc,
            status=BookingStatus.HELD.value,
            hold_expires_at=now + timedelta(seconds=settings.hold_duration_seconds),
            checkin_code=_generate_checkin_code(),
            created_at=now,
            updated_at=now,
        )
        db.add(booking)
        db.commit()
        db.refresh(booking)

    broker.publish_fire_and_forget(
        "slot.held",
        {
            "booking_id": booking.id,
            "charger_id": charger.id,
            "start_time": start_utc.isoformat(),
            "end_time": end_utc.isoformat(),
            "hold_expires_at": booking.hold_expires_at.isoformat() if booking.hold_expires_at else None,
        },
        geohash_5=charger.station.geohash_5,
        station_id=charger.station_id,
    )
    return to_booking_response(booking, charger)


def confirm_booking(db: Session, *, booking_id: str, user_id: str) -> BookingResponse:
    now = utc_now()
    booking = db.get(Booking, booking_id)
    if not booking or booking.user_id != user_id:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.status != BookingStatus.HELD.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Booking cannot be confirmed from status {booking.status}",
        )
    hold_exp = ensure_utc(booking.hold_expires_at)
    if hold_exp and hold_exp <= now:
        booking.status = BookingStatus.EXPIRED.value
        booking.updated_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Hold expired before confirmation. Please re-select a slot.",
        )

    booking.status = BookingStatus.CONFIRMED.value
    booking.hold_expires_at = None
    booking.updated_at = now
    db.commit()
    db.refresh(booking)

    charger = booking.charger
    broker.publish_fire_and_forget(
        "slot.confirmed",
        {
            "booking_id": booking.id,
            "charger_id": charger.id,
            "start_time": ensure_utc(booking.start_time).isoformat(),  # type: ignore[union-attr]
            "end_time": ensure_utc(booking.end_time).isoformat(),  # type: ignore[union-attr]
        },
        geohash_5=charger.station.geohash_5,
        station_id=charger.station_id,
    )
    return to_booking_response(booking, charger)


def checkin_booking(
    db: Session,
    *,
    booking_id: str,
    user_id: str,
    checkin_code: str | None,
    start_soc: float | None,
    target_soc: float | None,
) -> tuple[BookingResponse, ChargingSession]:
    now = utc_now()
    booking = db.get(Booking, booking_id)
    if not booking or booking.user_id != user_id:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.status != BookingStatus.CONFIRMED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Booking must be CONFIRMED to check in (current: {booking.status})",
        )
    if checkin_code and checkin_code.upper() != booking.checkin_code.upper():
        raise HTTPException(status_code=400, detail="Invalid check-in code")

    charger = booking.charger
    prev_status = charger.status
    booking.status = BookingStatus.CHECKED_IN.value
    booking.updated_at = now
    charger.status = ChargerStatus.CHARGING.value
    charger.last_heartbeat_at = now

    end_est = ensure_utc(booking.end_time) or (now + timedelta(minutes=settings.slot_duration_minutes))
    session = ChargingSession(
        booking_id=booking.id,
        charger_id=charger.id,
        user_id=user_id,
        started_at=now,
        estimated_end_at=end_est,
        start_soc=start_soc,
        current_soc=start_soc,
        target_soc=target_soc or 80.0,
        energy_kwh=0.0,
    )
    db.add(session)
    db.add(
        ChargerStatusLog(
            charger_id=charger.id,
            previous_status=prev_status,
            new_status=ChargerStatus.CHARGING.value,
            source=StatusSource.SYSTEM.value,
            reason=f"Driver checked in (booking {booking.id})",
            created_at=now,
        )
    )
    db.commit()
    db.refresh(booking)
    db.refresh(session)

    broker.publish_fire_and_forget(
        "status.updated",
        {
            "charger_id": charger.id,
            "previous_status": prev_status,
            "new_status": ChargerStatus.CHARGING.value,
            "estimated_end_at": end_est.isoformat(),
        },
        geohash_5=charger.station.geohash_5,
        station_id=charger.station_id,
    )
    return to_booking_response(booking, charger), session


def cancel_booking(db: Session, *, booking_id: str, user_id: str) -> BookingResponse:
    now = utc_now()
    booking = db.get(Booking, booking_id)
    if not booking or booking.user_id != user_id:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.status not in (BookingStatus.HELD.value, BookingStatus.CONFIRMED.value):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Booking cannot be cancelled from status {booking.status}",
        )
    booking.status = BookingStatus.CANCELLED.value
    booking.hold_expires_at = None
    booking.updated_at = now
    db.commit()
    db.refresh(booking)

    charger = booking.charger
    broker.publish_fire_and_forget(
        "slot.released",
        {"booking_id": booking.id, "charger_id": charger.id},
        geohash_5=charger.station.geohash_5,
        station_id=charger.station_id,
    )
    return to_booking_response(booking, charger)
