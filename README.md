# EV Charging Slot Finder — Backend & Database (Person A)

Complete backend service and production PostgreSQL + PostGIS database layer for the **EV Charging Slot Finder**.

## Quick Start (Local Demo — Zero Docker Needed)

```powershell
cd "C:\Users\Teja sahith\.gemini\antigravity\scratch\ev-charging-backend"
.\.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

- **Interactive Swagger UI (live demo):** http://localhost:8000/docs
- **Health check:** http://localhost:8000/health
- **WebSocket stream:** `ws://localhost:8000/ws?tiles=tdr1z,tdr1x`

### Demo Accounts (auto-seeded on startup)
| Role | Email | Password |
| :--- | :--- | :--- |
| Driver | `driver@evfinder.dev` | `evdemo123` |
| Driver | `aarav@evfinder.dev` | `evdemo123` |
| Driver | `meera@evfinder.dev` | `evdemo123` |
| Operator | `operator@evfinder.dev` | `evdemo123` |

## Run Tests

```powershell
.\.venv\Scripts\pytest -v
```

## Project Layout

```text
ev-charging-backend/
├── db/
│   ├── schema_postgis.sql     # Production PostgreSQL 15+ / PostGIS / btree_gist DDL
│   ├── seed_postgis.sql       # Sample SQL seed data (Bengaluru corridor)
│   └── redis_design.md        # Redis cache, distributed lock, and pub/sub key design
├── docs/
│   ├── api_contracts.md       # Exact REST & WebSocket JSON contracts for Frontend (Person B)
│   └── speaker_notes.md       # Round 1 pitch script & judge Q&A
├── app/
│   ├── main.py                # FastAPI entrypoint, CORS, WebSocket, background worker
│   ├── config.py              # Thresholds & env-driven config
│   ├── database.py            # SQLAlchemy engine & UTC helpers
│   ├── models.py              # All 8 ER tables
│   ├── schemas.py             # Pydantic v2 request/response schemas
│   ├── security.py            # scrypt password hashing + JWT auth
│   ├── seed.py                # Idempotent demo dataset loader
│   ├── services/              # Geo, booking lock, wait-time min-heap, fault triage, WS, sweeper
│   └── routers/               # Auth, stations/map/OCPP, bookings, faults
└── tests/
    └── test_api.py            # End-to-end API & edge-case tests
```

## Production PostgreSQL + PostGIS Setup (Round 2)

```bash
psql "$DATABASE_URL" -f db/schema_postgis.sql
psql "$DATABASE_URL" -f db/seed_postgis.sql
```
Set `DATABASE_URL` to your PostgreSQL connection string (with `psycopg` installed) and swap the in-memory lock / broadcaster in `booking_service.py` and `realtime_service.py` for Redis using the keys documented in `db/redis_design.md`.
