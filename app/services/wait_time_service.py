"""Wait-Time Estimation Engine using min-heap connector simulation."""

from __future__ import annotations

import heapq
import statistics
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import ensure_utc, utc_now
from app.models import (
    Booking,
    BookingStatus,
    Charger,
    ChargerStatus,
    ChargingSession,
    ConnectorType,
    Station,
)
from app.schemas import StationWaitTimeResponse, WaitTimeBreakdown


def _is_dc(connector_type: str, max_kw: float) -> bool:
    return connector_type in (ConnectorType.CCS2.value, ConnectorType.CHADEMO.value) or max_kw >= 30


def _historical_median_minutes(
    db: Session,
    charger_ids: list[str],
    is_dc: bool,
) -> tuple[float, bool]:
    stmt = (
        select(ChargingSession.started_at, ChargingSession.ended_at)
        .where(
            ChargingSession.charger_id.in_(charger_ids),
            ChargingSession.ended_at.is_not(None),
        )
        .order_by(ChargingSession.ended_at.desc())
        .limit(50)
    )
    rows = db.execute(stmt).all()
    durations: list[float] = []
    for started_at, ended_at in rows:
        s = ensure_utc(started_at)
        e = ensure_utc(ended_at)
        if s and e and e > s:
            mins = (e - s).total_seconds() / 60.0
            if 5.0 <= mins <= 240.0:
                durations.append(mins)
    if len(durations) >= 3:
        return float(statistics.median(durations)), True
    return (settings.default_session_minutes_dc if is_dc else settings.default_session_minutes_ac), False


def _estimate_active_remaining_minutes(
    session: ChargingSession | None,
    charger: Charger,
    now: datetime,
    fallback_minutes: float,
    has_history: bool,
) -> tuple[float, str]:
    """Return (remaining_minutes, confidence_tag)."""
    if session is None:
        return (fallback_minutes * 0.5, "MEDIUM" if has_history else "LOW")

    est_end = ensure_utc(session.estimated_end_at)
    if est_end is not None:
        remaining = (est_end - now).total_seconds() / 60.0
        if remaining > 0:
            return remaining, "HIGH"
        return settings.overrun_buffer_minutes, "MEDIUM"

    if session.current_soc is not None and session.target_soc is not None:
        soc_gap = max(session.target_soc - session.current_soc, 0.0)
        assumed_battery_kwh = 60.0 if _is_dc(charger.connector_type, charger.max_kw) else 40.0
        energy_needed = assumed_battery_kwh * (soc_gap / 100.0)
        effective_kw = max(charger.max_kw * 0.85, 3.3)
        remaining = (energy_needed / effective_kw) * 60.0
        return max(remaining, settings.overrun_buffer_minutes), "HIGH"

    started = ensure_utc(session.started_at) or now
    elapsed = max((now - started).total_seconds() / 60.0, 0.0)
    remaining = max(fallback_minutes - elapsed, settings.overrun_buffer_minutes)
    return remaining, "MEDIUM" if has_history else "LOW"


def estimate_station_wait_time(db: Session, station: Station) -> StationWaitTimeResponse:
    now = utc_now()
    groups: dict[str, list[Charger]] = defaultdict(list)
    for ch in station.chargers:
        groups[ch.connector_type].append(ch)

    breakdowns: list[WaitTimeBreakdown] = []
    min_wait_overall: int | None = None

    for conn_type, chargers in sorted(groups.items()):
        usable = [
            c
            for c in chargers
            if c.status not in (ChargerStatus.FAULTY.value, ChargerStatus.OFFLINE.value)
        ]
        if not usable:
            breakdowns.append(
                WaitTimeBreakdown(
                    connector_type=conn_type,
                    compatible_chargers=0,
                    available_now=0,
                    active_sessions=0,
                    queued_bookings=0,
                    estimated_wait_minutes=-1,
                    confidence="HIGH",
                    basis="All compatible chargers are faulty or offline",
                )
            )
            continue

        charger_ids = [c.id for c in usable]
        is_dc = _is_dc(conn_type, max(c.max_kw for c in usable))
        fallback_mins, has_history = _historical_median_minutes(db, charger_ids, is_dc)

        active_sessions = (
            db.execute(
                select(ChargingSession).where(
                    ChargingSession.charger_id.in_(charger_ids),
                    ChargingSession.ended_at.is_(None),
                )
            )
            .scalars()
            .all()
        )
        session_by_charger = {s.charger_id: s for s in active_sessions}

        # Queued bookings starting within next 60 minutes (excluding already checked-in)
        upcoming_cutoff = now + timedelta(minutes=60)
        queued_bookings = (
            db.execute(
                select(Booking).where(
                    Booking.charger_id.in_(charger_ids),
                    Booking.status.in_((BookingStatus.HELD.value, BookingStatus.CONFIRMED.value)),
                    Booking.start_time <= upcoming_cutoff,
                    Booking.end_time > now,
                )
            )
            .scalars()
            .all()
        )

        # Min-heap of when each compatible charger becomes free (minutes from now)
        finish_heap: list[float] = []
        confidence_votes: list[str] = []
        available_now = 0

        for ch in usable:
            sess = session_by_charger.get(ch.id)
            if ch.status == ChargerStatus.AVAILABLE.value and sess is None:
                available_now += 1
                heapq.heappush(finish_heap, 0.0)
                confidence_votes.append("HIGH")
            elif ch.status in (ChargerStatus.CHARGING.value, ChargerStatus.RESERVED.value) or sess is not None:
                rem, conf = _estimate_active_remaining_minutes(
                    sess, ch, now, fallback_mins, has_history
                )
                heapq.heappush(finish_heap, rem)
                confidence_votes.append(conf)
            else:
                # SUSPECTED_FAULT — treat conservatively as unavailable for immediate zero-wait guarantee
                heapq.heappush(finish_heap, fallback_mins)
                confidence_votes.append("LOW")

        # Assign queued drivers ahead FIFO onto earliest free compatible charger
        for _ in queued_bookings:
            earliest = heapq.heappop(finish_heap)
            heapq.heappush(finish_heap, earliest + fallback_mins)

        est_wait = int(round(heapq.heappop(finish_heap)))
        if available_now > 0 and len(queued_bookings) == 0:
            est_wait = 0

        if "LOW" in confidence_votes:
            confidence = "LOW"
            basis = "Includes fallback estimate (missing live telemetry or suspected fault)"
        elif "MEDIUM" in confidence_votes:
            confidence = "MEDIUM"
            basis = "Historical median session duration"
        else:
            confidence = "HIGH"
            basis = "Live charger status & SoC/session ETA telemetry"

        breakdowns.append(
            WaitTimeBreakdown(
                connector_type=conn_type,
                compatible_chargers=len(usable),
                available_now=available_now,
                active_sessions=len(active_sessions),
                queued_bookings=len(queued_bookings),
                estimated_wait_minutes=est_wait,
                confidence=confidence,
                basis=basis,
            )
        )

        if min_wait_overall is None or est_wait < min_wait_overall:
            min_wait_overall = est_wait

    return StationWaitTimeResponse(
        station_id=station.id,
        station_name=station.name,
        min_wait_minutes=min_wait_overall,
        generated_at=now,
        by_connector=breakdowns,
    )
