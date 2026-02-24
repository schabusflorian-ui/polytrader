-- Phase 2: Drop Unused Indexes
-- LOW RISK - These indexes have 0 scans and can be rebuilt in 5-10 minutes if needed
--
-- Run this via Railway: railway run bash -c 'psql "$DATABASE_URL" < scripts/maintenance/phase2_drop_unused_indexes.sql'
-- Or manually: psql $DATABASE_URL -f scripts/maintenance/phase2_drop_unused_indexes.sql

-- ===========================================================================
-- STEP 1: Verify indexes are unused before dropping
-- ===========================================================================

\echo '==== Verifying unused indexes before dropping ===='

SELECT
    schemaname,
    tablename,
    indexname,
    idx_scan AS scans,
    idx_tup_read AS tuples_read,
    idx_tup_fetch AS tuples_fetched,
    pg_size_pretty(pg_relation_size(indexrelid)) AS index_size
FROM pg_stat_user_indexes
WHERE indexrelname IN (
    'idx_strategy_results_confidence',
    'idx_strategy_results_conditions_gin',
    'idx_orderbook_snapshots_bids_gin',
    'idx_orderbook_snapshots_asks_gin'
)
ORDER BY pg_relation_size(indexrelid) DESC;

\echo ''
\echo '==== Total space to be reclaimed ===='

SELECT
    pg_size_pretty(
        SUM(pg_relation_size(indexrelid))
    ) AS total_size_to_reclaim
FROM pg_stat_user_indexes
WHERE indexrelname IN (
    'idx_strategy_results_confidence',
    'idx_strategy_results_conditions_gin',
    'idx_orderbook_snapshots_bids_gin',
    'idx_orderbook_snapshots_asks_gin'
);

-- ===========================================================================
-- STEP 2: Drop unused strategy_results indexes
-- ===========================================================================

\echo ''
\echo '==== Dropping idx_strategy_results_confidence (897.5 MB) ===='
DROP INDEX IF EXISTS idx_strategy_results_confidence;

\echo ''
\echo '==== Dropping idx_strategy_results_conditions_gin (161.5 MB) ===='
DROP INDEX IF EXISTS idx_strategy_results_conditions_gin;

-- ===========================================================================
-- STEP 3: Drop unused orderbook_snapshots JSONB indexes
-- ===========================================================================

\echo ''
\echo '==== Dropping idx_orderbook_snapshots_bids_gin (535.4 MB) ===='
DROP INDEX IF EXISTS idx_orderbook_snapshots_bids_gin;

\echo ''
\echo '==== Dropping idx_orderbook_snapshots_asks_gin (493.7 MB) ===='
DROP INDEX IF EXISTS idx_orderbook_snapshots_asks_gin;

-- ===========================================================================
-- STEP 4: Verify indexes were dropped
-- ===========================================================================

\echo ''
\echo '==== Verifying indexes were dropped ===='

SELECT
    schemaname,
    tablename,
    indexname,
    pg_size_pretty(pg_relation_size(indexrelid)) AS index_size
FROM pg_stat_user_indexes
WHERE indexrelname IN (
    'idx_strategy_results_confidence',
    'idx_strategy_results_conditions_gin',
    'idx_orderbook_snapshots_bids_gin',
    'idx_orderbook_snapshots_asks_gin'
);

-- Should return 0 rows

-- ===========================================================================
-- STEP 5: Report remaining indexes
-- ===========================================================================

\echo ''
\echo '==== Remaining indexes on strategy_results ===='

SELECT
    indexname,
    idx_scan AS scans,
    pg_size_pretty(pg_relation_size(indexrelid)) AS index_size
FROM pg_stat_user_indexes
WHERE tablename = 'strategy_results'
ORDER BY pg_relation_size(indexrelid) DESC;

\echo ''
\echo '==== Remaining indexes on orderbook_snapshots ===='

SELECT
    indexname,
    idx_scan AS scans,
    pg_size_pretty(pg_relation_size(indexrelid)) AS index_size
FROM pg_stat_user_indexes
WHERE tablename = 'orderbook_snapshots'
ORDER BY pg_relation_size(indexrelid) DESC;

\echo ''
\echo '==== Phase 2 index cleanup complete ===='
\echo 'Expected space reclaimed: ~2.1 GB'
\echo ''
\echo '==== To rebuild these indexes if needed: ===='
\echo 'CREATE INDEX CONCURRENTLY idx_strategy_results_confidence ON strategy_results (confidence DESC);'
\echo 'CREATE INDEX CONCURRENTLY idx_strategy_results_conditions_gin ON strategy_results USING GIN (market_conditions);'
\echo 'CREATE INDEX CONCURRENTLY idx_orderbook_snapshots_bids_gin ON orderbook_snapshots USING GIN (bids);'
\echo 'CREATE INDEX CONCURRENTLY idx_orderbook_snapshots_asks_gin ON orderbook_snapshots USING GIN (asks);'
