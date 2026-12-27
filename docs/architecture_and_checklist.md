# EV Charging Slot Finder — End-to-End Architecture & 2-Person Checklist

> **Context:** Round 1 design & presentation (no coding required yet). Covers live charger status map, slot booking, estimated waiting time, and faulty charger reporting.

---

## 1. High-Level System Architecture

```mermaid
flowchart LR
    subgraph Client["Frontend Layer (Web / Mobile PWA)"]
        UI["React / Next.js UI"]
        Map["Map SDK (Mapbox / Leaflet)"]
        State["Client State (TanStack Query)"]
        WSClient["Live Updates (WebSocket / SSE)"]
    end

    subgraph Edge["Gateway & Security"]
        GW["API Gateway / Reverse Proxy"]
        Auth["Auth Middleware (JWT / OAuth2)"]
    end

    subgraph Backend["Backend Services (Node.js / FastAPI)"]
        StationSvc["Station & Geo Service"]
        BookingSvc["Booking & Slot Lock Service"]
        WaitSvc["Wait-Time Estimation Engine"]
        FaultSvc["Fault Report & Triage Service"]
        RTBroker["Real-Time Event Broadcaster"]
        Cron["Background Jobs (Expire Holds / Recalc ETA)"]
    end

    subgraph Data["Data & Cache Layer"]
        PG[("PostgreSQL + PostGIS")]
        Redis[("Redis (Cache, Locks, Pub/Sub)")]
        Obj["Object Storage (Fault Photos)"]
    end

    subgraph External["External Integrations"]
        OCPP["Charger Telemetry / OCPP Simulator"]
        Notify["Push / SMS / Email Notifications"]
    end

    UI --> GW
    Map --> GW
    State --> GW
    WSClient <--> RTBroker

    GW --> Auth
    Auth --> StationSvc
    Auth --> BookingSvc
    Auth --> WaitSvc
    Auth --> FaultSvc

    OCPP -->|"Heartbeats / Status"| StationSvc
    StationSvc --> PG
    StationSvc --> Redis
    BookingSvc --> PG
    BookingSvc --> Redis
    WaitSvc --> PG
    WaitSvc --> Redis
    FaultSvc --> PG
    FaultSvc --> Obj

    StationSvc -->|"status.updated"| RTBroker
    BookingSvc -->|"slot.updated"| RTBroker
    FaultSvc -->|"charger.faulted"| RTBroker
    RTBroker <--> Redis

    Cron --> PG
    Cron --> Redis
    BookingSvc --> Notify
    FaultSvc --> Notify
```

### Design Principles for Round 1
- **Modular Monolith first:** Keep Station, Booking, Wait-Time, and Fault modules cleanly separated inside one deployable backend (easy to explain, low operational complexity, ready to split into microservices later).
- **Single source of truth:** PostgreSQL + PostGIS stores durable state and prevents double-bookings; Redis accelerates geo-cached reads, distributed short-lived slot holds, and pub/sub fan-out.
- **Honest live status:** Combine charger heartbeat/OCPP status with crowd-sourced fault reports and active bookings to avoid sending drivers to dead stalls.

---

## 2. Frontend Architecture

| Concern | Recommended Choice | Purpose |
| :--- | :--- | :--- |
| **Framework** | React / Next.js (or Flutter for mobile) | Responsive PWA usable from phone while driving/parking |
| **Map Layer** | Mapbox GL / Leaflet + Marker Clustering | Live map with bounding-box queries, color-coded pins |
| **Server State** | TanStack Query | Caching, background refetch, optimistic UI for reports |
| **Real-Time** | WebSocket (with SSE/polling fallback) | Instant pin/slot status updates within viewed map region |
| **Auth** | JWT access token + HttpOnly refresh cookie | Secure login for booking & fault reporting |
| **Forms & Media** | React Hook Form + Zod + client image compression | Fast fault reporting with optional photo upload |

