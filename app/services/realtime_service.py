"""In-memory WebSocket broadcaster keyed by geohash tile and station ID.

In production, replace internal subscriber fan-out with Redis Pub/Sub
(`pubsub:tile:{geohash_5}` and `pubsub:station:{id}`).
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket


class RealtimeBroker:
    def __init__(self) -> None:
        self._tile_subs: dict[str, set[WebSocket]] = defaultdict(set)
        self._station_subs: dict[str, set[WebSocket]] = defaultdict(set)
        self._conn_meta: dict[WebSocket, tuple[set[str], set[str]]] = {}

    async def connect(
        self,
        websocket: WebSocket,
        tiles: list[str] | None = None,
        stations: list[str] | None = None,
    ) -> None:
        await websocket.accept()
        tile_set = {t.strip() for t in (tiles or []) if t.strip()}
        station_set = {s.strip() for s in (stations or []) if s.strip()}
        self._conn_meta[websocket] = (tile_set, station_set)
        for t in tile_set:
            self._tile_subs[t].add(websocket)
        for s in station_set:
            self._station_subs[s].add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        meta = self._conn_meta.pop(websocket, None)
        if not meta:
            return
        tiles, stations = meta
        for t in tiles:
            self._tile_subs[t].discard(websocket)
        for s in stations:
            self._station_subs[s].discard(websocket)

    async def publish(
        self,
        event_type: str,
        payload: dict[str, Any],
        *,
        geohash_5: str | None = None,
        station_id: str | None = None,
    ) -> int:
        envelope = {
            "event": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "station_id": station_id,
            "tile": geohash_5,
            "data": payload,
        }
        targets: set[WebSocket] = set()
        if geohash_5 and geohash_5 in self._tile_subs:
            targets.update(self._tile_subs[geohash_5])
        if station_id and station_id in self._station_subs:
            targets.update(self._station_subs[station_id])

        dead: list[WebSocket] = []
        sent = 0
        for ws in targets:
            try:
                await ws.send_json(envelope)
                sent += 1
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)
        return sent

    def publish_fire_and_forget(
        self,
        event_type: str,
        payload: dict[str, Any],
        *,
        geohash_5: str | None = None,
        station_id: str | None = None,
    ) -> None:
        """Schedule broadcast safely when invoked from sync endpoints/tests."""
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(
                self.publish(event_type, payload, geohash_5=geohash_5, station_id=station_id)
            )
        except RuntimeError:
            # No active event loop (e.g., unit test calling service directly)
            pass


broker = RealtimeBroker()
