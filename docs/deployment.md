# VoltSlot Deployment Guide (Free Public URLs in ~5 Minutes)

Deploy the **Backend (FastAPI)** on **Render** and the **Frontend (React + Vite PWA)** on **Vercel** directly from your GitHub repo (`tejasahithmogali-glitch/practice`).

---

## Step 1 — Deploy Backend on Render (`voltslot-api`)

1. Go to https://dashboard.render.com → **New** → **Blueprint** (or **Web Service**).
2. Connect GitHub repo: **`tejasahithmogali-glitch/practice`** (branch `main`).
3. If using **Blueprint**, Render auto-reads `render.yaml`.
   If using **Web Service** manually:
   - **Runtime:** Python 3
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Health Check Path:** `/health`
   - **Env Vars:**
     - `DATABASE_URL` = `sqlite:///./ev_finder.db` *(instant demo; swap to PostgreSQL URL for persistent production DB)*
     - `JWT_SECRET` = *(generate random secret)*
     - `ALLOWED_ORIGINS` = `*` *(later tighten to your Vercel URL, e.g. `https://voltslot.vercel.app`)*
     - `ENABLE_BG_WORKER` = `true`
4. Copy your deployed backend URL (e.g., `https://voltslot-api.onrender.com`).
5. Verify: open `https://<your-api>/health` and `https://<your-api>/docs`.

> **Note:** On Render's free tier, the SQLite file resets on redeploy/sleep and auto-re-seeds demo stations, users, and sessions on startup — ideal for hackathon judging. For persistent data in Round 2, attach PostgreSQL + PostGIS and apply `db/schema_postgis.sql`.

---

## Step 2 — Deploy Frontend on Vercel (`voltslot`)

1. Go to https://vercel.com/new → Import **`tejasahithmogali-glitch/practice`**.
2. Set **Root Directory** to `frontend`.
3. Framework preset auto-detects **Vite** (`npm run build` → `dist`).
4. Add Environment Variable:
   - `VITE_API_BASE_URL` = `https://<your-render-api-url>` *(no trailing slash!)*
   *(WebSocket origin `wss://...` is derived automatically from `VITE_API_BASE_URL`.)*
5. Click **Deploy** — you'll get a live public link like `https://voltslot.vercel.app`.

---

## Step 3 — Tighten CORS (Optional)

Back in Render → Environment Variables, update:
```text
ALLOWED_ORIGINS=https://voltslot.vercel.app
```
and redeploy.

---

## Alternative: Local / Cloud Docker Compose (Round 2)

```bash
docker compose up --build
```
Brings up **PostgreSQL 16 + PostGIS 3.4** (auto-initialized with `db/schema_postgis.sql` and `db/seed_postgis.sql`), **Redis 7**, and the **VoltSlot API** on `:8000`.
