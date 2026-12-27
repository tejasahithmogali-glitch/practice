# VoltSlot — EV Charging Slot Finder (Full End-to-End Project)

Complete **Frontend (Harsha)** + **Backend & Database (Teja)** + **Round 1 Presentation Deck** for the EV Charging Slot Finder.

## Quick Start (Zero Docker Needed)

### 1. Backend API (Teja — port `8000`)
```powershell
cd "C:\Users\Teja sahith\.gemini\antigravity\scratch\ev-charging-backend"
.\.venv\Scripts\uvicorn app.main:app --reload --port 8000
```
- **Swagger UI:** http://localhost:8000/docs
- **Health check:** http://localhost:8000/health
- **WebSocket stream:** `ws://localhost:8000/ws?tiles=tdr1z,tdr1x`

### 2. Frontend PWA (Harsha — port `5173`)
```powershell
cd "C:\Users\Teja sahith\.gemini\antigravity\scratch\ev-charging-backend\frontend"
npm install
npm run dev
```
- **App URL:** http://localhost:5173 *(proxies `/api` and `/ws` directly to FastAPI on `:8000`)*

### 3. Round 1 Slide Deck
Open `docs/presentation_deck.html` in any browser (`←` / `→` arrows to navigate, `F` for fullscreen).

### Demo Accounts (auto-seeded on startup)
| Role | Email | Password |
| :--- | :--- | :--- |
| Driver | `driver@evfinder.dev` | `evdemo123` |
| Driver | `aarav@evfinder.dev` | `evdemo123` |
| Driver | `meera@evfinder.dev` | `evdemo123` |
| Operator | `operator@evfinder.dev` | `evdemo123` |

## Run Tests & Build

```powershell
# Backend tests (6/6)
.\.venv\Scripts\pytest -v

# Frontend production build
cd frontend
npm run build
```

## Project Layout

```text
ev-charging-backend/
├── frontend/                  # Person B (Harsha): React 18 + Vite + Leaflet PWA
│   ├── public/manifest.json   # PWA manifest
│   ├── vite.config.js         # Dev proxy (/api, /ws -> localhost:8000)
│   └── src/
│       ├── api.js             # REST client aligned to docs/api_contracts.md
│       ├── styles.css         # VoltSlot status design system
│       ├── hooks/useLiveUpdates.js
│       └── components/        # TopBar, LiveMap, StationSheet, BookingModal, FaultModal, AuthModal, MyBookingsDrawer
├── app/                       # Person A (Teja): FastAPI + SQLAlchemy backend (19 routes)
├── db/
│   ├── schema_postgis.sql     # Production PostgreSQL 15+ / PostGIS / btree_gist DDL
│   ├── seed_postgis.sql       # Sample SQL seed data (Bengaluru corridor)
│   └── redis_design.md        # Redis cache, distributed lock, and pub/sub key design
├── docs/
│   ├── presentation_deck.html # Interactive 9-slide Round 1 pitch deck
│   ├── demo_script_harsha.md  # Harsha's click-through demo script & handoff cues
│   ├── speaker_notes.md       # Teja's talking points & judge Q&A
│   ├── api_contracts.md       # Exact REST & WebSocket JSON contracts
│   └── architecture_and_checklist.md
└── tests/test_api.py          # End-to-end backend & edge-case tests
```

## Production PostgreSQL + PostGIS Setup (Round 2)

```bash
psql "$DATABASE_URL" -f db/schema_postgis.sql
psql "$DATABASE_URL" -f db/seed_postgis.sql
```
Set `DATABASE_URL` to your PostgreSQL connection string and swap the in-memory lock / broadcaster in `booking_service.py` and `realtime_service.py` for Redis using `db/redis_design.md`.
