-- INDEX DROP SAFETY AUDIT

-- 1. Statistics age
SELECT
    'Statistics Age' as check_type,
    stats_reset,
    EXTRACT(DAY FROM NOW() - stats_reset) as age_days,
    CASE
        WHEN stats_reset IS NULL THEN 'NEVER RESET - SAFE'
        WHEN EXTRACT(DAY FROM NOW() - stats_reset) >= 30 THEN 'SAFE (30+ days)'
        WHEN EXTRACT(DAY FROM NOW() - stats_reset) >= 7 THEN 'CAUTION (<30 days)'
        ELSE 'UNSAFE (<7 days)'
    END as safety_status
FROM pg_stat_database
WHERE datname = current_database();

-- 2. Index counts by category
SELECT
    'Index Breakdown' as check_type,
    COUNT(*) FILTER (WHERE indexrelname LIKE '%_pkey') as primary_keys,
    COUNT(*) FILTER (WHERE indexrelname LIKE '%_key' OR indexrelname LIKE 'uq_%') as unique_constraints,
    COUNT(*) FILTER (WHERE indexrelname NOT LIKE '%_pkey' AND indexrelname NOT LIKE '%_key' AND indexrelname NOT LIKE 'uq_%') as regular_indexes,
    pg_size_pretty(SUM(pg_relation_size(indexrelid)) FILTER (WHERE indexrelname NOT LIKE '%_pkey' AND indexrelname NOT LIKE '%_key' AND indexrelname NOT LIKE 'uq_%')) as regular_size
FROM pg_stat_user_indexes
WHERE idx_scan = 0;

-- 3. Critical primary keys check
SELECT
    'Critical PKs' as check_type,
    tablename,
    indexname,
    CASE WHEN indexname IS NOT NULL THEN 'EXISTS' ELSE 'MISSING' END as status
FROM (VALUES
    ('markets', 'markets_pkey'),
    ('outcomes', 'outcomes_pkey'),
    ('orderbook_snapshots', 'orderbook_snapshots_pkey'),
    ('signals', 'signals_pkey')
) AS expected(tablename, indexname)
LEFT JOIN pg_indexes USING (tablename, indexname);

-- 4. Top 10 largest unused regular indexes (safe to consider dropping)
SELECT
    'Top 10 Unused' as check_type,
    relname as table_name,
    indexrelname as index_name,
    pg_size_pretty(pg_relation_size(indexrelid)) as size,
    idx_scan as scans
FROM pg_stat_user_indexes
WHERE idx_scan = 0
AND indexrelname NOT LIKE '%_pkey'
AND indexrelname NOT LIKE '%_key'
AND indexrelname NOT LIKE 'uq_%'
ORDER BY pg_relation_size(indexrelid) DESC
LIMIT 10;
