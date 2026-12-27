# REST & WebSocket API Contracts (Frontend ↔ Backend Handoff)

Base URL (local): `http://localhost:8000`
Auth header for protected routes: `Authorization: Bearer <access_token>`

---

## 1. Live Map Pins
`GET /api/v1/stations?bbox=77.55,12.90,77.78,13.02&lat=12.9716&lng=77.5946&connector=CCS2&min_kw=50`

```json
[
  {
    "id": "22222222-2222-2222-2222-222222222201",
    "name": "Indiranagar Metro Hub",
    "operator_name": "Tata Power EZ",
    "address": "100 Feet Rd, Indiranagar, Bengaluru",
    "latitude": 12.9784,
    "longitude": 77.6412,
    "geohash_5": "tdr1z",
    "distance_km": 5.13,
    "reliability_score": 94.5,
    "pin_color": "GREEN",
    "available_count": 1,
    "total_count": 2,
    "faulty_count": 0,
    "min_wait_minutes": 0,
    "connector_types": ["CCS2"],
    "max_kw": 60.0
  }
]
```
`pin_color` mapping: `GREEN` (available now) · `AMBER` (charging/queue/suspected fault) · `RED` (all faulty/offline) · `GREY` (reserved).

---

## 2. Estimated Wait Time Breakdown
`GET /api/v1/stations/{station_id}/wait-time`

```json
{
  "station_id": "22222222-2222-2222-2222-222222222202",
  "station_name": "Koramangala Forum FastCharge",
  "min_wait_minutes": 6,
  "generated_at": "2026-12-27T04:40:00Z",
  "by_connector": [
    {
      "connector_type": "CCS2",
      "compatible_chargers": 2,
      "available_now": 0,
      "active_sessions": 2,
      "queued_bookings": 0,
      "estimated_wait_minutes": 6,
      "confidence": "HIGH",
      "basis": "Live charger status & SoC/session ETA telemetry"
    }
  ]
}
```
`confidence`: `HIGH` (live telemetry/free now) · `MEDIUM` (historical median) · `LOW` (fallback/suspected fault).

---

## 3. Book a Slot (Two-Phase Hold → Confirm → Check-In)

### Step A — Hold Slot (5-min TTL)
`POST /api/v1/bookings/hold` *(Auth required)*
```json
{
  "charger_id": "33333333-3333-3333-3333-333333333301",
  "start_time": "2026-12-27T06:00:00Z",
  "end_time": "2026-12-27T06:30:00Z"
}
```
**Responses:** `201 Created` (returns `status: "HELD"`, `hold_expires_at`, `checkin_code`) · `409 Conflict` (slot already held/booked OR charger is `FAULTY`/`OFFLINE`).

### Step B — Confirm Hold
`POST /api/v1/bookings/{booking_id}/confirm` *(Auth required)*
Returns `200 OK` with `status: "CONFIRMED"`, or `410 Gone` if the 5-min hold expired.

### Step C — Check In (Starts Live Charging Session)
`POST /api/v1/bookings/{booking_id}/checkin` *(Auth required)*
```json
{
  "checkin_code": "A7K2M9",
  "start_soc": 22.0,
  "target_soc": 80.0
}
```

### Step D — Cancel Booking
`DELETE /api/v1/bookings/{booking_id}` *(Auth required)*

---

## 4. Report a Faulty Charger

### Optional Photo Presign
`POST /api/v1/uploads/presign` *(Auth required)*
```json
{ "filename": "broken_latch.jpg", "content_type": "image/jpeg" }
```

### Submit Report
`POST /api/v1/chargers/{charger_id}/fault-reports` *(Auth required)*
```json
{
  "category": "BROKEN_CABLE",
  "description": "Connector lock clip is snapped off.",
  "photo_url": "https://cdn.evfinder.local/faults/abc_broken_latch.jpg"
}
```
Categories: `WONT_START` · `BROKEN_CABLE` · `SCREEN_DEAD` · `BLOCKED_ICED` · `SLOW_CHARGING` · `OTHER`.

**Response (`201 Created`):**
```json
{
  "report": { "id": "...", "status": "OPEN", "is_verified": true, "confirm_votes": 1, "fixed_votes": 0 },
  "charger_status": "SUSPECTED_FAULT",
  "station_reliability_score": 78.5,
  "impacted_booking_count": 1,
  "message": "Charger flagged as SUSPECTED_FAULT. Warning badge added to live map."
}
```
Duplicate report from same user within 6h returns `429 Too Many Requests`.

### Community / Operator Verification Vote
`POST /api/v1/fault-reports/{report_id}/verify` *(Auth required)*
```json
{ "vote": "CONFIRM_BROKEN" }
```
Valid votes: `CONFIRM_BROKEN` · `MARK_FIXED`.

---

## 5. Real-Time WebSocket Events
Connect: `ws://localhost:8000/ws?tiles=tdr1z,tdr1x&stations=22222222-2222-2222-2222-222222222201`

Envelope:
```json
{
  "event": "charger.faulted",
  "timestamp": "2026-12-27T04:45:00Z",
  "station_id": "22222222-2222-2222-2222-222222222201",
  "tile": "tdr1z",
  "data": {
    "charger_id": "33333333-3333-3333-3333-333333333301",
    "new_status": "SUSPECTED_FAULT",
    "impacted_booking_count": 1,
    "reliability_score": 78.5
  }
}
```
Events emitted: `connected` · `pong` · `status.updated` · `slot.held` · `slot.confirmed` · `slot.released` · `charger.faulted`.