### Core Screens & User Flows
1. **Live Map Discovery:** Search/pan → fetches stations inside viewport bounding box + filters (connector type: CCS2/Type 2/CHAdeMO, min kW, available only, max wait time). Pin colors:
   - **Green:** Available now
   - **Amber:** Busy / queue (shows ETA wait badge)
   - **Red:** Faulty / offline / reported down
   - **Grey:** Reserved / maintenance
2. **Station Detail Sheet:** Connector list, live power rating, real-time slot grid (15–30 min windows), queue length, estimated wait time, reliability score, and recent fault alerts.
3. **Slot Booking Flow:** Select connector → select time window → backend places a **5-minute hold** → user confirms → booking QR / PIN + navigation deep link + countdown timer.
4. **Fault Reporting Flow:** One-tap report from station sheet or post-session prompt → choose reason (`Won't start`, `Broken cable`, `Screen dead`, `Blocked/ICE'd`, `Slow charging`) → optional photo → instant confirmation & station reliability update.
5. **My Bookings & Queue:** Active hold/booking status, cancel/reschedule, live wait-time updates, check-in button.

---

## 3. Backend Architecture

Recommended stack: **FastAPI (Python)** or **NestJS / Express + TypeScript (Node.js)** with OpenAPI/Swagger documentation.

### Core Modules & Responsibilities

1. **Station & Geo Service**
   - Bounding-box and radius queries (`ST_DWithin` / `ST_MakeEnvelope` in PostGIS).
   - Filters by connector type, kW speed, status, and availability window.
   - Ingests charger status updates (from OCPP 1.6J/2.0.1 webhook/WebSocket in production, or a simulator in Round 2).

2. **Booking & Slot Lock Service**
   - Prevents **double-booking** using PostgreSQL row locking / exclusion constraints (`EXCLUDE USING gist` on `(charger_id, tstzrange(start_time, end_time))`).
   - Two-phase flow:
     1. `HOLD` (expires after 5 minutes via Redis TTL + scheduled cleanup job).
     2. `CONFIRMED` (upon user confirmation / optional deposit).
   - Supports check-in grace period (e.g., 10 min late → auto-release slot and notify waitlisted/next user).

3. **Wait-Time Estimation Engine**
   - Computes per-station & per-connector-type estimated wait time so users choose wisely:
     ```text
     For each active charging session on a compatible connector:
       remaining_i = max(expected_end_i - now, avg_overrun_buffer)
       (refined using current SoC + target SoC + charger kW if telemetry exists)

     Queue Ahead = count(confirmed/waiting drivers ahead in FIFO or upcoming slots)

     Estimated Wait = simulate assigning each queued driver to the earliest
                      free compatible connector (min-heap over connector finish times)
     ```
   - **Cold-start / fallback:** If live telemetry (SoC) is unavailable, use rolling historical median session duration grouped by `(station_id, connector_type, hour_of_day)`.
   - **Output includes confidence:** e.g., `~12 min wait (High confidence — live telemetry)` vs `~20 min (Estimated — historical avg)`.

4. **Fault Report & Triage Service**
   - Deduplicates spam/duplicate reports (e.g., 1 open report per user per charger per 6h).
   - **Auto-flagging threshold:** E.g., 1 verified photo report or ≥ 2 distinct user reports within 30 minutes marks charger as `SUSPECTED_FAULT` (amber/warning badge); ≥ 3 reports or operator heartbeat loss marks `FAULTY` (red, hidden from auto-routing and existing upcoming bookings get notified/re-routed).
   - Tracks `trust_score` / reliability % per charger and user report credibility.

5. **Real-Time Event Broadcaster**
   - Redis Pub/Sub channels keyed by geo-tile (`tile:<geohash_5>`) or `station:<id>`.
   - Clients subscribe only to the map tiles currently in view → keeps bandwidth low and scales horizontally.

6. **Background Jobs / Scheduler**
   - Expire unconfirmed `HOLD` bookings every 30s.
   - Mark no-shows after grace period and emit `slot.updated`.
   - Detect stale charger heartbeats (no ping > 5 min → `UNKNOWN`/`OFFLINE`).
   - Recompute rolling average session durations & station reliability scores.

### API Surface (Representative Endpoints)

