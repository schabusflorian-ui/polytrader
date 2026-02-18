-- Migration: Add monitoring views and statistics
-- Description: Creates views for database performance monitoring and health checks
-- Date: 2026-01-17
-- Priority: HIGH - Operations and monitoring

-- ============================================================================
-- DATABASE STATISTICS VIEW
-- ============================================================================
-- Overview of database size, connections, and activity

CREATE OR REPLACE VIEW db_stats AS
SELECT
    -- Database size
    pg_size_pretty(pg_database_size(current_database())) AS database_size,
    
    -- Connection stats
    (SELECT count(*) FROM pg_stat_activity) AS total_connections,
    (SELECT count(*) FROM pg_stat_activity WHERE state = 'active') AS active_connections,
    (SELECT count(*) FROM pg_stat_activity WHERE state = 'idle') AS idle_connections,
    
    -- Transaction stats
    (SELECT sum(xact_commit) FROM pg_stat_database WHERE datname = current_database()) AS total_commits,
    (SELECT sum(xact_rollback) FROM pg_stat_database WHERE datname = current_database()) AS total_rollbacks,
    
    -- Cache hit ratio (should be > 90%)
    (SELECT 
        CASE 
            WHEN (blks_hit + blks_read) = 0 THEN 0
            ELSE round(100.0 * blks_hit / (blks_hit + blks_read), 2)
        END
     FROM pg_stat_database 
     WHERE datname = current_database()
    ) AS cache_hit_ratio_percent;

COMMENT ON VIEW db_stats IS
    'High-level database statistics including size, connections, and cache hit ratio';

-- ============================================================================
-- TABLE SIZES VIEW
-- ============================================================================
-- Monitor table and index sizes for capacity planning

CREATE OR REPLACE VIEW table_sizes AS
SELECT
    schemaname,
    tablename,
    pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) AS total_size,
    pg_size_pretty(pg_relation_size(schemaname||'.'||tablename)) AS table_size,
    pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename) - pg_relation_size(schemaname||'.'||tablename)) AS index_size,
    pg_total_relation_size(schemaname||'.'||tablename) AS total_bytes
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY pg_total_relation_size(schemaname||'.'||tablename) DESC;

COMMENT ON VIEW table_sizes IS
    'Table and index sizes ordered by total size - useful for capacity planning';

-- ============================================================================
-- INDEX USAGE VIEW
-- ============================================================================
-- Identify unused or underutilized indexes

CREATE OR REPLACE VIEW index_usage AS
SELECT
    schemaname,
    relname AS tablename,
    indexrelname AS indexname,
    idx_scan AS index_scans,
    idx_tup_read AS tuples_read,
    idx_tup_fetch AS tuples_fetched,
    pg_size_pretty(pg_relation_size(indexrelid)) AS index_size,
    CASE
        WHEN idx_scan = 0 THEN 'UNUSED'
        WHEN idx_scan < 100 THEN 'LOW'
        WHEN idx_scan < 1000 THEN 'MODERATE'
        ELSE 'HIGH'
    END AS usage_level
FROM pg_stat_user_indexes
WHERE schemaname = 'public'
ORDER BY idx_scan ASC, pg_relation_size(indexrelid) DESC;

COMMENT ON VIEW index_usage IS
    'Index usage statistics - identifies unused indexes that can be dropped';

-- ============================================================================
-- TABLE BLOAT ESTIMATE
-- ============================================================================
-- Estimate table bloat to identify when VACUUM FULL is needed

CREATE OR REPLACE VIEW table_bloat_estimate AS
SELECT
    schemaname,
    relname AS tablename,
    n_live_tup AS live_tuples,
    n_dead_tup AS dead_tuples,
    CASE
        WHEN n_live_tup = 0 THEN 0
        ELSE round(100.0 * n_dead_tup / n_live_tup, 2)
    END AS bloat_ratio_percent,
    last_vacuum,
    last_autovacuum,
    CASE
        WHEN n_dead_tup > 10000 AND n_dead_tup > n_live_tup * 0.2 THEN 'VACUUM RECOMMENDED'
        WHEN n_dead_tup > 50000 AND n_dead_tup > n_live_tup * 0.5 THEN 'VACUUM URGENT'
        ELSE 'OK'
    END AS status
FROM pg_stat_user_tables
WHERE schemaname = 'public'
ORDER BY n_dead_tup DESC;

