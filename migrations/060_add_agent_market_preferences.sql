-- Migration 053: Add agent market preferences table for dynamic learning
-- Phase 2: Agent Market Selector with Dynamic Learning

-- Table to store learned market selection criteria per agent
CREATE TABLE IF NOT EXISTS agent_market_preferences (
    agent_name TEXT PRIMARY KEY REFERENCES agent_deployment_state(agent_name) ON DELETE CASCADE,
    criteria JSONB NOT NULL,
    sample_size INTEGER NOT NULL DEFAULT 0,
    last_updated TIMESTAMP NOT NULL DEFAULT NOW(),
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

-- Index for querying by agent
CREATE INDEX IF NOT EXISTS idx_agent_market_prefs_agent
    ON agent_market_preferences(agent_name);

-- Index for querying by last_updated
CREATE INDEX IF NOT EXISTS idx_agent_market_prefs_updated
    ON agent_market_preferences(last_updated DESC);

-- Example criteria JSON structure:
-- {
--   "min_liquidity": "100000",
--   "max_liquidity": null,
--   "max_spread_bps": 50.0,
--   "min_spread_bps": null,
--   "min_volume_24h": "10000",
--   "min_mispricing_score": 0.15,
--   "min_orderbook_depth": 5,
--   "categories": ["politics", "crypto"],
--   "min_time_to_resolution_hours": 24.0,
--   "max_time_to_resolution_hours": null,
--   "confidence": 0.75
-- }

COMMENT ON TABLE agent_market_preferences IS 'Learned market selection criteria per agent (dynamic learning)';
COMMENT ON COLUMN agent_market_preferences.criteria IS 'JSONB with market filtering criteria (liquidity, spread, volume, etc.)';
COMMENT ON COLUMN agent_market_preferences.sample_size IS 'Number of trades used to learn these criteria';
COMMENT ON COLUMN agent_market_preferences.confidence IS 'Stored in criteria.confidence - confidence in learned criteria (0-1)';
