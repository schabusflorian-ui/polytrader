-- Migration: Add retention policies for TimescaleDB
-- Description: Enables automatic data retention for time-series tables
-- Date: 2026-01-17
-- Priority: HIGH - Storage management and performance
-- 
-- Prerequisites: TimescaleDB extension must be installed and tables converted to hypertables
-- Run after: 004_timescaledb_hypertables.sql

-- Check if TimescaleDB is available
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'timescaledb') THEN
        RAISE NOTICE 'TimescaleDB extension not found.';
        RAISE NOTICE 'To enable retention policies, first install TimescaleDB:';
        RAISE NOTICE '  CREATE EXTENSION timescaledb;';
        RAISE NOTICE 'Then run migration 004_timescaledb_hypertables.sql';
        RAISE NOTICE 'Skipping retention policy creation.';
        RETURN;
    END IF;
    
    RAISE NOTICE 'TimescaleDB detected. Enabling retention policies...';
END $$;

-- ============================================================================
-- RETENTION POLICIES
-- ============================================================================
-- Automatically drop data older than specified intervals
-- Frees up storage and improves query performance

-- Orderbook snapshots - Keep 1 year
-- Rationale: High-frequency data, older snapshots rarely used
SELECT add_retention_policy(
    'orderbook_snapshots',
    INTERVAL '1 year',
    if_not_exists => TRUE
);

COMMENT ON POLICY orderbook_snapshots_retention_policy ON orderbook_snapshots IS
    'Automatically drops orderbook snapshots older than 1 year';

-- OHLCV bars - Keep 2 years
-- Rationale: Historical price data valuable for backtesting
-- Consider keeping longer based on business needs
SELECT add_retention_policy(
    'ohlcv_bars',
    INTERVAL '2 years',
    if_not_exists => TRUE
);

COMMENT ON POLICY ohlcv_bars_retention_policy ON ohlcv_bars IS
    'Automatically drops OHLCV bars older than 2 years';

-- Trades - Keep 2 years
-- Rationale: Trade history important for auditing and analysis
-- May need to keep longer for regulatory compliance
SELECT add_retention_policy(
    'trades',
    INTERVAL '2 years',
    if_not_exists => TRUE
);

COMMENT ON POLICY trades_retention_policy ON trades IS
    'Automatically drops trades older than 2 years';

-- ============================================================================
-- VERIFY RETENTION POLICIES
-- ============================================================================
-- Check that policies were created successfully

DO $$
DECLARE
    policy_count INTEGER;
BEGIN
    SELECT COUNT(*) INTO policy_count
    FROM timescaledb_information.jobs
    WHERE proc_name = 'policy_retention';
    
    IF policy_count >= 3 THEN
        RAISE NOTICE 'SUCCESS: % retention policies created', policy_count;
    ELSE
        RAISE WARNING 'Expected 3 retention policies, found %', policy_count;
    END IF;
END $$;

-- ============================================================================
-- VIEW RETENTION POLICY STATUS
-- ============================================================================
-- Query to view all retention policies:
-- 
-- SELECT 
--     hypertable_name,
--     drop_after,
--     schedule_interval
-- FROM timescaledb_information.jobs j
-- JOIN timescaledb_information.job_stats js ON j.job_id = js.job_id
-- WHERE j.proc_name = 'policy_retention';

-- ============================================================================
-- MODIFY RETENTION POLICIES (if needed)
-- ============================================================================
-- To change retention period:
-- 
-- SELECT remove_retention_policy('orderbook_snapshots');
-- SELECT add_retention_policy('orderbook_snapshots', INTERVAL '6 months');
--
-- To disable retention temporarily:
-- 
-- SELECT alter_job(job_id, scheduled => FALSE)
-- FROM timescaledb_information.jobs
-- WHERE proc_name = 'policy_retention'
--   AND config->>'hypertable_name' = 'orderbook_snapshots';

-- ============================================================================
-- ARCHIVING STRATEGY (FUTURE)
-- ============================================================================
-- Before data is dropped by retention policy, consider archiving to cold storage:
-- 1. Export to S3/Cloud Storage
-- 2. Export to data warehouse (Snowflake, BigQuery, etc.)
-- 3. Export to compressed CSV/Parquet files
--
-- Example archiving job (pseudocode):
-- 
-- CREATE OR REPLACE FUNCTION archive_old_data()
-- RETURNS void AS $$
-- BEGIN
--     -- Export data older than 11 months (before 1-year retention kicks in)
--     COPY (
--         SELECT * FROM orderbook_snapshots 
--         WHERE timestamp < NOW() - INTERVAL '11 months'
--           AND timestamp >= NOW() - INTERVAL '12 months'
--     ) TO '/archive/orderbook_snapshots_2024.csv' WITH CSV HEADER;
-- END;
-- $$ LANGUAGE plpgsql;

DO $$
BEGIN
    RAISE NOTICE 'Migration 014 completed successfully';
    RAISE NOTICE 'Retention policies enabled:';
    RAISE NOTICE '  - orderbook_snapshots: 1 year';
    RAISE NOTICE '  - ohlcv_bars: 2 years';
    RAISE NOTICE '  - trades: 2 years';
    RAISE NOTICE '';
    RAISE NOTICE 'To view policy status, run:';
    RAISE NOTICE '  SELECT * FROM timescaledb_information.jobs WHERE proc_name = ''policy_retention'';';
END $$;