COMMENT ON VIEW table_bloat_estimate IS
    'Estimate table bloat based on dead tuples - indicates when VACUUM is needed';

-- ============================================================================
-- SLOW QUERIES VIEW (requires pg_stat_statements extension)
-- ============================================================================
-- Top slow queries for optimization

-- Enable pg_stat_statements if available
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_stat_statements') THEN
        RAISE NOTICE 'pg_stat_statements extension not found. Install with:';
        RAISE NOTICE '  CREATE EXTENSION pg_stat_statements;';
        RAISE NOTICE 'Skipping slow_queries view creation.';
        RETURN;
    END IF;
    
    CREATE OR REPLACE VIEW slow_queries AS
    SELECT
        substring(query, 1, 100) AS query_start,
        calls,
        round(total_exec_time::numeric, 2) AS total_time_ms,
        round(mean_exec_time::numeric, 2) AS mean_time_ms,
        round(max_exec_time::numeric, 2) AS max_time_ms,
        rows,
        100.0 * shared_blks_hit / nullif(shared_blks_hit + shared_blks_read, 0) AS cache_hit_ratio
    FROM pg_stat_statements
    WHERE query NOT LIKE '%pg_stat%'
      AND query NOT LIKE '%COMMENT ON%'
    ORDER BY total_exec_time DESC
    LIMIT 50;
    
    RAISE NOTICE 'slow_queries view created successfully';
EXCEPTION
    WHEN undefined_table THEN
        RAISE NOTICE 'pg_stat_statements not configured. Enable in postgresql.conf:';
        RAISE NOTICE '  shared_preload_libraries = ''pg_stat_statements''';
END $$;

-- ============================================================================
-- CONNECTION POOL STATUS VIEW
-- ============================================================================
-- Monitor connection pool health

CREATE OR REPLACE VIEW connection_pool_status AS
SELECT
    state,
    count(*) AS connection_count,
    max(state_change) AS last_state_change,
    count(*) FILTER (WHERE wait_event_type IS NOT NULL) AS waiting_connections
FROM pg_stat_activity
WHERE datname = current_database()
GROUP BY state
ORDER BY count(*) DESC;

COMMENT ON VIEW connection_pool_status IS
    'Connection pool status by state - helps identify connection pool issues';

-- ============================================================================
-- TIMESCALEDB SPECIFIC VIEWS (if available)
-- ============================================================================

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'timescaledb') THEN
        RAISE NOTICE 'TimescaleDB extension not found. Skipping TimescaleDB-specific views.';
        RETURN;
    END IF;
    
    -- Hypertable stats
    CREATE OR REPLACE VIEW hypertable_stats AS
    SELECT
        hypertable_name,
        num_chunks,
        pg_size_pretty(total_bytes) AS total_size,
        pg_size_pretty(compressed_total_bytes) AS compressed_size,
        CASE 
            WHEN total_bytes > 0 THEN
                round(100.0 * (1 - compressed_total_bytes::numeric / total_bytes), 2)
            ELSE 0
        END AS compression_ratio_percent
    FROM timescaledb_information.hypertables h
    LEFT JOIN timescaledb_information.compressed_hypertable_stats c
        ON h.hypertable_name = c.hypertable_name;
    
    COMMENT ON VIEW hypertable_stats IS
        'TimescaleDB hypertable statistics including compression ratios';
    
    -- Compression jobs status
    CREATE OR REPLACE VIEW compression_jobs_status AS
    SELECT
        config->>'hypertable_name' AS hypertable_name,
        scheduled,
        last_run_status,
        last_successful_finish,
        next_start,
        total_runs,
        total_successes,
        total_failures
    FROM timescaledb_information.jobs j
    LEFT JOIN timescaledb_information.job_stats js ON j.job_id = js.job_id
    WHERE proc_name = 'policy_compression';
    
    COMMENT ON VIEW compression_jobs_status IS
        'Status of TimescaleDB compression jobs';
    
    RAISE NOTICE 'TimescaleDB monitoring views created successfully';
EXCEPTION
    WHEN OTHERS THEN
        RAISE NOTICE 'Error creating TimescaleDB views: %', SQLERRM;
END $$;

-- ============================================================================
-- DATA FRESHNESS VIEW
-- ============================================================================
-- Monitor how recent data is in time-series tables

