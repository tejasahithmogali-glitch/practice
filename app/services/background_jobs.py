"""Background maintenance sweep: expire holds, release no-shows, detect stale heartbeats."""

from __future__ import annotations

import asyncio
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal, utc_now
from app.models import (
    Booking,
    BookingStatus,
    Charger,
    ChargerStatus,
    ChargerStatusLog,
    StatusSource,
)
from app.services.realtime_service import broker


def run_maintenance_sweep(db: Session) -> dict[str, int]:
    """Run one deterministic maintenance pass (safe for tests and cron)."""
    now = utc_now()
    expired_holds = 0
    no_shows = 0
    stale_chargers = 0

    # 1. Expire unconfirmed HOLD bookings past hold_expires_at
    holds = (
        db.execute(
            select(Booking).where(
                Booking.status == BookingStatus.HELD.value,
                Booking.hold_expires_at.is_not(None),
                Booking.hold_expires_at <= now,
            )
        )
        .scalars()
        .all()
    )
    for b in holds:
        b.status = BookingStatus.EXPIRED.value
        b.updated_at = now
        expired_holds += 1
        broker.publish_fire_and_forget(
            "slot.released",
            {"booking_id": b.id, "charger_id": b.charger_id, "reason": "HOLD_EXPIRED"},
            geohash_5=b.charger.station.geohash_5,
            station_id=b.charger.station_id,
        )

    # 2. Release CONFIRMED bookings where driver missed check-in grace window
    grace_cutoff = now - timedelta(minutes=settings.checkin_grace_minutes)
    overdue = (
        db.execute(
            select(Booking).where(
                Booking.status == BookingStatus.CONFIRMED.value,
                Booking.start_time <= grace_cutoff,
            )
        )
        .scalars()
        .all()
    )
    for b in overdue:
        b.status = BookingStatus.NO_SHOW.value
        b.updated_at = now
        no_shows += 1
        broker.publish_fire_and_forget(
            "slot.released",
            {"booking_id": b.id, "charger_id": b.charger_id, "reason": "NO_SHOW"},
            geohash_5=b.charger.station.geohash_5,
            station_id=b.charger.station_id,
        )

    # 3. Flag chargers whose heartbeat stopped (skip already FAULTY/OFFLINE)
    hb_cutoff = now - timedelta(seconds=settings.heartbeat_timeout_seconds)
    silent = (
        db.execute(
            select(Charger).where(
                Charger.status.notin_((ChargerStatus.FAULTY.value, ChargerStatus.OFFLINE.value)),
                Charger.last_heartbeat_at.is_not(None),
                Charger.last_heartbeat_at <= hb_cutoff,
            )
        )
        .scalars()
        .all()
    )
    for ch in silent:
        prev = ch.status
        ch.status = ChargerStatus.OFFLINE.value
        stale_chargers += 1
        db.add(
            ChargerStatusLog(
                charger_id=ch.id,
                previous_status=prev,
                new_status=ChargerStatus.OFFLINE.value,
                source=StatusSource.SYSTEM.value,
                reason="Heartbeat timeout",
                created_at=now,
            )
        )
        broker.publish_fire_and_forget(
            "status.updated",
            {"charger_id": ch.id, "previous_status": prev, "new_status": ChargerStatus.OFFLINE.value},
            geohash_5=ch.station.geohash_5,
            station_id=ch.station_id,
        )

    if expired_holds or no_shows or stale_chargers:
        db.commit()

    return {
        "expired_holds": expired_holds,
        "no_shows": no_shows,
        "stale_chargers": stale_chargers,
    }


async def background_worker_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            with SessionLocal() as db:
                run_maintenance_sweep(db)
        except Exception:
            pass
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=settings.bg_sweep_interval_seconds)
        except asyncio.TimeoutError:
            continue
