-- Deduplicate market_flow_metrics in manageable batches
-- Keeps most recent row per 5-minute interval per (market_id, outcome_id)
-- Run multiple times until no more duplicates found

-- Step 1: Count duplicates before cleanup
SELECT
    COUNT(*) as total_duplicates,
    COUNT(*) / 50000.0 as estimated_batches_needed
FROM (
    WITH ranked AS (
        SELECT id,
               ROW_NUMBER() OVER (
                   PARTITION BY
                       market_id,
                       outcome_id,
                       DATE_TRUNC('hour', timestamp) +
                       INTERVAL '5 minutes' * FLOOR(EXTRACT(MINUTE FROM timestamp) / 5)
                   ORDER BY timestamp DESC, id DESC
               ) as rn
        FROM market_flow_metrics
        LIMIT 1000000  -- Sample first 1M rows for estimate
    )
    SELECT id FROM ranked WHERE rn > 1
) duplicates;

-- Step 2: Delete one batch of duplicates (50,000 rows)
-- This query is designed to be run multiple times
WITH ranked AS (
    SELECT id,
           ROW_NUMBER() OVER (
               PARTITION BY
                   market_id,
                   outcome_id,
                   DATE_TRUNC('hour', timestamp) +
                   INTERVAL '5 minutes' * FLOOR(EXTRACT(MINUTE FROM timestamp) / 5)
               ORDER BY timestamp DESC, id DESC
           ) as rn
    FROM market_flow_metrics
),
to_delete AS (
    SELECT id FROM ranked WHERE rn > 1 LIMIT 50000
)
DELETE FROM market_flow_metrics
WHERE id IN (SELECT id FROM to_delete);

-- Step 3: Check remaining duplicates
SELECT
    COUNT(*) as remaining_duplicates
FROM (
    WITH ranked AS (
        SELECT id,
               ROW_NUMBER() OVER (
                   PARTITION BY
                       market_id,
                       outcome_id,
                       DATE_TRUNC('hour', timestamp) +
                       INTERVAL '5 minutes' * FLOOR(EXTRACT(MINUTE FROM timestamp) / 5)
                   ORDER BY timestamp DESC, id DESC
               ) as rn
        FROM market_flow_metrics
        LIMIT 100000  -- Sample
    )
    SELECT id FROM ranked WHERE rn > 1
) duplicates;
