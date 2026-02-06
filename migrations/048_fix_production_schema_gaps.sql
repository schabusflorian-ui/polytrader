-- Migration 048: Fix production schema gaps causing runtime errors
--
-- Addresses three issues visible in Railway production logs:
-- 1. ohlcv_bars.symbol column missing (ORM model references it, DB doesn't have it)
-- 2. trader_profiles.api_last_updated column missing (used in ~15 files for freshness filtering)
-- 3. orderbook_snapshots columns may be missing if bootstrap ran before migration 045
--
-- All statements are idempotent (safe to re-run).
-- Date: 2026-02-06

-- ============================================================================
-- 1. ohlcv_bars: Add symbol column that ORM expects
--    The OHLCVBarModel has `symbol = Column(String(255), nullable=True)` but
--    tables created before migration 044 don't have it. ORM SELECT/INSERT
--    references ohlcv_bars.symbol and fails with "column does not exist".
-- ============================================================================

ALTER TABLE ohlcv_bars ADD COLUMN IF NOT EXISTS symbol VARCHAR(255) NULL;

-- ============================================================================
-- 2. trader_profiles: Add api_last_updated column
--    Used in whale_discovery, copytrading_signals, crowding_detector,
--    factor_calculator, tier_performance, new_trader_detector, health checks.
--    Without it, all intelligence service queries fail and cascade into
--    "current transaction is aborted" errors.
-- ============================================================================

ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS api_last_updated TIMESTAMPTZ DEFAULT NOW();
CREATE INDEX IF NOT EXISTS idx_trader_profiles_api_last_updated ON trader_profiles(api_last_updated);

-- Backfill existing rows: set api_last_updated = updated_at if available
UPDATE trader_profiles
SET api_last_updated = COALESCE(updated_at, created_at, NOW())
WHERE api_last_updated IS NULL;

-- ============================================================================
-- 3. orderbook_snapshots: Ensure all ORM-expected columns exist
--    Migration 045 adds these but may not have run on all environments.
-- ============================================================================

ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS best_bid_price NUMERIC(5,4);
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS best_bid_size NUMERIC(20,8);
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS best_ask_price NUMERIC(5,4);
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS best_ask_size NUMERIC(20,8);
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS midpoint NUMERIC(5,4);
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS spread NUMERIC(5,4);
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS bids JSONB;
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS asks JSONB;
