"""Station map discovery, detail, slots, wait-time, and OCPP heartbeat routes."""

from __future__ import annotations

from datetime import date as date_cls
from datetime import datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.database import ensure_utc, get_db, utc_now
from app.models import (
    ACTIVE_BOOKING_STATUSES,
    Booking,
    Charger,
    ChargerStatus,
    ChargerStatusLog,
    ChargingSession,
    ConnectorType,
    FaultReport,
    FaultStatus,
    Station,
    StatusSource,
)
from app.schemas import (
    ChargerSlotsResponse,
    ChargerSummaryResponse,
    FaultReportSummary,
    HeartbeatRequest,
    StationDetailResponse,
    StationPinResponse,
    StationWaitTimeResponse,
    TimeSlotItem,
)
from app.services.fault_service import recalculate_station_reliability
from app.services.geo_service import haversine_km, parse_bbox, resolve_pin_color
from app.services.realtime_service import broker
from app.services.wait_time_service import estimate_station_wait_time

router = APIRouter(prefix="/api/v1", tags=["Stations & Live Map"])


@router.get("/stations", response_model=list[StationPinResponse])
def list_stations(
    bbox: str | None = Query(
        default=None, description="Bounding box: min_lng,min_lat,max_lng,max_lat"
    ),
    lat: float | None = Query(default=None, ge=-90, le=90),
    lng: float | None = Query(default=None, ge=-180, le=180),
    connector: ConnectorType | None = Query(default=None),
    min_kw: float | None = Query(default=None, gt=0),
    available_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[StationPinResponse]:
    stmt = select(Station).where(Station.is_active.is_(True)).options(selectinload(Station.chargers))
    if bbox:
        try:
            min_lng, min_lat, max_lng, max_lat = parse_bbox(bbox)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        stmt = stmt.where(
            Station.longitude >= min_lng,
            Station.longitude <= max_lng,
            Station.latitude >= min_lat,
            Station.latitude <= max_lat,
        )

    stations = db.execute(stmt).scalars().all()
    pins: list[StationPinResponse] = []

    for st in stations:
        matching_chargers = st.chargers
        if connector is not None:
            matching_chargers = [c for c in matching_chargers if c.connector_type == connector.value]
        if min_kw is not None:
            matching_chargers = [c for c in matching_chargers if c.max_kw >= min_kw]
        if not matching_chargers:
            continue

        available_count = sum(1 for c in matching_chargers if c.status == ChargerStatus.AVAILABLE.value)
        faulty_count = sum(
            1
            for c in matching_chargers
            if c.status in (ChargerStatus.FAULTY.value, ChargerStatus.OFFLINE.value)
        )
        if available_only and available_count == 0:
            continue

        wait_info = estimate_station_wait_time(db, st)
        if connector is not None:
            conn_wait = next(
                (b.estimated_wait_minutes for b in wait_info.by_connector if b.connector_type == connector.value),
                None,
            )
            min_wait = conn_wait if conn_wait is not None and conn_wait >= 0 else None
        else:
            min_wait = wait_info.min_wait_minutes

        dist = haversine_km(lat, lng, st.latitude, st.longitude) if lat is not None and lng is not None else None
        pins.append(
            StationPinResponse(
                id=st.id,
                name=st.name,
                operator_name=st.operator_name,
                address=st.address,
                latitude=st.latitude,
                longitude=st.longitude,
                geohash_5=st.geohash_5,
                distance_km=dist,
                reliability_score=st.reliability_score,
                pin_color=resolve_pin_color(matching_chargers),
                available_count=available_count,
                total_count=len(matching_chargers),
                faulty_count=faulty_count,
                min_wait_minutes=min_wait,
                connector_types=sorted({c.connector_type for c in matching_chargers}),
                max_kw=max(c.max_kw for c in matching_chargers),
            )
        )

    if lat is not None and lng is not None:
        pins.sort(key=lambda p: p.distance_km if p.distance_km is not None else 999999)
    return pins


@router.get("/stations/{station_id}", response_model=StationDetailResponse)
def get_station_detail(station_id: str, db: Session = Depends(get_db)) -> StationDetailResponse:
    st = db.execute(
        select(Station).where(Station.id == station_id).options(selectinload(Station.chargers))
    ).scalar_one_or_none()
    if not st:
        raise HTTPException(status_code=404, detail="Station not found")

    charger_ids = [c.id for c in st.chargers]
    open_fault_counts: dict[str, int] = {}
    recent_faults: list[FaultReportSummary] = []

    if charger_ids:
        rows = db.execute(
            select(FaultReport.charger_id, func.count(FaultReport.id))
            .where(
                FaultReport.charger_id.in_(charger_ids),
                FaultReport.status.in_((FaultStatus.OPEN.value, FaultStatus.CONFIRMED.value)),
            )
            .group_by(FaultReport.charger_id)
        ).all()
        open_fault_counts = {cid: int(cnt) for cid, cnt in rows}

        faults = (
            db.execute(
                select(FaultReport)
                .where(FaultReport.charger_id.in_(charger_ids))
                .order_by(FaultReport.created_at.desc())
                .limit(10)
            )
            .scalars()
            .all()
        )
        recent_faults = [FaultReportSummary.model_validate(f) for f in faults]

    charger_items = [
        ChargerSummaryResponse(
            id=c.id,
            station_id=c.station_id,
            label=c.label,
            connector_type=ConnectorType(c.connector_type),
            max_kw=c.max_kw,
            status=ChargerStatus(c.status),
            price_per_kwh=c.price_per_kwh,
            last_heartbeat_at=ensure_utc(c.last_heartbeat_at),
            open_fault_count=open_fault_counts.get(c.id, 0),
        )
        for c in sorted(st.chargers, key=lambda x: x.label)
    ]

    return StationDetailResponse(
        id=st.id,
        name=st.name,
        operator_name=st.operator_name,
        address=st.address,
        latitude=st.latitude,
        longitude=st.longitude,
        geohash_5=st.geohash_5,
        reliability_score=st.reliability_score,
        amenities=list(st.amenities or []),
        chargers=charger_items,
        wait_time=estimate_station_wait_time(db, st),
        recent_faults=recent_faults,
    )


@router.get("/stations/{station_id}/wait-time", response_model=StationWaitTimeResponse)
def get_station_wait_time(station_id: str, db: Session = Depends(get_db)) -> StationWaitTimeResponse:
    st = db.execute(
        select(Station).where(Station.id == station_id).options(selectinload(Station.chargers))
    ).scalar_one_or_none()
    if not st:
        raise HTTPException(status_code=404, detail="Station not found")
    return estimate_station_wait_time(db, st)


@router.get("/chargers/{charger_id}/slots", response_model=ChargerSlotsResponse)
def get_charger_slots(
    charger_id: str,
    date: str | None = Query(default=None, description="YYYY-MM-DD (defaults to today UTC)"),
    db: Session = Depends(get_db),
) -> ChargerSlotsResponse:
    charger = db.get(Charger, charger_id)
    if not charger:
        raise HTTPException(status_code=404, detail="Charger not found")

    now = utc_now()
    try:
        target_day = date_cls.fromisoformat(date) if date else now.date()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid date format (expected YYYY-MM-DD)") from exc

    day_start = datetime.combine(target_day, time.min, tzinfo=timezone.utc)
    day_end = day_start + timedelta(days=1)

    active_bookings = (
        db.execute(
            select(Booking).where(
                Booking.charger_id == charger_id,
                Booking.status.in_(ACTIVE_BOOKING_STATUSES),
                Booking.start_time < day_end,
                Booking.end_time > day_start,
            )
        )
        .scalars()
        .all()
    )

    step = timedelta(minutes=settings.slot_duration_minutes)
    cursor = day_start
    slots: list[TimeSlotItem] = []
    unavailable_charger = charger.status in (ChargerStatus.FAULTY.value, ChargerStatus.OFFLINE.value)

    while cursor < day_end:
        slot_end = cursor + step
        reason: str | None = None
        available = True
        if unavailable_charger:
            available = False
            reason = charger.status
        elif cursor < now - timedelta(minutes=2):
            available = False
            reason = "PAST"
        else:
            for b in active_bookings:
                bs = ensure_utc(b.start_time)
                be = ensure_utc(b.end_time)
                if bs and be and bs < slot_end and be > cursor:
                    available = False
                    reason = b.status
                    break
        slots.append(TimeSlotItem(start_time=cursor, end_time=slot_end, available=available, reason=reason))
        cursor = slot_end

    return ChargerSlotsResponse(
        charger_id=charger.id,
        charger_status=ChargerStatus(charger.status),
        date=target_day.isoformat(),
        slot_duration_minutes=settings.slot_duration_minutes,
        slots=slots,
    )


@router.post("/chargers/{charger_id}/heartbeat")
def ingest_charger_heartbeat(
    charger_id: str,
    payload: HeartbeatRequest,
    db: Session = Depends(get_db),
) -> dict:
    """OCPP telemetry ingestion endpoint (also used to simulate live chargers)."""
    now = utc_now()
    charger = db.get(Charger, charger_id)
    if not charger:
        raise HTTPException(status_code=404, detail="Charger not found")

    prev_status = charger.status
    charger.status = payload.status.value
    charger.last_heartbeat_at = now

    if prev_status != charger.status:
        db.add(
            ChargerStatusLog(
                charger_id=charger.id,
                previous_status=prev_status,
                new_status=charger.status,
                source=StatusSource.OCPP.value,
                reason=payload.reason or "OCPP heartbeat status update",
                created_at=now,
            )
        )

    # Update live active charging session SoC if present
    active_sess = db.execute(
        select(ChargingSession).where(
            ChargingSession.charger_id == charger.id,
            ChargingSession.ended_at.is_(None),
        )
    ).scalar_one_or_none()
    if active_sess:
        if payload.status == ChargerStatus.AVAILABLE:
            active_sess.ended_at = now
        else:
            if payload.current_soc is not None:
                active_sess.current_soc = payload.current_soc
            if payload.target_soc is not None:
                active_sess.target_soc = payload.target_soc
            if payload.energy_kwh is not None:
                active_sess.energy_kwh = payload.energy_kwh
            if payload.current_soc is not None:
                gap = max((active_sess.target_soc or 80.0) - payload.current_soc, 0.0)
                eff_kw = max(charger.max_kw * 0.85, 3.3)
                rem_mins = (60.0 * (gap / 100.0) / eff_kw) * 60.0
                active_sess.estimated_end_at = now + timedelta(minutes=max(rem_mins, 3.0))

    recalculate_station_reliability(db, charger.station)
    db.commit()

    broker.publish_fire_and_forget(
        "status.updated",
        {
            "charger_id": charger.id,
            "previous_status": prev_status,
            "new_status": charger.status,
            "current_soc": payload.current_soc,
            "reliability_score": charger.station.reliability_score,
        },
        geohash_5=charger.station.geohash_5,
        station_id=charger.station_id,
    )
    return {
        "charger_id": charger.id,
        "status": charger.status,
        "last_heartbeat_at": now.isoformat(),
        "reliability_score": charger.station.reliability_score,
    }
