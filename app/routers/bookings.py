"""Slot booking lifecycle routes (hold, confirm, check-in, cancel, list)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.database import ensure_utc, get_db
from app.models import Booking, Charger, User
from app.schemas import (
    BookingHoldRequest,
    BookingResponse,
    CheckinRequest,
    CheckinResponse,
)
from app.security import get_current_user
from app.services.booking_service import (
    cancel_booking,
    checkin_booking,
    confirm_booking,
    create_booking_hold,
    to_booking_response,
)

router = APIRouter(prefix="/api/v1/bookings", tags=["Bookings"])


@router.get("/my", response_model=list[BookingResponse])
def list_my_bookings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BookingResponse]:
    rows = (
        db.execute(
            select(Booking)
            .where(Booking.user_id == current_user.id)
            .options(joinedload(Booking.charger).joinedload(Charger.station))
            .order_by(Booking.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [to_booking_response(b, b.charger) for b in rows]


@router.post("/hold", response_model=BookingResponse, status_code=status.HTTP_201_CREATED)
def hold_slot(
    payload: BookingHoldRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BookingResponse:
    return create_booking_hold(
        db,
        user_id=current_user.id,
        charger_id=payload.charger_id,
        start_time=payload.start_time,
        end_time=payload.end_time,
    )


@router.post("/{booking_id}/confirm", response_model=BookingResponse)
def confirm_slot(
    booking_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BookingResponse:
    return confirm_booking(db, booking_id=booking_id, user_id=current_user.id)


@router.post("/{booking_id}/checkin", response_model=CheckinResponse)
def checkin_slot(
    booking_id: str,
    payload: CheckinRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CheckinResponse:
    booking_resp, session = checkin_booking(
        db,
        booking_id=booking_id,
        user_id=current_user.id,
        checkin_code=payload.checkin_code,
        start_soc=payload.start_soc,
        target_soc=payload.target_soc,
    )
    return CheckinResponse(
        booking=booking_resp,
        session_id=session.id,
        estimated_end_at=ensure_utc(session.estimated_end_at),  # type: ignore[arg-type]
    )


@router.delete("/{booking_id}", response_model=BookingResponse)
def delete_booking(
    booking_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BookingResponse:
    return cancel_booking(db, booking_id=booking_id, user_id=current_user.id)
