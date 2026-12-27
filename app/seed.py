"""Idempotent realistic demo seed loader for local dev and presentation demos."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import utc_now
from app.models import (
    Charger,
    ChargerStatus,
    ChargerStatusLog,
    ChargingSession,
    ConnectorType,
    FaultCategory,
    FaultReport,
    FaultStatus,
    Station,
    StatusSource,
    User,
    UserRole,
    Vehicle,
)
from app.security import hash_password
from app.services.geo_service import encode_geohash


def seed_demo_data(db: Session) -> None:
    if db.execute(select(Station.id).limit(1)).first():
        return  # Already seeded

    now = utc_now()

    # Demo users (password for all demo users: evdemo123)
    demo_pw = hash_password("evdemo123")
    driver1 = User(
        id="11111111-1111-1111-1111-111111111101",
        name="Demo Driver",
        email="driver@evfinder.dev",
        password_hash=demo_pw,
        phone="+91-9800000001",
        role=UserRole.DRIVER.value,
        reporter_trust_score=1.2,
    )
    driver2 = User(
        id="11111111-1111-1111-1111-111111111102",
        name="Aarav Rao",
        email="aarav@evfinder.dev",
        password_hash=demo_pw,
        phone="+91-9800000002",
        role=UserRole.DRIVER.value,
        reporter_trust_score=1.0,
    )
    driver3 = User(
        id="11111111-1111-1111-1111-111111111104",
        name="Meera Nair",
        email="meera@evfinder.dev",
        password_hash=demo_pw,
        phone="+91-9800000004",
        role=UserRole.DRIVER.value,
        reporter_trust_score=1.1,
    )
    operator = User(
        id="11111111-1111-1111-1111-111111111103",
        name="Grid Operator",
        email="operator@evfinder.dev",
        password_hash=demo_pw,
        phone="+91-9800000003",
        role=UserRole.OPERATOR.value,
        reporter_trust_score=1.8,
    )
    db.add_all([driver1, driver2, driver3, operator])
    db.flush()

    db.add(
        Vehicle(
            user_id=driver1.id,
            model_name="Tata Nexon EV Max",
            connector_type=ConnectorType.CCS2.value,
            battery_kwh=40.5,
            max_charge_kw=50.0,
        )
    )

    # 4 Realistic EV Charging Stations
    station_specs = [
        (
            "22222222-2222-2222-2222-222222222201",
            "Indiranagar Metro Hub",
            "Tata Power EZ",
            "100 Feet Rd, Indiranagar, Bengaluru",
            12.9784,
            77.6412,
            94.5,
            ["cafe", "restroom", "covered", "24x7"],
        ),
        (
            "22222222-2222-2222-2222-222222222202",
            "Koramangala Forum FastCharge",
            "Zeon Grid",
            "Hosur Rd, Koramangala, Bengaluru",
            12.9345,
            77.6114,
            82.0,
            ["mall", "restroom", "wifi"],
        ),
        (
            "22222222-2222-2222-2222-222222222203",
            "MG Road Plaza Chargers",
            "Statiq Network",
            "Church St, MG Road, Bengaluru",
            12.9756,
            77.6066,
            68.0,
            ["parking", "cafe"],
        ),
        (
            "22222222-2222-2222-2222-222222222204",
            "Whitefield TechPark SuperHub",
            "ChargeZone",
            "ITPL Main Rd, Whitefield, Bengaluru",
            12.9850,
            77.7365,
            97.2,
            ["food_court", "restroom", "24x7", "security"],
        ),
    ]
    for sid, name, op, addr, lat, lng, rel, amenities in station_specs:
        db.add(
            Station(
                id=sid,
                name=name,
                operator_name=op,
                address=addr,
                latitude=lat,
                longitude=lng,
                geohash_5=encode_geohash(lat, lng, 5),
                reliability_score=rel,
                amenities=amenities,
            )
        )
    db.flush()

    chargers = [
        Charger(id="33333333-3333-3333-3333-333333333301", station_id="22222222-2222-2222-2222-222222222201", label="A1", connector_type=ConnectorType.CCS2.value, max_kw=60, status=ChargerStatus.AVAILABLE.value, price_per_kwh=18.5, last_heartbeat_at=now),
        Charger(id="33333333-3333-3333-3333-333333333302", station_id="22222222-2222-2222-2222-222222222201", label="A2", connector_type=ConnectorType.CCS2.value, max_kw=60, status=ChargerStatus.CHARGING.value, price_per_kwh=18.5, last_heartbeat_at=now),
        Charger(id="33333333-3333-3333-3333-333333333303", station_id="22222222-2222-2222-2222-222222222201", label="B1", connector_type=ConnectorType.TYPE2.value, max_kw=22, status=ChargerStatus.AVAILABLE.value, price_per_kwh=12.0, last_heartbeat_at=now),
        Charger(id="33333333-3333-3333-3333-333333333304", station_id="22222222-2222-2222-2222-222222222202", label="K1", connector_type=ConnectorType.CCS2.value, max_kw=120, status=ChargerStatus.CHARGING.value, price_per_kwh=22.0, last_heartbeat_at=now),
        Charger(id="33333333-3333-3333-3333-333333333305", station_id="22222222-2222-2222-2222-222222222202", label="K2", connector_type=ConnectorType.CCS2.value, max_kw=120, status=ChargerStatus.CHARGING.value, price_per_kwh=22.0, last_heartbeat_at=now),
        Charger(id="33333333-3333-3333-3333-333333333306", station_id="22222222-2222-2222-2222-222222222202", label="K3", connector_type=ConnectorType.CHADEMO.value, max_kw=50, status=ChargerStatus.SUSPECTED_FAULT.value, price_per_kwh=19.0, last_heartbeat_at=now),
        Charger(id="33333333-3333-3333-3333-333333333307", station_id="22222222-2222-2222-2222-222222222203", label="M1", connector_type=ConnectorType.CCS2.value, max_kw=50, status=ChargerStatus.FAULTY.value, price_per_kwh=18.0, last_heartbeat_at=now - timedelta(minutes=25)),
        Charger(id="33333333-3333-3333-3333-333333333308", station_id="22222222-2222-2222-2222-222222222203", label="M2", connector_type=ConnectorType.TYPE2.value, max_kw=11, status=ChargerStatus.AVAILABLE.value, price_per_kwh=11.5, last_heartbeat_at=now),
        Charger(id="33333333-3333-3333-3333-333333333309", station_id="22222222-2222-2222-2222-222222222204", label="W1", connector_type=ConnectorType.CCS2.value, max_kw=150, status=ChargerStatus.AVAILABLE.value, price_per_kwh=24.0, last_heartbeat_at=now),
        Charger(id="33333333-3333-3333-3333-333333333310", station_id="22222222-2222-2222-2222-222222222204", label="W2", connector_type=ConnectorType.CCS2.value, max_kw=150, status=ChargerStatus.CHARGING.value, price_per_kwh=24.0, last_heartbeat_at=now),
    ]
    db.add_all(chargers)
    db.flush()

    # Active sessions feeding wait-time estimation
    db.add_all(
        [
            ChargingSession(
                charger_id="33333333-3333-3333-3333-333333333302",
                user_id=driver2.id,
                started_at=now - timedelta(minutes=18),
                estimated_end_at=now + timedelta(minutes=14),
                start_soc=25.0,
                current_soc=58.0,
                target_soc=80.0,
                energy_kwh=19.2,
            ),
            ChargingSession(
                charger_id="33333333-3333-3333-3333-333333333304",
                user_id=driver1.id,
                started_at=now - timedelta(minutes=10),
                estimated_end_at=now + timedelta(minutes=16),
                start_soc=18.0,
                current_soc=46.0,
                target_soc=80.0,
                energy_kwh=21.8,
            ),
            ChargingSession(
                charger_id="33333333-3333-3333-3333-333333333305",
                user_id=driver2.id,
                started_at=now - timedelta(minutes=22),
                estimated_end_at=now + timedelta(minutes=6),
                start_soc=30.0,
                current_soc=71.0,
                target_soc=80.0,
                energy_kwh=28.4,
            ),
            ChargingSession(
                charger_id="33333333-3333-3333-3333-333333333310",
                user_id=driver1.id,
                started_at=now - timedelta(minutes=8),
                estimated_end_at=now + timedelta(minutes=20),
                start_soc=20.0,
                current_soc=40.0,
                target_soc=85.0,
                energy_kwh=16.5,
            ),
        ]
    )

    # Sample fault reports
    db.add_all(
        [
            FaultReport(
                charger_id="33333333-3333-3333-3333-333333333306",
                user_id=driver2.id,
                category=FaultCategory.WONT_START.value,
                description="Payment succeeded but handshake failed twice.",
                is_verified=False,
                status=FaultStatus.OPEN.value,
                confirm_votes=1,
            ),
            FaultReport(
                charger_id="33333333-3333-3333-3333-333333333307",
                user_id=driver1.id,
                category=FaultCategory.BROKEN_CABLE.value,
                description="Latch clip cracked, connector will not lock.",
                is_verified=True,
                status=FaultStatus.CONFIRMED.value,
                confirm_votes=3,
            ),
        ]
    )

    db.add(
        ChargerStatusLog(
            charger_id="33333333-3333-3333-3333-333333333307",
            previous_status=ChargerStatus.AVAILABLE.value,
            new_status=ChargerStatus.FAULTY.value,
            source=StatusSource.USER_REPORT.value,
            reason="Confirmed broken cable report",
        )
    )
    db.flush()
    from app.services.fault_service import recalculate_station_reliability
    for st in db.execute(select(Station)).scalars().all():
        recalculate_station_reliability(db, st)
    db.commit()
