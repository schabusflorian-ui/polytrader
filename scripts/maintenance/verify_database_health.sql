-- Database Health Verification Script
-- Run this to check database health after optimizations
--
-- Run this via Railway: railway run bash -c 'psql "$DATABASE_URL" < scripts/maintenance/verify_database_health.sql'

-- ===========================================================================
-- Cache Hit Rate (Target: >90%)
-- ===========================================================================

\echo '==== Cache Hit Rate ===='

WITH cache_stats AS (
    SELECT
        SUM(heap_blks_hit) AS hit,
        SUM(heap_blks_read) AS read
    FROM pg_statio_user_tables
)
SELECT
    ROUND(100.0 * hit / NULLIF(hit + read, 0), 2) AS cache_hit_rate_pct,
    CASE
        WHEN ROUND(100.0 * hit / NULLIF(hit + read, 0), 2) >= 90 THEN '✅ GOOD'
        WHEN ROUND(100.0 * hit / NULLIF(hit + read, 0), 2) >= 80 THEN '⚠️  FAIR'
        ELSE '❌ POOR'
    END AS status,
    pg_size_pretty(hit * 8192) AS data_served_from_cache,
    pg_size_pretty(read * 8192) AS data_read_from_disk
FROM cache_stats;

-- ===========================================================================
-- Dead Rows (Target: <10% dead row ratio)
-- ===========================================================================

\echo ''
\echo '==== Dead Rows by Table ===='

SELECT
    schemaname,
    relname AS table_name,
    n_live_tup AS live_rows,
    n_dead_tup AS dead_rows,
    ROUND(100.0 * n_dead_tup / NULLIF(n_live_tup + n_dead_tup, 0), 2) AS dead_pct,
    CASE
        WHEN ROUND(100.0 * n_dead_tup / NULLIF(n_live_tup + n_dead_tup, 0), 2) < 5 THEN '✅ GOOD'
        WHEN ROUND(100.0 * n_dead_tup / NULLIF(n_live_tup + n_dead_tup, 0), 2) < 10 THEN '⚠️  FAIR'
        ELSE '❌ NEEDS VACUUM'
    END AS status,
    last_vacuum,
    last_autovacuum
FROM pg_stat_user_tables
WHERE n_live_tup > 0
ORDER BY n_dead_tup DESC
LIMIT 10;

-- ===========================================================================
-- Connection Pool Status (Target: <70% utilized)
-- ===========================================================================

\echo ''
\echo '==== Connection Pool Status ===='

WITH connection_stats AS (
    SELECT
        COUNT(*) AS total_connections,
        COUNT(*) FILTER (WHERE state = 'active') AS active,
        COUNT(*) FILTER (WHERE state = 'idle') AS idle,
        COUNT(*) FILTER (WHERE state = 'idle in transaction') AS idle_in_transaction,
        (SELECT setting::int FROM pg_settings WHERE name = 'max_connections') AS max_connections
    FROM pg_stat_activity
)
SELECT
    total_connections,
    active,
    idle,
    idle_in_transaction,
    max_connections,
    ROUND(100.0 * total_connections / max_connections, 2) AS utilization_pct,
    CASE
        WHEN ROUND(100.0 * total_connections / max_connections, 2) < 70 THEN '✅ GOOD'
        WHEN ROUND(100.0 * total_connections / max_connections, 2) < 85 THEN '⚠️  FAIR'
        ELSE '❌ CONGESTION'
    END AS status
FROM connection_stats;

-- ===========================================================================
-- Idle-in-Transaction Connections (Target: 0)
-- ===========================================================================

\echo ''
\echo '==== Idle-in-Transaction Connections ===='

SELECT
    COUNT(*) AS idle_in_transaction_count,
    CASE
        WHEN COUNT(*) = 0 THEN '✅ GOOD'
        WHEN COUNT(*) < 5 THEN '⚠️  FAIR'
        ELSE '❌ BLOCKING VACUUM'
    END AS status
FROM pg_stat_activity
WHERE state = 'idle in transaction';

SELECT
    pid,
    usename,
    application_name,
    state,
    NOW() - state_change AS duration,
    query_start,
    LEFT(query, 80) AS query
FROM pg_stat_activity
WHERE state = 'idle in transaction'
ORDER BY state_change ASC;

-- ===========================================================================
-- Index Usage Statistics
-- ===========================================================================

\echo ''
\echo '==== Unused Indexes (Size > 100 MB) ===='

SELECT
    schemaname,
    tablename,
    indexname,
    idx_scan AS scans,
    pg_size_pretty(pg_relation_size(indexrelid)) AS index_size,
    CASE
        WHEN idx_scan = 0 THEN '❌ NEVER USED'
        WHEN idx_scan < 100 THEN '⚠️  RARELY USED'
        ELSE '✅ ACTIVELY USED'
    END AS status
FROM pg_stat_user_indexes
WHERE pg_relation_size(indexrelid) > 100 * 1024 * 1024  -- > 100 MB
ORDER BY idx_scan ASC, pg_relation_size(indexrelid) DESC
LIMIT 10;

-- ===========================================================================
-- Table Size and Bloat
-- ===========================================================================

\echo ''
\echo '==== Largest Tables ===='

SELECT
    schemaname,
    tablename,
    pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) AS total_size,
    pg_size_pretty(pg_relation_size(schemaname||'.'||tablename)) AS table_size,
    pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename) - pg_relation_size(schemaname||'.'||tablename)) AS index_size,
    n_live_tup AS live_rows,
    n_dead_tup AS dead_rows
FROM pg_stat_user_tables
ORDER BY pg_total_relation_size(schemaname||'.'||tablename) DESC
LIMIT 10;

-- ===========================================================================
-- Query Performance
-- ===========================================================================

\echo ''
\echo '==== Long-Running Queries (>5 seconds) ===='

SELECT
    pid,
    usename,
    application_name,
    state,
    NOW() - query_start AS duration,
    wait_event_type,
    wait_event,
    LEFT(query, 100) AS query
FROM pg_stat_activity
WHERE state != 'idle'
AND NOW() - query_start > INTERVAL '5 seconds'
ORDER BY query_start ASC;

\echo ''
\echo '==== Database Health Check Complete ===='
