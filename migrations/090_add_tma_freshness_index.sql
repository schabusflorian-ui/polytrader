-- Migration 090: Add index for TMA freshness queries in factor recalculation
--
-- The factor_calculation_service._needs_recalculation() method now checks
-- trader_market_activity freshness in addition to OHLCV freshness. This index
-- supports the batch query: GROUP BY market_id, MAX(updated_at) for ~94k markets.
--
-- Uses CONCURRENTLY to avoid locking the table during index creation.

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_tma_market_updated
ON trader_market_activity(market_id, updated_at DESC);
