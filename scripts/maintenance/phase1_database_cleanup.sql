-- Phase 1: Database Cleanup and Optimization
-- Safe operations that improve performance without touching data
--
-- Run this via Railway: railway run bash -c 'psql "$DATABASE_URL" < scripts/maintenance/phase1_database_cleanup.sql'
-- Or manually: psql $DATABASE_URL -f scripts/maintenance/phase1_database_cleanup.sql

-- ===========================================================================
-- STEP 1: Identify and report idle-in-transaction connections
-- ===========================================================================

\echo '==== Checking for idle-in-transaction connections ===='

SELECT
    pid,
    usename,
    application_name,
    state,
    NOW() - state_change AS duration,
    query_start,
    LEFT(query, 100) AS query
FROM pg_stat_activity
WHERE state = 'idle in transaction'
ORDER BY state_change ASC;

\echo ''
\echo '==== Killing idle-in-transaction connections older than 5 minutes ===='

SELECT
    pg_terminate_backend(pid) AS killed,
    pid,
    usename,
    NOW() - state_change AS duration
FROM pg_stat_activity
WHERE state = 'idle in transaction'
AND NOW() - state_change > INTERVAL '5 minutes';

-- ===========================================================================
-- STEP 2: Run VACUUM ANALYZE on key tables
-- ===========================================================================

\echo ''
\echo '==== Running VACUUM ANALYZE on orderbook_snapshots ===='
VACUUM ANALYZE orderbook_snapshots;

\echo ''
\echo '==== Running VACUUM ANALYZE on ohlcv_bars ===='
VACUUM ANALYZE ohlcv_bars;

\echo ''
\echo '==== Running VACUUM ANALYZE on strategy_results ===='
VACUUM ANALYZE strategy_results;

\echo ''
\echo '==== Running VACUUM ANALYZE on flow_metrics ===='
VACUUM ANALYZE flow_metrics;

-- ===========================================================================
-- STEP 3: Report dead rows before and after
-- ===========================================================================

\echo ''
\echo '==== Dead rows after VACUUM ===='

SELECT
    schemaname,
    relname,
    n_live_tup AS live_rows,
    n_dead_tup AS dead_rows,
    ROUND(100.0 * n_dead_tup / NULLIF(n_live_tup + n_dead_tup, 0), 2) AS dead_pct,
    last_vacuum,
    last_autovacuum
FROM pg_stat_user_tables
WHERE n_dead_tup > 1000
ORDER BY n_dead_tup DESC
LIMIT 10;

-- ===========================================================================
-- STEP 4: Report cache hit rate
-- ===========================================================================

\echo ''
\echo '==== Cache hit rate ===='

SELECT
    ROUND(100.0 * sum(heap_blks_hit) / NULLIF(sum(heap_blks_hit) + sum(heap_blks_read), 0), 2) AS cache_hit_rate_pct
FROM pg_statio_user_tables;

-- ===========================================================================
-- STEP 5: Report connection pool status
-- ===========================================================================

\echo ''
\echo '==== Connection pool status ===='

SELECT
    state,
    COUNT(*) AS connections
FROM pg_stat_activity
GROUP BY state
ORDER BY COUNT(*) DESC;

\echo ''
\echo '==== Phase 1 cleanup complete ===='
