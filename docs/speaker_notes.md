# Round 1 Speaker Notes — Backend & Database (Person A)

Keep your section tight (~2.5 minutes) and hit the **why** behind each engineering decision.

---

### Slide 5: End-to-End Architecture (~40s)
> "We designed this as a **modular monolith** backed by **PostgreSQL + PostGIS** and **Redis**. The frontend only subscribes to WebSocket updates for the map tiles currently on screen, keeping bandwidth tiny. Inside the backend, four clean modules handle Station/Geo queries, Slot Booking Locks, Wait-Time Estimation, and Fault Triage — so we can build fast in Round 2 and split into microservices later if traffic demands it."

### Slide 6: Database Schema & Zero Double-Booking (~45s)
> "Our schema has **8 normalized tables** anchored by `stations`, `chargers`, `bookings`, `charging_sessions`, and `fault_reports`. Two database choices do the heavy lifting:
> 1. **PostGIS `GEOGRAPHY(POINT, 4326)` with a GiST index** gives sub-10ms bounding-box queries as the map grows to 100k+ stations.
> 2. To eliminate race conditions when two drivers tap the same slot simultaneously, we combine a **5-minute Redis `SET NX EX` hold lock** with a **PostgreSQL `EXCLUDE USING gist` constraint** on `(charger_id, slot_range)`. Even if two requests hit the DB at the exact same millisecond, the database physically forbids overlapping active bookings."

### Slide 7: Wait-Time Estimation & Fault Triage (~45s)
> "For **estimated waiting time**, we run a **min-heap simulation** across all healthy compatible chargers at a station. For each active session we calculate remaining time from live SoC telemetry and power rating, then assign queued drivers FIFO to whichever stall frees up first. When telemetry is missing, we fall back to the rolling historical median and return a **confidence tag** (`HIGH` / `MEDIUM` / `LOW`) so we never mislead drivers.
>
> For **fault reporting**, we deduplicate reports per user, weight verified photo reports higher, and transition chargers automatically: `AVAILABLE → SUSPECTED_FAULT → FAULTY`. The moment a charger is flagged, upcoming bookings are counted and alerted, and the station's `reliability_score` updates live."

### Slide 8: Edge Cases & Scalability (~20s)
> "A background sweeper runs every 30 seconds to expire abandoned 5-minute holds, auto-release confirmed bookings past the 10-minute check-in grace period, and mark silent chargers `OFFLINE` if heartbeats stop for 5 minutes. Every status change lands in the append-only `charger_status_logs` audit table, which we can partition monthly as we scale."

---

### Likely Judge Q&A (Crisp Answers)
1. **How do you know a charger works without owning hardware?**
   - We fuse three signals: OCPP/operator heartbeat feeds (timeout → `OFFLINE`), weighted crowd-sourced fault reports (with photo verification), and a dynamic station `reliability_score`.
2. **What if two users book the exact same slot at the same millisecond?**
   - Fast path rejects duplicates via Redis `SET NX EX` lock; correctness is guaranteed by PostgreSQL's `EXCLUDE USING gist` constraint returning `409 Conflict` to the second request.
3. **How do you stop spam or fake fault reports?**
   - Rate-limited to 1 open report per user per charger per 6 hours, weighted by `reporter_trust_score`, and requires a verified photo or ≥ 2 distinct users within 30 minutes to flag a charger (≥ 3 or operator to take it offline).
4. **How accurate is wait time without live SoC?**
   - We fall back to the historical median duration grouped by charger/connector type and surface a `LOW`/`MEDIUM`/`HIGH` confidence label directly in the API response.
