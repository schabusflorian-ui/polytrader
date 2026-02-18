-- Migration 067: Add Phase 2 factor columns to market_factor_scores
--
-- Purpose: Enable WhaleFollowingStrategy by storing Phase 2 factors (smart_money, whale_activity, etc.)
-- that are currently calculated but not persisted.
--
-- Background: The signal_engine reads pre-computed factors from market_factor_scores,
-- but Phase 2 factors were never added to this table. WhaleFollowingStrategy requires
-- smart_money_factor and whale_activity_factor to generate signals.

-- Add Phase 2 Trading Behavior Factors
ALTER TABLE market_factor_scores
ADD COLUMN IF NOT EXISTS smart_money_factor FLOAT;

ALTER TABLE market_factor_scores
ADD COLUMN IF NOT EXISTS whale_activity_factor FLOAT;

ALTER TABLE market_factor_scores
ADD COLUMN IF NOT EXISTS market_profitability_factor FLOAT;

-- Add Phase 2 Quality Factors
ALTER TABLE market_factor_scores
ADD COLUMN IF NOT EXISTS quality_factor FLOAT;

ALTER TABLE market_factor_scores
ADD COLUMN IF NOT EXISTS manipulation_risk_factor FLOAT;

-- Add Phase 2 Flow Factors
ALTER TABLE market_factor_scores
ADD COLUMN IF NOT EXISTS flow_imbalance_factor FLOAT;

ALTER TABLE market_factor_scores
ADD COLUMN IF NOT EXISTS orderbook_pressure_factor FLOAT;

-- Add Phase 3 Professional Whale Factors
ALTER TABLE market_factor_scores
ADD COLUMN IF NOT EXISTS sentiment_divergence_factor FLOAT;

ALTER TABLE market_factor_scores
ADD COLUMN IF NOT EXISTS crowding_risk_factor FLOAT;

ALTER TABLE market_factor_scores
ADD COLUMN IF NOT EXISTS smart_money_momentum_factor FLOAT;

ALTER TABLE market_factor_scores
ADD COLUMN IF NOT EXISTS tier_performance_factor FLOAT;

-- Create partial index for whale strategy queries
-- Only index rows where whale-related factors are populated
CREATE INDEX IF NOT EXISTS idx_market_factor_scores_whale_factors
ON market_factor_scores(market_id, score_date, smart_money_factor, whale_activity_factor)
WHERE smart_money_factor IS NOT NULL AND whale_activity_factor IS NOT NULL;

-- Create index for quality-based filtering
CREATE INDEX IF NOT EXISTS idx_market_factor_scores_quality
ON market_factor_scores(quality_factor, manipulation_risk_factor)
WHERE quality_factor IS NOT NULL;

-- Create index for flow-based analysis
CREATE INDEX IF NOT EXISTS idx_market_factor_scores_flow
ON market_factor_scores(flow_imbalance_factor)
WHERE flow_imbalance_factor IS NOT NULL;

COMMENT ON COLUMN market_factor_scores.smart_money_factor IS 'Quality of whale traders (0-1), higher = more smart money present';
COMMENT ON COLUMN market_factor_scores.whale_activity_factor IS 'Whale activity level (0-1), higher = more whale interest';
COMMENT ON COLUMN market_factor_scores.market_profitability_factor IS 'Historical edge/Sharpe ratio normalized (0-1)';
COMMENT ON COLUMN market_factor_scores.quality_factor IS 'Market resolution quality (0-1), higher = cleaner history';
COMMENT ON COLUMN market_factor_scores.manipulation_risk_factor IS 'Manipulation risk (0-1), higher = more suspicious patterns';
COMMENT ON COLUMN market_factor_scores.flow_imbalance_factor IS 'Buy/sell pressure (-1 to 1), positive = buy pressure';
COMMENT ON COLUMN market_factor_scores.orderbook_pressure_factor IS 'Bid/ask depth imbalance (-1 to 1), positive = bid-heavy';
COMMENT ON COLUMN market_factor_scores.sentiment_divergence_factor IS 'Whale vs retail positioning (-1 to 1)';
COMMENT ON COLUMN market_factor_scores.crowding_risk_factor IS 'Position concentration risk (0-1), higher = more crowded';
COMMENT ON COLUMN market_factor_scores.smart_money_momentum_factor IS 'Recent whale activity trend (-1 to 1)';
COMMENT ON COLUMN market_factor_scores.tier_performance_factor IS 'Whale win rate in this market/category (0-1)';
