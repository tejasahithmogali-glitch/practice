"""Fault Reporting & Auto-Triage State Machine."""

from __future__ import annotations

from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import utc_now
from app.models import (
    ACTIVE_BOOKING_STATUSES,
    Booking,
    Charger,
    ChargerStatus,
    ChargerStatusLog,
    FaultReport,
    FaultStatus,
    Station,
    StatusSource,
    User,
    UserRole,
)
from app.services.realtime_service import broker


def recalculate_station_reliability(db: Session, station: Station) -> float:
    """Compute 0..100 reliability score from charger health and open faults."""
    chargers = station.chargers
    if not chargers:
        return 100.0

    health_weights = {
        ChargerStatus.AVAILABLE.value: 1.0,
        ChargerStatus.CHARGING.value: 1.0,
        ChargerStatus.RESERVED.value: 1.0,
        ChargerStatus.SUSPECTED_FAULT.value: 0.55,
        ChargerStatus.OFFLINE.value: 0.25,
        ChargerStatus.FAULTY.value: 0.0,
    }
    base_score = (sum(health_weights.get(c.status, 0.5) for c in chargers) / len(chargers)) * 100.0

    open_faults = db.execute(
        select(func.count(FaultReport.id)).where(
            FaultReport.charger_id.in_([c.id for c in chargers]),
            FaultReport.status.in_((FaultStatus.OPEN.value, FaultStatus.CONFIRMED.value)),
        )
    ).scalar_one()

    penalty = min(open_faults * 4.0, 20.0)
    score = round(max(0.0, min(100.0, base_score - penalty)), 2)
    station.reliability_score = score
    return score


def submit_fault_report(
    db: Session,
    *,
    charger_id: str,
    user: User,
    category: str,
    description: str | None,
    photo_url: str | None,
) -> tuple[FaultReport, Charger, int, str]:
    now = utc_now()
    charger = db.get(Charger, charger_id)
    if not charger:
        raise HTTPException(status_code=404, detail="Charger not found")

    # Deduplication: 1 open report per user per charger within fault_dedupe_hours
    dedupe_cutoff = now - timedelta(hours=settings.fault_dedupe_hours)
    existing = db.execute(
        select(FaultReport).where(
            FaultReport.charger_id == charger_id,
            FaultReport.user_id == user.id,
            FaultReport.status.in_((FaultStatus.OPEN.value, FaultStatus.CONFIRMED.value)),
            FaultReport.created_at >= dedupe_cutoff,
        )
    ).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="You already submitted an open fault report for this charger recently.",
        )

    is_verified = bool(photo_url) or user.role in (UserRole.OPERATOR.value, UserRole.ADMIN.value)
    report = FaultReport(
        charger_id=charger_id,
        user_id=user.id,
        category=category,
        description=description,
        photo_url=photo_url,
        is_verified=is_verified,
        status=FaultStatus.OPEN.value,
        confirm_votes=1 if is_verified else 0,
        fixed_votes=0,
        created_at=now,
    )
    db.add(report)
    db.flush()

    # Count distinct reporters in the recent triage window
    window_cutoff = now - timedelta(minutes=settings.fault_window_minutes)
    distinct_reporters = db.execute(
        select(func.count(func.distinct(FaultReport.user_id))).where(
            FaultReport.charger_id == charger_id,
            FaultReport.status.in_((FaultStatus.OPEN.value, FaultStatus.CONFIRMED.value)),
            FaultReport.created_at >= window_cutoff,
        )
    ).scalar_one()

    prev_status = charger.status
    new_status = prev_status
    message = "Fault report recorded. Thank you for helping other drivers."

    if user.role in (UserRole.OPERATOR.value, UserRole.ADMIN.value) or distinct_reporters >= settings.fault_confirm_threshold:
        new_status = ChargerStatus.FAULTY.value
        report.status = FaultStatus.CONFIRMED.value
        message = "Charger marked FAULTY and removed from booking suggestions."
    elif is_verified or distinct_reporters >= settings.fault_suspect_threshold:
        if prev_status not in (ChargerStatus.FAULTY.value, ChargerStatus.OFFLINE.value):
            new_status = ChargerStatus.SUSPECTED_FAULT.value
            message = "Charger flagged as SUSPECTED_FAULT. Warning badge added to live map."

    impacted_bookings = 0
    if new_status != prev_status:
        charger.status = new_status
        db.add(
            ChargerStatusLog(
                charger_id=charger.id,
                previous_status=prev_status,
                new_status=new_status,
                source=StatusSource.OPERATOR.value if user.role == UserRole.OPERATOR.value else StatusSource.USER_REPORT.value,
                reason=f"{category} (distinct reporters: {distinct_reporters}, verified: {is_verified})",
                created_at=now,
            )
        )

    if new_status in (ChargerStatus.FAULTY.value, ChargerStatus.SUSPECTED_FAULT.value):
        impacted_bookings = db.execute(
            select(func.count(Booking.id)).where(
                Booking.charger_id == charger.id,
                Booking.status.in_(ACTIVE_BOOKING_STATUSES),
                Booking.end_time > now,
            )
        ).scalar_one()

    recalculate_station_reliability(db, charger.station)
    db.commit()
    db.refresh(report)
    db.refresh(charger)

    broker.publish_fire_and_forget(
        "charger.faulted",
        {
            "charger_id": charger.id,
            "report_id": report.id,
            "category": category,
            "previous_status": prev_status,
            "new_status": charger.status,
            "impacted_booking_count": impacted_bookings,
            "reliability_score": charger.station.reliability_score,
        },
        geohash_5=charger.station.geohash_5,
        station_id=charger.station_id,
    )
    return report, charger, impacted_bookings, message


