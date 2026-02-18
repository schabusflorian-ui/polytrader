-- Migration: Add retention policies for TimescaleDB
-- Description: Enables automatic data retention for time-series tables
-- Date: 2026-01-17
-- Priority: HIGH - Storage management and performance
--
-- Prerequisites: TimescaleDB extension must be installed and tables converted to hypertables
-- Run after: 004_timescaledb_hypertables.sql
--
-- NOTE: This migration is idempotent and safe to run on systems without TimescaleDB.
-- On non-TimescaleDB systems (like Railway), it will skip gracefully.

-- ============================================================================
-- RETENTION POLICIES (only if TimescaleDB is available)
-- ============================================================================
-- Automatically drop data older than specified intervals
-- Frees up storage and improves query performance

DO $$
BEGIN
    -- Check if TimescaleDB is available
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'timescaledb') THEN
        RAISE NOTICE 'TimescaleDB extension not found - skipping retention policies.';
        RAISE NOTICE 'This is expected on Railway PostgreSQL without TimescaleDB.';
        RAISE NOTICE 'To enable retention policies, install TimescaleDB and run migration 004.';
        RETURN;
    END IF;

    RAISE NOTICE 'TimescaleDB detected. Enabling retention policies...';

    -- Orderbook snapshots - Keep 1 year
    -- Rationale: High-frequency data, older snapshots rarely used
    BEGIN
        PERFORM add_retention_policy(
            'orderbook_snapshots',
            INTERVAL '1 year',
            if_not_exists => TRUE
        );
        RAISE NOTICE 'Added retention policy for orderbook_snapshots (1 year)';
    EXCEPTION WHEN OTHERS THEN
        RAISE NOTICE 'Could not add retention policy for orderbook_snapshots: %', SQLERRM;
    END;

    -- OHLCV bars - Keep 2 years
    -- Rationale: Historical price data valuable for backtesting
    BEGIN
        PERFORM add_retention_policy(
            'ohlcv_bars',
            INTERVAL '2 years',
            if_not_exists => TRUE
        );
        RAISE NOTICE 'Added retention policy for ohlcv_bars (2 years)';
    EXCEPTION WHEN OTHERS THEN
        RAISE NOTICE 'Could not add retention policy for ohlcv_bars: %', SQLERRM;
    END;

    -- Trades - Keep 2 years
    -- Rationale: Trade history important for auditing and analysis
    BEGIN
        PERFORM add_retention_policy(
            'trades',
            INTERVAL '2 years',
            if_not_exists => TRUE
        );
        RAISE NOTICE 'Added retention policy for trades (2 years)';
    EXCEPTION WHEN OTHERS THEN
        RAISE NOTICE 'Could not add retention policy for trades: %', SQLERRM;
    END;

    RAISE NOTICE 'Retention policy setup completed';
END $$;

-- ============================================================================
-- VERIFY RETENTION POLICIES (only if TimescaleDB is available)
-- ============================================================================

DO $$
DECLARE
    policy_count INTEGER;
BEGIN
    -- Skip verification if TimescaleDB not available
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'timescaledb') THEN
        RETURN;
    END IF;

    SELECT COUNT(*) INTO policy_count
    FROM timescaledb_information.jobs
    WHERE proc_name = 'policy_retention';

    IF policy_count >= 3 THEN
        RAISE NOTICE 'SUCCESS: % retention policies active', policy_count;
    ELSIF policy_count > 0 THEN
        RAISE NOTICE 'Partial: % retention policies active (expected 3)', policy_count;
    ELSE
        RAISE NOTICE 'No retention policies found - tables may not be hypertables yet';
    END IF;
END $$;

-- ============================================================================
-- VIEW RETENTION POLICY STATUS
-- ============================================================================
-- Query to view all retention policies (requires TimescaleDB):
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

DO $$
BEGIN
    RAISE NOTICE 'Migration 014 completed successfully';
END $$;
