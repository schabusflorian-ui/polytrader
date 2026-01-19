-- Quick Fix: Temporarily Set Non-Zero Volumes for Testing
-- This allows you to test Agent 13 HRP deployment immediately

-- Check current state
SELECT 
    COUNT(*) as total_markets,
    COUNT(*) FILTER (WHERE volume_24h > 0) as markets_with_volume,
    COUNT(*) FILTER (WHERE volume_24h > 1000) as markets_over_1000
FROM markets 
WHERE status = 'open';

-- Option 1: Set random test volumes for all open markets
-- (Use this if you just want to test HRP functionality)
UPDATE markets 
SET volume_24h = (random() * 10000)::numeric(20,8),  -- Random 0-10000
    liquidity = (random() * 5000)::numeric(20,8)     -- Random 0-5000
WHERE status = 'open';

-- Option 2: Set a fixed moderate volume for testing
-- (More predictable for testing)
-- UPDATE markets 
-- SET volume_24h = 2500.00,
--     liquidity = 1000.00
-- WHERE status = 'open';

-- Option 3: Set volumes based on category (more realistic)
-- UPDATE markets 
-- SET volume_24h = CASE 
--     WHEN category = 'crypto' THEN (2000 + random() * 5000)::numeric(20,8)
--     WHEN category = 'politics' THEN (1500 + random() * 3000)::numeric(20,8)
--     WHEN category = 'sports' THEN (1000 + random() * 2000)::numeric(20,8)
--     ELSE (500 + random() * 1000)::numeric(20,8)
-- END,
-- liquidity = volume_24h * 0.4  -- Liquidity is typically 40% of volume
-- WHERE status = 'open';

-- Verify the fix
SELECT 
    COUNT(*) as total_markets,
    MIN(volume_24h) as min_volume,
    AVG(volume_24h) as avg_volume,
    MAX(volume_24h) as max_volume,
    COUNT(*) FILTER (WHERE volume_24h > 1000) as markets_over_1000
FROM markets 
WHERE status = 'open';

-- Sample some markets to verify
SELECT id, question, volume_24h, liquidity, category
FROM markets 
WHERE status = 'open'
ORDER BY volume_24h DESC
LIMIT 10;
