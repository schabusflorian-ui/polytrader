-- Migration 088: Add market_age_factor column to market_factor_scores
--
-- Market age factor: log(hours_since_creation + 1)
-- New markets (< 48h) have systematically wider spreads and more mispricing.
-- Lower values = newer = more opportunity for alpha capture.

ALTER TABLE market_factor_scores
    ADD COLUMN IF NOT EXISTS market_age_factor FLOAT;

COMMENT ON COLUMN market_factor_scores.market_age_factor
    IS 'log(hours_since_creation + 1). Lower = newer market = more mispricing opportunity.';
