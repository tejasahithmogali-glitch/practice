-- =============================================================================
-- EV Charging Slot Finder — Production Database Schema
-- Target: PostgreSQL 15+ with PostGIS & btree_gist extensions
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- -----------------------------------------------------------------------------
-- ENUMS
-- -----------------------------------------------------------------------------
DO $$ BEGIN
    CREATE TYPE user_role AS ENUM ('DRIVER', 'OPERATOR', 'ADMIN');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE connector_type AS ENUM ('CCS2', 'TYPE2', 'CHADEMO', 'GB_T');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE charger_status AS ENUM (
        'AVAILABLE',
        'CHARGING',
        'RESERVED',
        'SUSPECTED_FAULT',
        'FAULTY',
        'OFFLINE'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE booking_status AS ENUM (
        'HELD',
        'CONFIRMED',
        'CHECKED_IN',
        'COMPLETED',
        'CANCELLED',
        'EXPIRED',
        'NO_SHOW'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE fault_category AS ENUM (
        'WONT_START',
        'BROKEN_CABLE',
        'SCREEN_DEAD',
        'BLOCKED_ICED',
        'SLOW_CHARGING',
        'OTHER'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE fault_status AS ENUM ('OPEN', 'CONFIRMED', 'RESOLVED', 'DISMISSED');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE status_source AS ENUM ('OCPP', 'USER_REPORT', 'SYSTEM', 'OPERATOR');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- -----------------------------------------------------------------------------
-- 1. USERS
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                  VARCHAR(120) NOT NULL,
    email                 VARCHAR(255) NOT NULL UNIQUE,
    password_hash         VARCHAR(255) NOT NULL,
    phone                 VARCHAR(30),
    role                  user_role NOT NULL DEFAULT 'DRIVER',
    reporter_trust_score  NUMERIC(4, 3) NOT NULL DEFAULT 1.000
                          CHECK (reporter_trust_score >= 0.100 AND reporter_trust_score <= 2.000),
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- -----------------------------------------------------------------------------
-- 2. VEHICLES
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vehicles (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    model_name       VARCHAR(120) NOT NULL,
    connector_type   connector_type NOT NULL,
    battery_kwh      NUMERIC(6, 2) NOT NULL CHECK (battery_kwh > 0),
    max_charge_kw    NUMERIC(6, 2) NOT NULL CHECK (max_charge_kw > 0),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_vehicles_user_id ON vehicles(user_id);

-- -----------------------------------------------------------------------------
-- 3. STATIONS (PostGIS Geography Point, SRID 4326)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stations (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name               VARCHAR(160) NOT NULL,
    operator_name      VARCHAR(120) NOT NULL,
    address            TEXT NOT NULL,
    location           GEOGRAPHY(POINT, 4326) NOT NULL,
    geohash_5          VARCHAR(8) NOT NULL,
    reliability_score  NUMERIC(5, 2) NOT NULL DEFAULT 100.00
                       CHECK (reliability_score >= 0 AND reliability_score <= 100),
    amenities          JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_active          BOOLEAN NOT NULL DEFAULT TRUE,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Fast bounding-box and ST_DWithin radius queries
CREATE INDEX IF NOT EXISTS idx_stations_location ON stations USING GIST (location);
CREATE INDEX IF NOT EXISTS idx_stations_geohash ON stations(geohash_5) WHERE is_active = TRUE;

-- -----------------------------------------------------------------------------
-- 4. CHARGERS (individual connectors / stalls inside a station)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS chargers (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    station_id         UUID NOT NULL REFERENCES stations(id) ON DELETE CASCADE,
    label              VARCHAR(40) NOT NULL,
    connector_type     connector_type NOT NULL,
    max_kw             NUMERIC(6, 2) NOT NULL CHECK (max_kw > 0),
    status             charger_status NOT NULL DEFAULT 'AVAILABLE',
    price_per_kwh      NUMERIC(8, 2) NOT NULL CHECK (price_per_kwh >= 0),
    last_heartbeat_at  TIMESTAMPTZ,
    UNIQUE (station_id, label)
);

CREATE INDEX IF NOT EXISTS idx_chargers_station_status ON chargers(station_id, status);
CREATE INDEX IF NOT EXISTS idx_chargers_connector_kw ON chargers(connector_type, max_kw);
CREATE INDEX IF NOT EXISTS idx_chargers_heartbeat ON chargers(last_heartbeat_at)
    WHERE status NOT IN ('FAULTY', 'OFFLINE');

-- -----------------------------------------------------------------------------
-- 5. BOOKINGS (with database-level double-booking prevention)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bookings (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    charger_id       UUID NOT NULL REFERENCES chargers(id) ON DELETE CASCADE,
    start_time       TIMESTAMPTZ NOT NULL,
    end_time         TIMESTAMPTZ NOT NULL,
    slot_range       TSTZRANGE GENERATED ALWAYS AS (tstzrange(start_time, end_time, '[)')) STORED,
    status           booking_status NOT NULL DEFAULT 'HELD',
    hold_expires_at  TIMESTAMPTZ,
    checkin_code     VARCHAR(12) NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (end_time > start_time)
);

-- CRITICAL INTEGRITY CONSTRAINT:
-- Guarantees zero overlapping active bookings even under concurrent requests.
ALTER TABLE bookings
    DROP CONSTRAINT IF EXISTS no_overlapping_active_bookings;
ALTER TABLE bookings
    ADD CONSTRAINT no_overlapping_active_bookings
    EXCLUDE USING gist (
        charger_id WITH =,
        slot_range WITH &&
    )
    WHERE (status IN ('HELD', 'CONFIRMED', 'CHECKED_IN'));

-- Fast sweep for expired holds & upcoming reservations
CREATE INDEX IF NOT EXISTS idx_bookings_hold_expiry
    ON bookings(hold_expires_at)
    WHERE status = 'HELD';
CREATE INDEX IF NOT EXISTS idx_bookings_user_created
    ON bookings(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_bookings_charger_time
    ON bookings(charger_id, start_time)
    WHERE status IN ('HELD', 'CONFIRMED', 'CHECKED_IN');

-- -----------------------------------------------------------------------------
-- 6. CHARGING_SESSIONS (feeds live wait-time ETA & historical medians)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS charging_sessions (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    booking_id        UUID UNIQUE REFERENCES bookings(id) ON DELETE SET NULL,
    charger_id        UUID NOT NULL REFERENCES chargers(id) ON DELETE CASCADE,
    user_id           UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    started_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    estimated_end_at  TIMESTAMPTZ,
    ended_at          TIMESTAMPTZ,
    start_soc         NUMERIC(5, 2) CHECK (start_soc >= 0 AND start_soc <= 100),
    current_soc       NUMERIC(5, 2) CHECK (current_soc >= 0 AND current_soc <= 100),
    target_soc        NUMERIC(5, 2) DEFAULT 80.00 CHECK (target_soc > 0 AND target_soc <= 100),
    energy_kwh        NUMERIC(8, 3) NOT NULL DEFAULT 0.000
);

CREATE INDEX IF NOT EXISTS idx_sessions_active_charger
    ON charging_sessions(charger_id)
    WHERE ended_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_sessions_history
    ON charging_sessions(charger_id, started_at DESC)
    WHERE ended_at IS NOT NULL;

-- -----------------------------------------------------------------------------
-- 7. FAULT_REPORTS (crowd-sourced + photo verified)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fault_reports (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    charger_id     UUID NOT NULL REFERENCES chargers(id) ON DELETE CASCADE,
    user_id        UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category       fault_category NOT NULL,
    description    TEXT,
    photo_url      TEXT,
    is_verified    BOOLEAN NOT NULL DEFAULT FALSE,
    status         fault_status NOT NULL DEFAULT 'OPEN',
    confirm_votes  INTEGER NOT NULL DEFAULT 0,
    fixed_votes    INTEGER NOT NULL DEFAULT 0,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at    TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_fault_reports_charger_open
    ON fault_reports(charger_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_fault_reports_dedupe
    ON fault_reports(charger_id, user_id, created_at DESC);

-- -----------------------------------------------------------------------------
-- 8. CHARGER_STATUS_LOGS (append-only audit trail; partition monthly at scale)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS charger_status_logs (
    id               BIGSERIAL PRIMARY KEY,
    charger_id       UUID NOT NULL REFERENCES chargers(id) ON DELETE CASCADE,
    previous_status  charger_status,
    new_status       charger_status NOT NULL,
    source           status_source NOT NULL,
    reason           TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_status_logs_charger_time
    ON charger_status_logs(charger_id, created_at DESC);

-- =============================================================================
-- EXAMPLE GEO-SPATIAL QUERY (Map Bounding Box + Filters)
-- =============================================================================
-- SELECT s.id, s.name, ST_Y(s.location::geometry) AS lat, ST_X(s.location::geometry) AS lng,
--        COUNT(c.id) FILTER (WHERE c.status = 'AVAILABLE') AS available_count,
--        COUNT(c.id) AS total_count
-- FROM stations s
-- JOIN chargers c ON c.station_id = s.id
-- WHERE s.is_active = TRUE
--   AND s.location && ST_MakeEnvelope(:min_lng, :min_lat, :max_lng, :max_lat, 4326)::geography
--   AND (:connector IS NULL OR c.connector_type = :connector::connector_type)
--   AND (:min_kw IS NULL OR c.max_kw >= :min_kw)
-- GROUP BY s.id;
