-- Migration 086: Convert time-series timestamp columns from TIMESTAMP to TIMESTAMPTZ
--
-- Root cause: Original migrations (001, 002) created these columns as TIMESTAMP
-- (without time zone), but the Python application uses timezone-aware datetimes
-- (datetime.now(timezone.utc)). asyncpg rejects the mismatch, causing hourly
-- retention_stats_task_failed errors.
--
-- PostgreSQL implicitly casts existing values assuming server timezone (UTC on Railway).
-- This is a metadata-only change for most rows — safe and fast.

-- ============================================================================
-- Forward Migration
-- ============================================================================

-- orderbook_snapshots: timestamp and created_at
ALTER TABLE orderbook_snapshots
    ALTER COLUMN timestamp TYPE TIMESTAMPTZ USING timestamp AT TIME ZONE 'UTC';

ALTER TABLE orderbook_snapshots
    ALTER COLUMN created_at TYPE TIMESTAMPTZ USING created_at AT TIME ZONE 'UTC';

-- ohlcv_bars: timestamp and created_at
ALTER TABLE ohlcv_bars
    ALTER COLUMN timestamp TYPE TIMESTAMPTZ USING timestamp AT TIME ZONE 'UTC';

ALTER TABLE ohlcv_bars
    ALTER COLUMN created_at TYPE TIMESTAMPTZ USING created_at AT TIME ZONE 'UTC';

-- trades: timestamp (no separate created_at in trades table)
ALTER TABLE trades
    ALTER COLUMN timestamp TYPE TIMESTAMPTZ USING timestamp AT TIME ZONE 'UTC';

-- market_resolutions: resolution_timestamp and created_at
ALTER TABLE market_resolutions
    ALTER COLUMN resolution_timestamp TYPE TIMESTAMPTZ USING resolution_timestamp AT TIME ZONE 'UTC';

ALTER TABLE market_resolutions
    ALTER COLUMN created_at TYPE TIMESTAMPTZ USING created_at AT TIME ZONE 'UTC';

-- ============================================================================
-- Rollback (if needed)
-- ============================================================================
-- ALTER TABLE orderbook_snapshots ALTER COLUMN timestamp TYPE TIMESTAMP;
-- ALTER TABLE orderbook_snapshots ALTER COLUMN created_at TYPE TIMESTAMP;
-- ALTER TABLE ohlcv_bars ALTER COLUMN timestamp TYPE TIMESTAMP;
-- ALTER TABLE ohlcv_bars ALTER COLUMN created_at TYPE TIMESTAMP;
-- ALTER TABLE trades ALTER COLUMN timestamp TYPE TIMESTAMP;
-- ALTER TABLE market_resolutions ALTER COLUMN resolution_timestamp TYPE TIMESTAMP;
-- ALTER TABLE market_resolutions ALTER COLUMN created_at TYPE TIMESTAMP;