def verify_fault_report(
    db: Session,
    *,
    report_id: str,
    user: User,
    vote: str,
) -> tuple[FaultReport, Charger, str]:
    now = utc_now()
    report = db.get(FaultReport, report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Fault report not found")

    charger = report.charger
    prev_status = charger.status
    message = "Vote recorded."

    if vote == "CONFIRM_BROKEN":
        report.confirm_votes += 1
        if report.confirm_votes >= settings.fault_confirm_threshold or user.role == UserRole.OPERATOR.value:
            report.status = FaultStatus.CONFIRMED.value
            if charger.status != ChargerStatus.FAULTY.value:
                charger.status = ChargerStatus.FAULTY.value
                db.add(
                    ChargerStatusLog(
                        charger_id=charger.id,
                        previous_status=prev_status,
                        new_status=ChargerStatus.FAULTY.value,
                        source=StatusSource.USER_REPORT.value,
                        reason=f"Confirmed by community votes ({report.confirm_votes})",
                        created_at=now,
                    )
                )
            message = "Fault confirmed. Charger marked FAULTY."
    else:  # MARK_FIXED
        report.fixed_votes += 1
        if report.fixed_votes >= 2 or user.role in (UserRole.OPERATOR.value, UserRole.ADMIN.value):
            report.status = FaultStatus.RESOLVED.value
            report.resolved_at = now
            # Check if any other open/confirmed faults remain on this charger
            remaining = db.execute(
                select(func.count(FaultReport.id)).where(
                    FaultReport.charger_id == charger.id,
                    FaultReport.id != report.id,
                    FaultReport.status.in_((FaultStatus.OPEN.value, FaultStatus.CONFIRMED.value)),
                )
            ).scalar_one()
            if remaining == 0 and charger.status in (
                ChargerStatus.SUSPECTED_FAULT.value,
                ChargerStatus.FAULTY.value,
            ):
                charger.status = ChargerStatus.AVAILABLE.value
                db.add(
                    ChargerStatusLog(
                        charger_id=charger.id,
                        previous_status=prev_status,
                        new_status=ChargerStatus.AVAILABLE.value,
                        source=StatusSource.OPERATOR.value if user.role == UserRole.OPERATOR.value else StatusSource.USER_REPORT.value,
                        reason="Resolved via verification votes",
                        created_at=now,
                    )
                )
            message = "Fault resolved and charger status restored."

    recalculate_station_reliability(db, charger.station)
    db.commit()
    db.refresh(report)
    db.refresh(charger)

    broker.publish_fire_and_forget(
        "status.updated",
        {
            "charger_id": charger.id,
            "previous_status": prev_status,
            "new_status": charger.status,
            "reliability_score": charger.station.reliability_score,
        },
        geohash_5=charger.station.geohash_5,
        station_id=charger.station_id,
    )
    return report, charger, message