| Domain | Method & Path | Purpose |
| :--- | :--- | :--- |
| **Auth** | `POST /api/v1/auth/register`, `POST /login` | User registration & JWT issuance |
| **Stations** | `GET /api/v1/stations?bbox=...&connector=CCS2&min_kw=50` | Live map pins + summary wait time |
| **Station Detail** | `GET /api/v1/stations/:id` | Connectors, slot timeline, ETA, recent faults |
| **Availability** | `GET /api/v1/chargers/:id/slots?date=YYYY-MM-DD` | Bookable time slots for a charger |
| **Bookings** | `POST /api/v1/bookings/hold` | Place 5-min temporary slot hold |
| **Bookings** | `POST /api/v1/bookings/:id/confirm` | Confirm held booking |
| **Bookings** | `POST /api/v1/bookings/:id/checkin` | Start session / cancel hold timeout |
| **Bookings** | `DELETE /api/v1/bookings/:id` | Cancel booking & release slot |
| **Queue** | `GET /api/v1/stations/:id/wait-time` | Wait-time breakdown + confidence level |
| **Faults** | `POST /api/v1/chargers/:id/fault-reports` | Submit fault report (+ presigned photo URL) |
| **Faults** | `POST /api/v1/fault-reports/:id/verify` | Operator / community "Still broken / Fixed" vote |
| **Real-Time** | `WS /ws?tiles=tdr1y,tdr1z` | Live push for status, slot, wait-time, fault events |

---

## 4. Database Architecture (PostgreSQL + PostGIS + Redis)

### Entity-Relationship Diagram

```mermaid
erDiagram
    USERS ||--o{ VEHICLES : owns
    USERS ||--o{ BOOKINGS : creates
    USERS ||--o{ CHARGING_SESSIONS : runs
    USERS ||--o{ FAULT_REPORTS : submits

    STATIONS ||--|{ CHARGERS : contains
    CHARGERS ||--o{ BOOKINGS : reserved_by
    CHARGERS ||--o{ CHARGING_SESSIONS : hosts
    CHARGERS ||--o{ FAULT_REPORTS : receives
    CHARGERS ||--o{ CHARGER_STATUS_LOGS : records
    BOOKINGS ||--o| CHARGING_SESSIONS : starts

    USERS {
        uuid id PK
        string name
        string email UK
        string phone
        string role
        float reporter_trust_score
        timestamptz created_at
    }

    VEHICLES {
        uuid id PK
        uuid user_id FK
        string connector_type
        float battery_kwh
        float max_charge_kw
    }

    STATIONS {
        uuid id PK
        string name
        string operator_name
        string address
        geography location "PostGIS Point (4326)"
        float reliability_score
        jsonb amenities
        boolean is_active
    }

    CHARGERS {
        uuid id PK
        uuid station_id FK
        string label
        string connector_type
        float max_kw
        string status "AVAILABLE|CHARGING|RESERVED|SUSPECTED_FAULT|FAULTY|OFFLINE"
        float price_per_kwh
        timestamptz last_heartbeat_at
    }

    BOOKINGS {
        uuid id PK
        uuid user_id FK
        uuid charger_id FK
        tstzrange slot_range "GiST exclusion for overlap"
        string status "HELD|CONFIRMED|CHECKED_IN|COMPLETED|CANCELLED|EXPIRED|NO_SHOW"
        timestamptz hold_expires_at
        string checkin_code
        timestamptz created_at
    }

    CHARGING_SESSIONS {
        uuid id PK
        uuid booking_id FK
        uuid charger_id FK
        uuid user_id FK
        timestamptz started_at
        timestamptz estimated_end_at
        timestamptz ended_at
        float start_soc
        float current_soc
        float target_soc
        float energy_kwh
    }

    FAULT_REPORTS {
        uuid id PK
        uuid charger_id FK
        uuid user_id FK
        string category
        string description
        string photo_url
        string status "OPEN|CONFIRMED|RESOLVED|DISMISSED"
        int confirm_votes
        timestamptz created_at
        timestamptz resolved_at
    }

    CHARGER_STATUS_LOGS {
        bigserial id PK
        uuid charger_id FK
        string previous_status
        string new_status
        string source "OCPP|USER_REPORT|SYSTEM|OPERATOR"
        timestamptz created_at
    }
```

