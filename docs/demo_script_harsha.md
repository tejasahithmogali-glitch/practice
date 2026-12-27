# Round 1 Demo Script & Speaker Notes — Frontend & UX (Harsha)

Total time for Harsha's section: **~2 minutes** (slides 1–4 + optional live UI click-through before handing off to Teja for backend/DB slides 5–8).

---

### Slide 1–2: Opening & Problem (~35s)
> "Hi, we're Teja and Harsha, and we built **VoltSlot** — an EV Charging Slot Finder that eliminates wasted trips and unpredictable queues. Today, drivers with low battery open a map, see a charger marked 'free,' drive 15 minutes, and arrive at a broken cable or a 40-minute queue. VoltSlot solves that in four steps."

### Slide 3–4: Features, User Flow & Frontend Architecture (~45s)
> "Our React + Leaflet PWA centers on a **live status map** with four clear color tokens — Green for available, Amber for busy/waiting, Red for faulty, and Grey for reserved. Users filter by connector type (`CCS2`, `Type 2`, `CHAdeMO`), charging speed, or 'Available now.' The frontend subscribes only to WebSocket updates for the visible map tiles and keeps a live connection indicator in the top bar."

### Optional Live Click-Through Narrative (~45s)
1. **Discover:** Point to Bengaluru map pins — Indiranagar (Green, `0m` wait), Koramangala (Amber, `~6m` wait), MG Road (Red stall flagged faulty).
2. **Check ETA:** Click **Koramangala Forum FastCharge** → highlight the `Wait Time by Connector` card (`HIGH` confidence backed by live SoC telemetry) and `Reliability` score.
3. **Book a Slot:** Click **Indiranagar Metro Hub** → Stall `A1` → **Book slot** → pick upcoming time → click **Demo Driver** → show the **5:00 live hold countdown**, click **Confirm Booking**, show the **Check-in PIN** and **Navigate** button.
4. **Report a Fault:** On any stall, click **Report fault** → tap `Broken cable` chip → attach sample photo → submit → show the instant status badge change, updated reliability score, and live WebSocket toast notification! Show the **Still broken? / Working now** community voting buttons under Recent Fault Reports.

### Handoff Line to Teja
> "Now Teja will walk through how the backend and PostgreSQL + PostGIS database guarantee zero double-bookings, compute those live wait times, and auto-triage fault reports."

---

### Quick Launch for Live Demo
- Terminal 1 (Backend): `.\.venv\Scripts\uvicorn app.main:app --reload --port 8000`
- Terminal 2 (Frontend): `cd frontend; npm run dev` → open `http://localhost:5173`
- Presentation Deck: open `docs/presentation_deck.html` in any browser (use `←`/`→` and `F` for fullscreen).
