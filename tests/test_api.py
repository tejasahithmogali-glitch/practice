"""End-to-end test suite verifying all Database & Backend flows and edge cases."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

# Isolate tests on an ephemeral SQLite DB with background worker disabled
os.environ["DATABASE_URL"] = "sqlite:///./test_ev_finder.db"
os.environ["ENABLE_BG_WORKER"] = "false"

import pytest
from fastapi.testclient import TestClient

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Booking, BookingStatus, Charger, ChargerStatus
from app.seed import seed_demo_data
from app.services.background_jobs import run_maintenance_sweep


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_demo_data(db)
    yield


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, email: str, password: str = "evdemo123") -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_health_and_live_map_bbox_filters(client: TestClient):
    assert client.get("/health").status_code == 200

    # All stations in Bengaluru bounding box
    resp = client.get(
        "/api/v1/stations",
        params={"bbox": "77.55,12.90,77.78,13.02", "lat": 12.9716, "lng": 77.5946},
    )
    assert resp.status_code == 200
    stations = resp.json()
    assert len(stations) == 4
    # Sorted nearest-first
    dists = [s["distance_km"] for s in stations]
    assert dists == sorted(dists)

    # Filter CCS2 >= 100kW
    fast = client.get("/api/v1/stations", params={"connector": "CCS2", "min_kw": 100}).json()
    assert {s["name"] for s in fast} == {
        "Koramangala Forum FastCharge",
        "Whitefield TechPark SuperHub",
    }

    # Available-only CCS2
    avail = client.get(
        "/api/v1/stations", params={"connector": "CCS2", "available_only": True}
    ).json()
    assert {s["name"] for s in avail} == {
        "Indiranagar Metro Hub",
        "Whitefield TechPark SuperHub",
    }


def test_wait_time_estimation_with_live_sessions(client: TestClient):
    # Koramangala has 2 active CCS2 sessions (~6 min and ~16 min remaining)
    resp = client.get("/api/v1/stations/22222222-2222-2222-2222-222222222202/wait-time")
    assert resp.status_code == 200
    data = resp.json()
    ccs2 = next(b for b in data["by_connector"] if b["connector_type"] == "CCS2")
    assert ccs2["available_now"] == 0
    assert ccs2["active_sessions"] == 2
    assert 3 <= ccs2["estimated_wait_minutes"] <= 10
    assert ccs2["confidence"] == "HIGH"


def test_booking_lifecycle_and_double_booking_guard(client: TestClient):
    t1 = _login(client, "driver@evfinder.dev")
    t2 = _login(client, "aarav@evfinder.dev")

    start = (datetime.now(timezone.utc) + timedelta(hours=1)).replace(microsecond=0)
    end = start + timedelta(minutes=30)
    charger_id = "33333333-3333-3333-3333-333333333301"  # Indiranagar A1 (AVAILABLE)

    # Driver 1 holds the slot
    hold = client.post(
        "/api/v1/bookings/hold",
        headers=_auth_headers(t1),
        json={"charger_id": charger_id, "start_time": start.isoformat(), "end_time": end.isoformat()},
    )
    assert hold.status_code == 201, hold.text
    booking = hold.json()
    assert booking["status"] == "HELD"

    # Driver 2 tries overlapping window -> 409 Conflict
    overlap_start = start + timedelta(minutes=15)
    overlap_end = end + timedelta(minutes=15)
    conflict = client.post(
        "/api/v1/bookings/hold",
        headers=_auth_headers(t2),
        json={
            "charger_id": charger_id,
            "start_time": overlap_start.isoformat(),
            "end_time": overlap_end.isoformat(),
        },
    )
    assert conflict.status_code == 409

    # Driver 1 confirms and checks in
    confirm = client.post(
        f"/api/v1/bookings/{booking['id']}/confirm",
        headers=_auth_headers(t1),
    )
    assert confirm.status_code == 200
    assert confirm.json()["status"] == "CONFIRMED"

    checkin = client.post(
        f"/api/v1/bookings/{booking['id']}/checkin",
        headers=_auth_headers(t1),
        json={"checkin_code": booking["checkin_code"], "start_soc": 22, "target_soc": 80},
    )
    assert checkin.status_code == 200
    assert checkin.json()["booking"]["status"] == "CHECKED_IN"
    assert checkin.json()["session_id"]

    # Booking a known FAULTY charger is rejected
    faulty = client.post(
        "/api/v1/bookings/hold",
        headers=_auth_headers(t2),
        json={
            "charger_id": "33333333-3333-3333-3333-333333333307",
            "start_time": start.isoformat(),
            "end_time": end.isoformat(),
        },
    )
    assert faulty.status_code == 409


def test_fault_reporting_dedupe_auto_flag_and_resolution(client: TestClient):
    t1 = _login(client, "driver@evfinder.dev")
    t2 = _login(client, "aarav@evfinder.dev")
    t3 = _login(client, "meera@evfinder.dev")
    t_op = _login(client, "operator@evfinder.dev")

    charger_id = "33333333-3333-3333-3333-333333333309"  # Whitefield W1 (AVAILABLE)

    # First place an upcoming booking so we verify impacted_booking_count > 0
    start = datetime.now(timezone.utc) + timedelta(hours=2)
    end = start + timedelta(minutes=30)
    b_resp = client.post(
        "/api/v1/bookings/hold",
        headers=_auth_headers(t1),
        json={"charger_id": charger_id, "start_time": start.isoformat(), "end_time": end.isoformat()},
    )
    assert b_resp.status_code == 201

    # Report 1 (no photo) -> stays AVAILABLE
    r1 = client.post(
        f"/api/v1/chargers/{charger_id}/fault-reports",
        headers=_auth_headers(t1),
        json={"category": "WONT_START", "description": "Timed out twice"},
    )
    assert r1.status_code == 201
    assert r1.json()["charger_status"] == "AVAILABLE"
    report_id = r1.json()["report"]["id"]

    # Duplicate report by same user within 6h -> 429
    dup = client.post(
        f"/api/v1/chargers/{charger_id}/fault-reports",
        headers=_auth_headers(t1),
        json={"category": "WONT_START"},
    )
    assert dup.status_code == 429

    # Report 2 by second distinct user -> auto-flagged SUSPECTED_FAULT
    r2 = client.post(
        f"/api/v1/chargers/{charger_id}/fault-reports",
        headers=_auth_headers(t2),
        json={"category": "BROKEN_CABLE"},
    )
    assert r2.status_code == 201
    assert r2.json()["charger_status"] == "SUSPECTED_FAULT"
    assert r2.json()["impacted_booking_count"] == 1
    r2_id = r2.json()["report"]["id"]

    # Report 3 by third distinct user -> auto-escalated to FAULTY
    r3 = client.post(
        f"/api/v1/chargers/{charger_id}/fault-reports",
        headers=_auth_headers(t3),
        json={"category": "SCREEN_DEAD"},
    )
    assert r3.status_code == 201
    assert r3.json()["charger_status"] == "FAULTY"
    r3_id = r3.json()["report"]["id"]

    # Operator resolves all open reports -> charger restored to AVAILABLE
    for rid in (report_id, r2_id, r3_id):
        res = client.post(
            f"/api/v1/fault-reports/{rid}/verify",
            headers=_auth_headers(t_op),
            json={"vote": "MARK_FIXED"},
        )
        assert res.status_code == 200
    assert res.json()["charger_status"] == "AVAILABLE"


def test_background_sweep_expires_holds_and_flags_stale_heartbeat(client: TestClient):
    t1 = _login(client, "driver@evfinder.dev")
    start = datetime.now(timezone.utc) + timedelta(hours=3)
    end = start + timedelta(minutes=30)
    charger_id = "33333333-3333-3333-3333-333333333303"

    b = client.post(
        "/api/v1/bookings/hold",
        headers=_auth_headers(t1),
        json={"charger_id": charger_id, "start_time": start.isoformat(), "end_time": end.isoformat()},
    ).json()

    # Force hold expiration & stale heartbeat in DB
    with SessionLocal() as db:
        booking = db.get(Booking, b["id"])
        booking.hold_expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
        ch = db.get(Charger, charger_id)
        ch.last_heartbeat_at = datetime.now(timezone.utc) - timedelta(minutes=15)
        db.commit()
        stats = run_maintenance_sweep(db)

    assert stats["expired_holds"] == 1
    assert stats["stale_chargers"] == 1

    with SessionLocal() as db:
        assert db.get(Booking, b["id"]).status == BookingStatus.EXPIRED.value
        assert db.get(Charger, charger_id).status == ChargerStatus.OFFLINE.value


def test_websocket_connect_and_ping(client: TestClient):
    with client.websocket_connect("/ws?tiles=tdr1z") as ws:
        msg = ws.receive_json()
        assert msg["event"] == "connected"
        assert "tdr1z" in msg["subscribed_tiles"]
        ws.send_text("ping")
        assert ws.receive_json()["event"] == "pong"