### Critical Indexing & Data Integrity Rules
1. **Geo-spatial index:** `CREATE INDEX idx_stations_location ON stations USING GIST (location);` — sub-10ms viewport queries even with 100k+ stations.
2. **Prevent double-booking at the DB level (no race conditions):**
   ```sql
   CREATE EXTENSION IF NOT EXISTS btree_gist;

   ALTER TABLE bookings
   ADD CONSTRAINT no_overlapping_active_bookings
   EXCLUDE USING gist (
     charger_id WITH =,
     slot_range WITH &&
   )
   WHERE (status IN ('HELD', 'CONFIRMED', 'CHECKED_IN'));
   ```
3. **Fault triage & timeline indexes:**
   - `FAULT_REPORTS (charger_id, status, created_at DESC)` for fast open-report lookup.
   - `BOOKINGS (status, hold_expires_at)` partial index for fast hold-expiry sweep.
   - `CHARGING_SESSIONS (charger_id, ended_at) WHERE ended_at IS NULL` for active sessions feeding wait-time estimation.
4. **Redis Key Design (Volatile / Real-Time State):**
   - `station:{id}:summary` (Hash, TTL 15s) — cached available count & ETA for map pins.
   - `lock:charger:{id}:{slot}` (String + NX + EX 300) — fast pre-check before DB write.
   - `heartbeat:charger:{id}` (String, TTL 300s) — auto-detect dead chargers via keyspace/sweep.
   - `pubsub:tile:{geohash}` — fan-out channel for WebSocket updates.

### Data Retention & Audit
- `CHARGER_STATUS_LOGS` is append-only (partition monthly when scaling) — powers **reliability score**, SLA reports, and historical wait-time analytics.
- Store fault photos in **object storage (S3 / R2 / GCS)** and save only the URL/key in PostgreSQL.

---

## 5. Key End-to-End Flows (Sequence Diagrams)

### A. Slot Booking with Double-Booking Protection

```mermaid
sequenceDiagram
    actor Driver
    participant FE as Frontend
    participant API as Booking Service
    participant R as Redis
    participant DB as PostgreSQL
    participant WS as Real-Time Broker

    Driver->>FE: Picks charger + 14:00-14:30 slot
    FE->>API: POST /bookings/hold
    API->>R: SET lock:charger:slot NX EX 300
    alt Already locked
        R-->>API: nil
        API-->>FE: 409 Conflict (slot taken)
    else Lock acquired
        API->>DB: INSERT bookings (HELD, slot_range)
        Note over DB: GiST exclusion constraint guarantees uniqueness
        DB-->>API: 201 Booking Created (hold_expires_at = +5m)
        API->>R: PUBLISH tile:geohash (slot.held)
        R->>WS: Broadcast update to map viewers
        API-->>FE: 201 Hold OK + countdown timer
        Driver->>FE: Clicks Confirm
        FE->>API: POST /bookings/:id/confirm
        API->>DB: UPDATE status = CONFIRMED
        API->>R: PUBLISH tile:geohash (slot.confirmed)
        API-->>FE: 200 Booking Confirmed + QR/PIN
    end
```

### B. Fault Reporting & Auto-Status Transition

```mermaid
sequenceDiagram
    actor Driver
    participant FE as Frontend
    participant API as Fault Service
    participant Obj as Object Storage
    participant DB as PostgreSQL
    participant WS as Real-Time Broker

    Driver->>FE: Reports "Broken cable" + photo
    FE->>API: POST /chargers/:id/fault-reports
    API->>Obj: Generate presigned upload URL
    FE->>Obj: Uploads compressed photo
    API->>DB: INSERT fault_reports (OPEN)
    API->>DB: Count distinct open reports (last 30 min)
    alt Threshold reached (e.g. >= 2 or verified photo)
        API->>DB: UPDATE chargers SET status = SUSPECTED_FAULT/FAULTY
        API->>DB: INSERT charger_status_logs (source=USER_REPORT)
        API->>WS: Broadcast charger.faulted + notify affected bookings
    end
    API-->>FE: 201 Report logged + thanks
```

