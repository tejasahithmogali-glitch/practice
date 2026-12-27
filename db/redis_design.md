# Redis Key Design (Cache, Locks & Real-Time Pub/Sub)

In local dev, the backend uses an in-memory lock & event broker behind clean service interfaces. In production (Round 2 / scale), swap those adapters with Redis using the exact keys below.

| Key Pattern | Type | TTL | Purpose |
| :--- | :--- | :--- | :--- |
| `station:{id}:summary` | Hash | `15s` | Cached available count, total count, min wait time, status badge for fast map pans |
| `lock:charger:{id}:{start_iso}` | String | `300s` | Distributed lock acquired with `SET key token NX EX 300` before attempting DB `INSERT` |
| `heartbeat:charger:{id}` | String | `300s` | Refreshed on every OCPP heartbeat; missing key flags stale/offline charger |
| `rate:fault:{user_id}:{charger_id}` | String | `21600s` | Deduplication guard (max 1 open report per user per charger per 6h) |
| `pubsub:tile:{geohash_5}` | Pub/Sub | — | Live broadcast channel for stations inside a ~5×5 km map tile |
| `pubsub:station:{id}` | Pub/Sub | — | Fine-grained channel for users viewing a station detail sheet |

## Why BOTH Redis Lock and PostgreSQL GiST Constraint?
- **Redis lock** (`SET ... NX EX`) absorbs burst traffic cheaply and rejects obvious duplicates in `< 1 ms`.
- **PostgreSQL `EXCLUDE USING gist`** is the *correctness guarantee* — even if Redis fails over or a clock skews, two overlapping `HELD`/`CONFIRMED`/`CHECKED_IN` rows can **never** coexist for the same charger.

## Horizontal WebSocket Fan-Out
When running multiple FastAPI instances:
1. Any instance mutating a charger/booking publishes a JSON event to `pubsub:tile:{geohash_5}`.
2. Every FastAPI instance subscribes to active tiles and forwards the event to connected WebSocket clients watching that tile.