CREATE OR REPLACE VIEW data_freshness AS
SELECT
    'markets' AS table_name,
    count(*) AS row_count,
    max(updated_at) AS last_update,
    EXTRACT(EPOCH FROM (NOW() - max(updated_at)))/60 AS minutes_since_update
FROM markets
WHERE status = 'open'

UNION ALL

SELECT
    'ohlcv_bars',
    count(*),
    max(timestamp),
    EXTRACT(EPOCH FROM (NOW() - max(timestamp)))/60
FROM ohlcv_bars

UNION ALL

SELECT
    'orderbook_snapshots',
    count(*),
    max(timestamp),
    EXTRACT(EPOCH FROM (NOW() - max(timestamp)))/60
FROM orderbook_snapshots
WHERE timestamp > NOW() - INTERVAL '1 hour'

UNION ALL

SELECT
    'trades',
    count(*),
    max(timestamp),
    EXTRACT(EPOCH FROM (NOW() - max(timestamp)))/60
FROM trades
WHERE timestamp > NOW() - INTERVAL '1 hour'

ORDER BY minutes_since_update DESC;

COMMENT ON VIEW data_freshness IS
    'Monitor data freshness for time-series tables - alerts when data is stale';

-- ============================================================================
-- MARKET DATA QUALITY VIEW
-- ============================================================================
-- Monitor data quality metrics

CREATE OR REPLACE VIEW market_data_quality AS
SELECT
    m.category,
    count(DISTINCT m.id) AS total_markets,
    count(DISTINCT o.id) AS total_outcomes,
    count(DISTINCT CASE WHEN ob.timestamp > NOW() - INTERVAL '1 hour' THEN m.id END) AS markets_with_recent_data,
    round(avg(m.liquidity), 2) AS avg_liquidity,
    round(avg(m.volume_24h), 2) AS avg_volume_24h,
    count(DISTINCT ob.id) FILTER (WHERE ob.timestamp > NOW() - INTERVAL '1 hour') AS recent_orderbook_snapshots
FROM markets m
LEFT JOIN outcomes o ON o.market_id = m.id
LEFT JOIN orderbook_snapshots ob ON ob.market_id = m.id
WHERE m.status = 'open'
GROUP BY m.category
ORDER BY total_markets DESC;

COMMENT ON VIEW market_data_quality IS
    'Data quality metrics by market category';

-- ============================================================================
-- GRANT PERMISSIONS
-- ============================================================================
-- Grant SELECT on all monitoring views to read-only monitoring user

-- Uncomment and customize if you have a monitoring user:
-- GRANT SELECT ON db_stats TO monitoring_user;
-- GRANT SELECT ON table_sizes TO monitoring_user;
-- GRANT SELECT ON index_usage TO monitoring_user;
-- GRANT SELECT ON table_bloat_estimate TO monitoring_user;
-- GRANT SELECT ON connection_pool_status TO monitoring_user;
-- GRANT SELECT ON data_freshness TO monitoring_user;
-- GRANT SELECT ON market_data_quality TO monitoring_user;

-- ============================================================================
-- USAGE EXAMPLES
-- ============================================================================

DO $$
BEGIN
    RAISE NOTICE '';
    RAISE NOTICE 'Migration 015 completed successfully';
    RAISE NOTICE '';
    RAISE NOTICE 'Monitoring views created:';
    RAISE NOTICE '  - db_stats: Database size and connection statistics';
    RAISE NOTICE '  - table_sizes: Table and index sizes';
    RAISE NOTICE '  - index_usage: Index usage statistics';
    RAISE NOTICE '  - table_bloat_estimate: Table bloat monitoring';
    RAISE NOTICE '  - connection_pool_status: Connection pool health';
    RAISE NOTICE '  - data_freshness: Monitor data staleness';
    RAISE NOTICE '  - market_data_quality: Data quality metrics';
    RAISE NOTICE '';
    RAISE NOTICE 'Usage examples:';
    RAISE NOTICE '  SELECT * FROM db_stats;';
    RAISE NOTICE '  SELECT * FROM table_sizes LIMIT 10;';
    RAISE NOTICE '  SELECT * FROM index_usage WHERE usage_level = ''UNUSED'';';
    RAISE NOTICE '  SELECT * FROM table_bloat_estimate WHERE status != ''OK'';';
    RAISE NOTICE '  SELECT * FROM data_freshness;';
    RAISE NOTICE '';
END $$;