---

## 6. Two-Person Checklist (Round 1 Presentation)

> **Status Snapshot (2026-12-27 10:27 IST):** Both Teja's **Database & Backend** (`10/10`, commit `0d20758`) and Harsha's **Frontend, UX & Presentation Deck** (`8/8`, commit `f2bbc2d`) are complete, verified (`6/6` backend tests + `vite build` succeeded), and pushed to [`tejasahithmogali-glitch/practice`](https://github.com/tejasahithmogali-glitch/practice). Only **live team rehearsal** (and optional Round 2 enhancements) remain!

### Person A — Teja (Focus: Database & Backend)
- [x] **Architecture ownership:** Finalized end-to-end architecture diagram covering API gateway, modular FastAPI backend, PostgreSQL+PostGIS, Redis, WebSocket broker, and OCPP/notifications.
- [x] **ER diagram & schema walkthrough:** Designed and implemented all 8 tables (`USERS`, `VEHICLES`, `STATIONS`, `CHARGERS`, `BOOKINGS`, `CHARGING_SESSIONS`, `FAULT_REPORTS`, `CHARGER_STATUS_LOGS`) in [`db/schema_postgis.sql`](https://github.com/tejasahithmogali-glitch/practice/blob/main/db/schema_postgis.sql) and `app/models.py` with sample seed data.
- [x] **Geo-query strategy:** PostGIS `GEOGRAPHY(POINT, 4326)` + GiST index SQL ready; bounding-box, Haversine distance sorting, geohash-5 tiles, and connector/kW filters implemented in `app/services/geo_service.py`.
- [x] **Double-booking prevention:** Implemented 2-step `HELD → CONFIRMED` slot flow with per-charger lock (`app/services/booking_service.py`), Redis key design (`db/redis_design.md`), PostgreSQL `EXCLUDE USING gist` constraint, and 5-min expiry sweep.
- [x] **Wait-time estimation formula:** Implemented min-heap queue simulation with live SoC/ETA telemetry, historical median fallback, and `HIGH`/`MEDIUM`/`LOW` confidence labels (`app/services/wait_time_service.py`).
- [x] **Fault reporting state machine:** Implemented 6h deduplication, photo verification weighting, auto-triage (`AVAILABLE → SUSPECTED_FAULT → FAULTY`), impacted booking count, community/operator resolution, and dynamic `reliability_score` (`app/services/fault_service.py`).
- [x] **API contract draft:** Published exact REST + WebSocket JSON contracts in [`docs/api_contracts.md`](https://github.com/tejasahithmogali-glitch/practice/blob/main/docs/api_contracts.md) (plus live Swagger UI at `/docs`, 19 routes).
- [x] **Non-functional & edge-case talking points:** Documented and covered race conditions, stale charger heartbeats, no-shows (grace period auto-release), spam/fake fault reports, and telemetry fallback in `app/services/background_jobs.py` and `docs/speaker_notes.md`.
- [x] **Scalability roadmap (1 slide):** Documented modular monolith → read replicas + Redis geo-tile caching → partitioned status logs → OCPP microservice ingestion (included in `db/redis_design.md` & `docs/speaker_notes.md`).
- [x] **Bonus — Runnable backend, tests & GitHub push:** Verified `6/6` automated tests in `tests/test_api.py` and pushed clean commit `0d20758` to `tejasahithmogali-glitch/practice`.

### Person B — Harsha (Focus: Frontend, UX & Presentation Story)
- [x] **Problem & persona slide:** Built into Slides 1–2 of `docs/presentation_deck.html` (ghost availability, blind queues, race conditions + EV commuter persona).
- [x] **Live map wireframe/mockup:** Implemented interactive Leaflet map (`frontend/src/components/LiveMap.jsx`) with `GREEN`/`AMBER`/`RED`/`GREY` pins, wait-time badges, connector/kW/available filters, and legend.
- [x] **Station detail & slot picker mockup:** Implemented `frontend/src/components/StationSheet.jsx` with per-connector wait-time breakdown, confidence badge, reliability score, amenities, directions, and live slot picker.
- [x] **Booking flow UI:** Implemented `frontend/src/components/BookingModal.jsx` and `MyBookingsDrawer.jsx` with live 5:00 hold countdown → Confirm → Check-in PIN/QR → Google Maps deep link → Cancel.
- [x] **Fault reporting UI:** Implemented `frontend/src/components/FaultModal.jsx` with 1-tap category chips, optional presigned photo input, instant status/reliability feedback, and "Still broken? / Working now" voting buttons.
- [x] **Frontend architecture slide:** Included in Slide 4 of `docs/presentation_deck.html`; implemented React 18 + Vite PWA (`manifest.json`), REST client (`api.js`), and auto-reconnecting `useLiveUpdates` WebSocket hook with live status pill.
- [x] **Design system & slide deck layout:** Built consistent status tokens in `frontend/src/styles.css` and a self-contained keyboard-navigable 9-slide deck in `docs/presentation_deck.html`.
- [x] **Demo script / click-through narrative:** Written in `docs/demo_script_harsha.md` (Discover → Check ETA → Hold & Confirm → Report fault & vote → handoff to Teja).

### Shared Checkpoints (Teja & Harsha Together)
- [x] **Align API ↔ UI data fields:** Every UI element in `frontend/src/` maps 1-to-1 to Teja's REST & WebSocket contracts in `docs/api_contracts.md`.
- [x] **Walk through 1 happy path + 2 failure paths:** Covered in both backend tests (`tests/test_api.py`) and interactive frontend flows (normal hold/confirm/check-in, 409 double-booking rejection, fault auto-triage & recovery).
- [x] **Decide tech stack story & Round 2 MVP scope:** Finalized end-to-end as React 18 + Vite + Leaflet PWA ↔ FastAPI + SQLAlchemy + PostgreSQL/PostGIS + Redis + WebSocket.
- [ ] **Time-boxed rehearsal:** Practice the 3–5 min pitch out loud together — Harsha drives slides 1–4 + UI demo; Teja drives slides 5–8 (architecture, DB integrity, wait-time logic, fault triage, scalability).
- [x] **Q&A prep:** Crisp judge answers drafted in `docs/speaker_notes.md` (review together before presenting):
  - *"How do you know a charger is truly working without hardware access?"* (OCPP/operator feeds + heartbeat timeouts + weighted crowd-sourced reports + reliability scores.)
  - *"What if two users book the exact same slot at the same millisecond?"* (Redis lock + PostgreSQL GiST exclusion constraint.)
  - *"How do you prevent fake fault reports?"* (1 report per user per window + trust score + multi-user/photo threshold before taking a stall offline.)
  - *"How accurate is wait time without SoC telemetry?"* (Fallback to rolling historical median by station, connector, and hour, labeled with confidence.)

---

## 7. Suggested Round 1 Slide Outline (8–10 Slides)

1. **Title & One-Liner:** EV Charging Slot Finder — Zero wasted trips, predictable waits.
2. **The Problem:** Broken chargers, ghost availability, unpredictable queues.
3. **Core Features Overview:** Live Map · Book a Slot · Wait-Time ETA · Fault Reporting.
4. **User Journey Mockups:** End-to-end screens (Harsha leads).
5. **End-to-End Architecture:** Frontend ↔ Backend ↔ PostGIS/Redis ↔ Real-Time (Teja leads).
6. **Database Schema & Integrity:** ER diagram + GiST no-double-book constraint + PostGIS geo-index (Teja leads).
7. **Smart Wait-Time & Fault Triage:** How ETA simulation & auto-fault detection work (Teja leads).
8. **Edge Cases & Scalability:** Concurrency, no-shows, stale heartbeats, fake reports, Round 2 roadmap (Teja leads).
9. **Round 2 Execution Plan:** MVP build plan + simulator strategy (Teja & Harsha).
