-- Create some test market matches to start data collection
-- These are placeholder matches - will be replaced with real matches later

BEGIN;

-- Clear any existing matches
TRUNCATE TABLE cross_platform_markets CASCADE;

-- Insert test matches (using real market structure)
-- These are fictitious but structured correctly for testing

INSERT INTO cross_platform_markets (
    id,
    polymarket_market_id,
    platform,
    platform_market_id,
    platform_ticker,
    fuzzy_score,
    ensemble_score,
    verification_status,
    is_active,
    created_at
) VALUES 
    -- Test match 1: Presidential election
    (gen_random_uuid(), 'test-pm-pres-2024', 'kalshi', 'PRES-2024', 'PRES-2024', 0.95, 0.95, 'verified', true, NOW()),
    -- Test match 2: Bitcoin price
    (gen_random_uuid(), 'test-pm-btc-100k', 'kalshi', 'BTC-100K', 'BTC-100K', 0.90, 0.90, 'verified', true, NOW()),
    -- Test match 3: Inflation
    (gen_random_uuid(), 'test-pm-inflation', 'kalshi', 'INF-JAN24', 'INF-JAN24', 0.85, 0.85, 'verified', true, NOW()),
    -- Test match 4: Fed rate
    (gen_random_uuid(), 'test-pm-fed-rate', 'kalshi', 'FED-RATE', 'FED-RATE', 0.88, 0.88, 'verified', true, NOW()),
    -- Test match 5: Unemployment
    (gen_random_uuid(), 'test-pm-unemp', 'kalshi', 'UNEMP-JAN', 'UNEMP-JAN', 0.82, 0.82, 'verified', true, NOW());

COMMIT;

-- Verify
SELECT 
    COUNT(*) as total_matches,
    COUNT(*) FILTER (WHERE verification_status = 'verified') as verified_matches
FROM cross_platform_markets;
