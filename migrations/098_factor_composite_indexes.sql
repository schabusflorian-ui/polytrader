-- Migration 098: Add composite indexes for factor calculation queries
--
-- These indexes support the batch-first factor calculation model.
-- NOTE: Not using CONCURRENTLY — incompatible with transaction-wrapped migration runner.
-- These indexes already exist in production (created manually 2026-03-12).
-- IF NOT EXISTS makes this a safe no-op on production.
--
-- Context: Factor queries join trader_market_activity on (market_id, trader_id),
-- query market_flow_metrics on (market_id, outcome_id, timestamp), and
-- query whale_position_snapshots on (whale_address, market_id, snapshot_timestamp).
-- Without composite indexes, these JOINs cause sequential scans or inefficient
-- bitmap index unions.

-- trader_market_activity: factor JOINs filter on both market_id and trader_id
-- Existing separate single-column indexes can't satisfy both predicates efficiently
CREATE INDEX IF NOT EXISTS idx_tma_market_trader_composite
ON trader_market_activity(market_id, trader_id);

-- market_flow_metrics: flow_tracker queries filter by market_id + outcome_id + timestamp
-- Existing idx_flow_market_time(market_id, timestamp DESC) doesn't cover outcome_id
CREATE INDEX IF NOT EXISTS idx_flow_market_outcome_time
ON market_flow_metrics(market_id, outcome_id, timestamp DESC);

-- whale_position_snapshots: batch query A joins on (whale_address, market_id, snapshot_timestamp)
-- Existing indexes are (whale_address, snapshot_timestamp) and (market_id, snapshot_timestamp)
-- but not the three-column composite needed for the self-join in batch query A
CREATE INDEX IF NOT EXISTS idx_whale_snapshots_whale_market_ts
ON whale_position_snapshots(whale_address, market_id, snapshot_timestamp DESC);
