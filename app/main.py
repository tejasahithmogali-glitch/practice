"""FastAPI entrypoint: REST API, WebSocket live updates, startup seeding, background sweeper."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal, get_db, init_db
from app.routers import auth, bookings, faults, stations
from app.seed import seed_demo_data
from app.services.background_jobs import background_worker_loop, run_maintenance_sweep
from app.services.realtime_service import broker


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    with SessionLocal() as db:
        seed_demo_data(db)

    stop_event = asyncio.Event()
    worker_task = None
    if settings.enable_bg_worker:
        worker_task = asyncio.create_task(background_worker_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        if worker_task:
            worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "Backend & Database service for the EV Charging Slot Finder: "
        "live map status, double-booking-safe slot holds, min-heap wait-time ETA, "
        "and crowd-sourced fault reporting with auto-triage."
    ),
    lifespan=lifespan,
)

_origins = [o.strip() for o in settings.allowed_origins.split(",") if o.strip()] or ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=("*" not in _origins),
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(stations.router)
app.include_router(bookings.router)
app.include_router(faults.router)


@app.get("/health", tags=["System"])
def health_check() -> dict:
    return {"status": "ok", "service": settings.app_name, "version": settings.app_version}


@app.post("/api/v1/admin/sweep", tags=["System"])
def trigger_maintenance_sweep(db: Session = Depends(get_db)) -> dict[str, int]:
    """Manually trigger hold expiry, no-show release, and stale heartbeat sweep."""
    return run_maintenance_sweep(db)


@app.websocket("/ws")
async def websocket_live_updates(
    websocket: WebSocket,
    tiles: str | None = Query(default=None, description="Comma-separated geohash-5 tiles"),
    stations_param: str | None = Query(
        default=None, alias="stations", description="Comma-separated station IDs"
    ),
) -> None:
    tile_list = tiles.split(",") if tiles else []
    station_list = stations_param.split(",") if stations_param else []
    await broker.connect(websocket, tiles=tile_list, stations=station_list)
    try:
        await websocket.send_json(
            {
                "event": "connected",
                "subscribed_tiles": [t.strip() for t in tile_list if t.strip()],
                "subscribed_stations": [s.strip() for s in station_list if s.strip()],
            }
        )
        while True:
            msg = await websocket.receive_text()
            if msg.strip().lower() == "ping":
                await websocket.send_json({"event": "pong"})
    except WebSocketDisconnect:
        broker.disconnect(websocket)
