-- Migration 090: Add index for TMA freshness queries in factor recalculation
--
-- The factor_calculation_service._needs_recalculation() method now checks
-- trader_market_activity freshness in addition to OHLCV freshness. This index
-- supports the batch query: GROUP BY market_id, MAX(updated_at) for ~94k markets.
--
-- Note: Cannot use CONCURRENTLY because the migration runner executes
-- within a transaction block. Brief table lock during creation is acceptable.

CREATE INDEX IF NOT EXISTS idx_tma_market_updated
ON trader_market_activity(market_id, updated_at DESC);
