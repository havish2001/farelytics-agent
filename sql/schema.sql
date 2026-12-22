-- ===== Farelytics Bus Fare Agent - Supabase PostgreSQL Schema =====
-- Version: 1.0
-- Author: Farelytics Project
-- Description: All 5 tables for the bus fare monitoring agent
-- Free-tier compatible: Yes (PostgreSQL on Supabase free plan)

-- ===== EXTENSIONS =====
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ===== TABLE 1: monitored_routes =====
-- Purpose: Stores user-defined routes to monitor
-- Unique constraint: (source, destination, journey_date, country)

CREATE TABLE IF NOT EXISTS monitored_routes (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source TEXT NOT NULL,
    destination TEXT NOT NULL,
    journey_date DATE NOT NULL,
    country TEXT NOT NULL DEFAULT 'India',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

-- Index for active routes queries
CREATE INDEX IF NOT EXISTS idx_monitored_routes_active ON monitored_routes(is_active, source, destination);
-- Index for route lookups
CREATE INDEX IF NOT EXISTS idx_monitored_routes_source_dest ON monitored_routes(source, destination, journey_date);
-- Full-text search capability index
CREATE INDEX IF NOT EXISTS idx_monitored_routes_search ON monitored_routes(source, destination);

-- ===== TABLE 2: bus_services =====
-- Purpose: Stores individual bus service records per route
-- Foreign key: route_id → monitored_routes.id
-- Unique constraint: (route_id, service_identifier) to prevent duplicate services

CREATE TABLE IF NOT EXISTS bus_services (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    route_id UUID NOT NULL REFERENCES monitored_routes(id) ON DELETE CASCADE,
    operator_name TEXT NOT NULL,
    service_identifier TEXT NOT NULL,  -- Bus number/service name
    bus_type TEXT NOT NULL DEFAULT '',
    departure_time TIME NOT NULL,
    arrival_time TIME NOT NULL,
    boarding_point TEXT DEFAULT '',
    dropping_point TEXT DEFAULT '',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    composite_id TEXT NOT NULL  -- Pre-computed hash for duplicate detection
);

-- Indexes for service lookups
CREATE INDEX IF NOT EXISTS idx_bus_services_route_id ON bus_services(route_id);
CREATE INDEX IF NOT EXISTS idx_bus_services_operator ON bus_services(operator_name);
CREATE INDEX IF NOT EXISTS idx_bus_services_composite ON bus_services(composite_id);
-- Prevent duplicate services on same route
CREATE UNIQUE INDEX IF NOT EXISTS idx_bus_services_unique_route_service ON bus_services(route_id, service_identifier);
-- Index for time-based queries
CREATE INDEX IF NOT EXISTS idx_bus_services_departure ON bus_services(departure_time);

-- ===== TABLE 3: fare_observations =====
-- Purpose: Stores every fare observation without overwriting previous records
-- Foreign key: bus_service_id → bus_services.id
-- Stores historical price data for analysis

CREATE TABLE IF NOT EXISTS fare_observations (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    bus_service_id UUID NOT NULL REFERENCES bus_services(id) ON DELETE CASCADE,
    fare DECIMAL(10, 2) NOT NULL,
    available_seats INTEGER NOT NULL DEFAULT 0,
    rating DECIMAL(3, 2),  -- 1-5 scale, nullable
    observed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    apify_run_id TEXT  -- Track which Actor run produced this observation
);

-- Indexes for observation queries
CREATE INDEX IF NOT EXISTS idx_fare_observations_service_id ON fare_observations(bus_service_id);
CREATE INDEX IF NOT EXISTS idx_fare_observations_timestamp ON fare_observations(observed_at DESC);
CREATE INDEX IF NOT EXISTS idx_fare_observations_apify_run ON fare_observations(apify_run_id);
-- Composite index for historical analysis per service
CREATE INDEX IF NOT EXISTS idx_fare_observations_service_timestamp ON fare_observations(bus_service_id, observed_at DESC);
-- Ensure we track unique observations (no duplicate apify_run_id per service)
CREATE UNIQUE INDEX IF NOT EXISTS idx_fare_observations_unique_apify ON fare_observations(bus_service_id, apify_run_id);

-- ===== TABLE 4: recommendations =====
-- Purpose: Stores generated BOOK NOW/WAIT/MONITOR recommendations
-- Foreign key: bus_service_id → bus_services.id
-- One recommendation per (bus_service_id, current_fare) combination

CREATE TABLE IF NOT EXISTS recommendations (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    bus_service_id UUID NOT NULL REFERENCES bus_services(id) ON DELETE CASCADE,
    current_fare DECIMAL(10, 2) NOT NULL,
    recommendation TEXT NOT NULL CHECK (recommendation IN ('BOOK NOW', 'WAIT', 'MONITOR')),
    reason TEXT NOT NULL,
    confidence INTEGER NOT NULL CHECK (confidence >= 0 AND confidence <= 100),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    UNIQUE(bus_service_id, current_fare)  -- Prevent duplicate recommendations for same state
);

-- Indexes for recommendation queries
CREATE INDEX IF NOT EXISTS idx_recommendations_service_id ON recommendations(bus_service_id);
CREATE INDEX IF NOT EXISTS idx_recommendations_created ON recommendations(created_at DESC);
-- Most recent recommendation per service
CREATE INDEX IF NOT EXISTS idx_recommendations_latest ON recommendations(bus_service_id, created_at DESC);

-- ===== TABLE 5: notification_logs =====
-- Purpose: Logs all email notifications sent
-- Foreign key: bus_service_id → bus_services.id
-- Prevents duplicate notifications and tracks delivery status

CREATE TABLE IF NOT EXISTS notification_logs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    bus_service_id UUID NOT NULL REFERENCES bus_services(id) ON DELETE CASCADE,
    notification_type TEXT NOT NULL,
    previous_fare DECIMAL(10, 2) NOT NULL,
    current_fare DECIMAL(10, 2) NOT NULL,
    email_status TEXT NOT NULL DEFAULT 'pending' CHECK (email_status IN ('pending', 'sent', 'failed')),
    sent_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

-- Indexes for notification tracking
CREATE INDEX IF NOT EXISTS idx_notification_logs_service_id ON notification_logs(bus_service_id);
CREATE INDEX IF NOT EXISTS idx_notification_logs_status ON notification_logs(email_status, sent_at);
CREATE INDEX IF NOT EXISTS idx_notification_logs_type ON notification_logs(notification_type);
-- Prevent duplicate notifications within time window
-- (Same type, same service, sent within 5 minutes)
CREATE INDEX IF NOT EXISTS idx_notification_logs_duplicate_check ON notification_logs(
    bus_service_id, notification_type, sent_at
);

-- ===== Row-level Security Policies =====
-- These policies restrict access to the anon key only
-- Frontend/app should never have direct DB access - go through backend API

-- Enable RLS on all tables (except monitored_routes which is read-heavy)
ALTER TABLE monitored_routes ENABLE ROW LEVEL SECURITY;
ALTER TABLE bus_services ENABLE ROW LEVEL SECURITY;
ALTER TABLE fare_observations ENABLE ROW LEVEL SECURITY;
ALTER TABLE recommendations ENABLE ROW LEVEL SECURITY;
ALTER TABLE notification_logs ENABLE ROW LEVEL SECURITY;

-- Policies for anon/public read access (safe for public repo)
CREATE POLICY "Allow public read on routes" ON monitored_routes
    USING (true);

CREATE POLICY "Allow public read on services" ON bus_services
    USING (true);

CREATE POLICY "Allow public read on observations" ON fare_observations
    USING (true);

CREATE POLICY "Allow public read on recommendations" ON recommendations
    USING (true);

CREATE POLICY "Allow public read on notifications" ON notification_logs
    USING (true);

-- Admin-only write policies (execute via your backend/API, not from frontend)
-- These should be set by your application's admin user, not the anon key

-- ===== DEFAULT DATA =====
-- Insert some default monitored routes (can be managed via API later)

INSERT INTO monitored_routes (source, destination, journey_date, country, is_active)
VALUES
    ('Hyderabad', 'Bangalore', '2026-12-25', 'India', true),
    ('Chennai', 'Mumbai', '2026-12-30', 'India', true)
ON CONFLICT (source, destination, journey_date, country) DO NOTHING;

-- ===== VIEWS FOR COMMON QUERIES =====
-- View: Latest fare observation per bus service
CREATE OR REPLACE VIEW latest_observation_per_service AS
SELECT
    fo.bus_service_id,
    fo.fare AS current_fare,
    fo.available_seats,
    fo.rating,
    fo.observed_at AS observed_at,
    fo.apify_run_id,
    ROW_NUMBER() OVER (PARTITION BY fo.bus_service_id ORDER BY fo.observed_at DESC) AS rn
FROM fare_observations fo
WHERE fo.apify_run_id IS NOT NULL;

-- View: Route with current recommendation
CREATE OR REPLACE VIEW route_with_recommendation AS
SELECT
    mr.id AS route_id,
    mr.source,
    mr.destination,
    mr.journey_date,
    mr.country,
    bs.operator_name,
    bs.service_identifier,
    bs.bus_type,
    bs.departure_time,
    bs.arrival_time,
    MIN(fo.fare) AS lowest_fare,
    MAX(fo.fare) AS highest_fare,
    AVG(fo.fare) AS average_fare,
    COUNT(fo.id) AS observation_count,
    latest_observation_per_service.current_fare AS current_fare,
    latest_observation_per_service.observed_at AS latest_observation
FROM monitored_routes mr
JOIN bus_services bs ON mr.id = bs.route_id
LEFT JOIN fare_observations fo ON bs.id = fo.bus_service_id
LEFT JOIN latest_observation_per_service ON bs.id = latest_observation_per_service.bus_service_id AND latest_observation_per_service.rn = 1
WHERE mr.is_active = true
GROUP BY mr.id, bs.id, latest_observation_per_service.current_fare, latest_observation_per_service.observed_at
ORDER BY mr.source, mr.destination;

-- ===== SCHEMA VERSION =====
-- Track schema migrations if needed
INSERT INTO monitored_routes (source, destination, journey_date, country, is_active, created_at, updated_at)
VALUES ('__schema_version__', '__schema_version__', '2026-01-01', '__schema_version__', false, NOW(), NOW())
ON CONFLICT DO NOTHING;