-- Check for foreign key errors and outcome update health
-- Run this against production database

-- 1. Check recent outcome updates (should be happening frequently)
SELECT
    COUNT(*) as total_outcomes,
    COUNT(CASE WHEN updated_at > NOW() - INTERVAL '5 minutes' THEN 1 END) as updated_last_5min,
    COUNT(CASE WHEN updated_at > NOW() - INTERVAL '1 hour' THEN 1 END) as updated_last_hour,
    MAX(updated_at) as most_recent_update
FROM outcomes;

-- 2. Check for outcomes with orderbook snapshots (these were failing before)
SELECT
    COUNT(DISTINCT o.id) as outcomes_with_snapshots,
    COUNT(DISTINCT obs.id) as total_snapshots,
    MAX(o.updated_at) as most_recent_outcome_update
FROM outcomes o
INNER JOIN orderbook_snapshots obs ON obs.outcome_id = o.id;

-- 3. Find outcomes that should have updated but might not have (stale prices)
SELECT
    market_id,
    name,
    price,
    updated_at,
    NOW() - updated_at as staleness
FROM outcomes
WHERE updated_at < NOW() - INTERVAL '1 hour'
ORDER BY updated_at ASC
LIMIT 10;

-- 4. Check if there are any orphaned orderbook snapshots (shouldn't exist)
SELECT COUNT(*) as orphaned_snapshots
FROM orderbook_snapshots obs
LEFT JOIN outcomes o ON o.id = obs.outcome_id
WHERE o.id IS NULL;
