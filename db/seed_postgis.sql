-- =============================================================================
-- EV Charging Slot Finder — Sample PostGIS Seed Data (Bengaluru corridor)
-- =============================================================================

INSERT INTO users (id, name, email, password_hash, phone, role, reporter_trust_score) VALUES
    ('11111111-1111-1111-1111-111111111101', 'Demo Driver', 'driver@evfinder.dev', 'scrypt$demo', '+91-9800000001', 'DRIVER', 1.200),
    ('11111111-1111-1111-1111-111111111102', 'Aarav Rao', 'aarav@evfinder.dev', 'scrypt$demo', '+91-9800000002', 'DRIVER', 1.000),
    ('11111111-1111-1111-1111-111111111103', 'Grid Operator', 'operator@evfinder.dev', 'scrypt$demo', '+91-9800000003', 'OPERATOR', 1.800)
ON CONFLICT (email) DO NOTHING;

INSERT INTO stations (id, name, operator_name, address, location, geohash_5, reliability_score, amenities) VALUES
    ('22222222-2222-2222-2222-222222222201', 'Indiranagar Metro Hub', 'Tata Power EZ', '100 Feet Rd, Indiranagar, Bengaluru',
     ST_SetSRID(ST_MakePoint(77.6412, 12.9784), 4326)::geography, 'tdr1z', 94.50, '["cafe","restroom","covered","24x7"]'::jsonb),
    ('22222222-2222-2222-2222-222222222202', 'Koramangala Forum FastCharge', 'Ather/Zeon Grid', 'Hosur Rd, Koramangala, Bengaluru',
     ST_SetSRID(ST_MakePoint(77.6114, 12.9345), 4326)::geography, 'tdr1x', 82.00, '["mall","restroom","wifi"]'::jsonb),
    ('22222222-2222-2222-2222-222222222203', 'MG Road Plaza Chargers', 'Statiq Network', 'Church St, MG Road, Bengaluru',
     ST_SetSRID(ST_MakePoint(77.6066, 12.9756), 4326)::geography, 'tdr1w', 68.00, '["parking","cafe"]'::jsonb),
    ('22222222-2222-2222-2222-222222222204', 'Whitefield TechPark SuperHub', 'ChargeZone', 'ITPL Main Rd, Whitefield, Bengaluru',
     ST_SetSRID(ST_MakePoint(77.7365, 12.9850), 4326)::geography, 'tdr4p', 97.20, '["food_court","restroom","24x7","security"]'::jsonb)
ON CONFLICT (id) DO NOTHING;

INSERT INTO chargers (id, station_id, label, connector_type, max_kw, status, price_per_kwh, last_heartbeat_at) VALUES
    ('33333333-3333-3333-3333-333333333301', '22222222-2222-2222-2222-222222222201', 'A1', 'CCS2', 60, 'AVAILABLE', 18.50, now()),
    ('33333333-3333-3333-3333-333333333302', '22222222-2222-2222-2222-222222222201', 'A2', 'CCS2', 60, 'CHARGING', 18.50, now()),
    ('33333333-3333-3333-3333-333333333303', '22222222-2222-2222-2222-222222222201', 'B1', 'TYPE2', 22, 'AVAILABLE', 12.00, now()),
    ('33333333-3333-3333-3333-333333333304', '22222222-2222-2222-2222-222222222202', 'K1', 'CCS2', 120, 'CHARGING', 22.00, now()),
    ('33333333-3333-3333-3333-333333333305', '22222222-2222-2222-2222-222222222202', 'K2', 'CCS2', 120, 'CHARGING', 22.00, now()),
    ('33333333-3333-3333-3333-333333333306', '22222222-2222-2222-2222-222222222202', 'K3', 'CHADEMO', 50, 'SUSPECTED_FAULT', 19.00, now()),
    ('33333333-3333-3333-3333-333333333307', '22222222-2222-2222-2222-222222222203', 'M1', 'CCS2', 50, 'FAULTY', 18.00, now() - interval '25 minutes'),
    ('33333333-3333-3333-3333-333333333308', '22222222-2222-2222-2222-222222222203', 'M2', 'TYPE2', 11, 'AVAILABLE', 11.50, now()),
    ('33333333-3333-3333-3333-333333333309', '22222222-2222-2222-2222-222222222204', 'W1', 'CCS2', 150, 'AVAILABLE', 24.00, now()),
    ('33333333-3333-3333-3333-333333333310', '22222222-2222-2222-2222-222222222204', 'W2', 'CCS2', 150, 'CHARGING', 24.00, now())
ON CONFLICT (id) DO NOTHING;

INSERT INTO charging_sessions (charger_id, user_id, started_at, estimated_end_at, start_soc, current_soc, target_soc, energy_kwh) VALUES
    ('33333333-3333-3333-3333-333333333302', '11111111-1111-1111-1111-111111111102', now() - interval '18 minutes', now() + interval '14 minutes', 25, 58, 80, 19.2),
    ('33333333-3333-3333-3333-333333333304', '11111111-1111-1111-1111-111111111101', now() - interval '10 minutes', now() + interval '16 minutes', 18, 46, 80, 21.8),
    ('33333333-3333-3333-3333-333333333305', '11111111-1111-1111-1111-111111111102', now() - interval '22 minutes', now() + interval '6 minutes', 30, 71, 80, 28.4),
    ('33333333-3333-3333-3333-333333333310', '11111111-1111-1111-1111-111111111101', now() - interval '8 minutes', now() + interval '20 minutes', 20, 40, 85, 16.5);

INSERT INTO fault_reports (charger_id, user_id, category, description, is_verified, status, confirm_votes) VALUES
    ('33333333-3333-3333-3333-333333333306', '11111111-1111-1111-1111-111111111102', 'WONT_START', 'Payment succeeded but handshake failed twice.', FALSE, 'OPEN', 1),
    ('33333333-3333-3333-3333-333333333307', '11111111-1111-1111-1111-111111111101', 'BROKEN_CABLE', 'Latch clip cracked, connector will not lock.', TRUE, 'CONFIRMED', 3);
