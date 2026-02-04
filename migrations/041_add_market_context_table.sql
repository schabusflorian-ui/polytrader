-- Migration 041: Add Unified Market Context Table
-- Description: Creates a unified table for all market context data including factors,
--              calculated metrics, and exploitability scores. Designed for:
--              - High-performance strategy context lookups
--              - Historical backtesting support
--              - Scheduled batch calculations
-- Date: 2026-02-03
-- Feature: Unified Market Context Service

-- =====================================================
-- Market Context Table (Unified)
-- =====================================================
-- Stores all market context in a single denormalized table for fast access
-- Combines: factors, calculated metrics, exploitability metrics

CREATE TABLE IF NOT EXISTS market_context (
    id BIGSERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255),  -- NULL for market-level context
    calculated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- =========================================
    -- FACTOR SCORES (from MarketFactors)
    -- =========================================
    -- Core factors
    liquidity_factor FLOAT,           -- log(liquidity + 1)
    volume_factor FLOAT,              -- log(volume_24h + 1)
    time_to_close_factor FLOAT,       -- log(days_until_close)
    momentum_factor FLOAT,            -- 7-day price change
    volatility_factor FLOAT,          -- 7-day volatility (annualized)
    
    -- Category factors (0 or 1)
    category_politics FLOAT DEFAULT 0,
    category_crypto FLOAT DEFAULT 0,
    category_sports FLOAT DEFAULT 0,
    
    -- Trading behavior factors
    smart_money_factor FLOAT,         -- 0-1, whale/smart money presence
    whale_activity_factor FLOAT,      -- 0-1, large trader interest
    market_profitability_factor FLOAT,-- Historical edge
    
    -- Quality factors
    quality_factor FLOAT,             -- 0-1, resolution quality
    manipulation_risk_factor FLOAT,   -- 0-1, manipulation risk
    
    -- Flow factors
    flow_imbalance_factor FLOAT,      -- -1 to 1, buy/sell pressure
    orderbook_pressure_factor FLOAT,  -- -1 to 1, bid/ask imbalance
    
    -- Sharp money factors (from Cluster 1)
    steam_move_factor FLOAT,          -- 0-1, rapid price movement
    reverse_line_factor FLOAT,        -- 0-1, sharp money divergence
    
    -- Professional whale factors
    sentiment_divergence_factor FLOAT,-- -1 to 1, whale vs retail
    crowding_risk_factor FLOAT,       -- 0-1, position crowding
    smart_money_momentum_factor FLOAT,-- -1 to 1, recent whale activity
    tier_performance_factor FLOAT,    -- 0-1, whale win rate
    
    -- Microstructure factors
    price_impact_asymmetry FLOAT,     -- Buy vs sell impact ratio
    effective_spread FLOAT,           -- Transaction costs (%)
    toxicity_score FLOAT,             -- Adverse selection (0-1)
    
    -- Factor percentiles (0-100)
    liquidity_percentile FLOAT,
    volume_percentile FLOAT,
    momentum_percentile FLOAT,
    composite_factor_score FLOAT,     -- Weighted average of factors
    
    -- =========================================
    -- CALCULATED METRICS (from market_metrics)
    -- =========================================
    -- Value metrics
    implied_probability FLOAT,        -- Market price
    true_probability_estimate FLOAT,  -- Model estimate
    edge FLOAT,                       -- true_prob - implied_prob
    value_ratio FLOAT,                -- true_prob / implied_prob (like P/E)
    mispricing_score FLOAT,           -- 0-100, confidence in mispricing
    
    -- Risk metrics
    kelly_fraction FLOAT,             -- Optimal bet size (0-1)
    sharpe_ratio FLOAT,               -- Risk-adjusted return
    sortino_ratio FLOAT,              -- Downside risk-adjusted
    var_95 FLOAT,                     -- Value at Risk
    max_drawdown FLOAT,               -- Maximum drawdown
    
    -- Efficiency metrics
    information_ratio FLOAT,          -- Signal to noise
    price_discovery_speed FLOAT,      -- How fast price reflects info
    
    -- Resolution metrics
    calibration_accuracy FLOAT,       -- Historical calibration
    days_to_resolution INTEGER,       -- Days until close
    resolution_confidence FLOAT,      -- Confidence in outcome
    
    -- =========================================
    -- EXPLOITABILITY METRICS (from Cluster 4)
    -- =========================================
    exploitability_score FLOAT,       -- 0-100, overall exploitability
    bias_score FLOAT,                 -- 0-1, combined bias magnitude
    dominant_bias VARCHAR(50),        -- flb, recency, herding, anchoring
    
    -- Cascade detection
    cascade_active BOOLEAN DEFAULT FALSE,
    cascade_direction VARCHAR(10),    -- BUY or SELL
    cascade_stage VARCHAR(20),        -- EARLY, MIDDLE, LATE, EXHAUSTED
    cascade_confidence FLOAT,         -- 0-1
    cascade_reversal_prob FLOAT,      -- Probability of reversal
    
    -- Individual bias scores
    flb_score FLOAT,                  -- Favorite-longshot bias
    recency_bias_score FLOAT,         -- Recency/overreaction
    herding_intensity FLOAT,          -- Herding behavior (0-1)
    anchoring_score FLOAT,            -- Anchoring to round numbers
    
    -- Risk metrics
    squeeze_risk FLOAT,               -- 0-1, squeeze probability
    crowding_risk FLOAT,              -- 0-1, crowded trade risk
    
    -- Participant quality
    smart_money_pct FLOAT,            -- % of volume from smart money
    retail_pct FLOAT,                 -- % retail participation
    
    -- =========================================
    -- COMPOSITE SCORES
    -- =========================================
    trade_quality_score FLOAT,        -- Overall trade attractiveness (0-100)
    risk_adjusted_opportunity FLOAT,  -- Edge / risk
    
    -- =========================================
    -- METADATA
    -- =========================================
    calculation_version VARCHAR(20) DEFAULT '1.0.0',
    calculation_tier INTEGER DEFAULT 2, -- 1=high-freq, 2=standard, 3=low-freq
    data_quality_flags JSONB,         -- Any data quality issues
    component_sources JSONB,          -- Which components contributed
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Constraints
    CONSTRAINT market_context_unique UNIQUE(market_id, outcome_id, calculated_at),
    CONSTRAINT check_exploitability_score CHECK (
        exploitability_score IS NULL OR (exploitability_score >= 0 AND exploitability_score <= 100)
    ),
    CONSTRAINT check_bias_score CHECK (
        bias_score IS NULL OR (bias_score >= 0 AND bias_score <= 1)
    ),
    CONSTRAINT check_probabilities CHECK (
        (implied_probability IS NULL OR (implied_probability >= 0 AND implied_probability <= 1)) AND
        (true_probability_estimate IS NULL OR (true_probability_estimate >= 0 AND true_probability_estimate <= 1)) AND
        (kelly_fraction IS NULL OR (kelly_fraction >= 0 AND kelly_fraction <= 1))
    )
);

-- =====================================================
-- Indexes for Performance
-- =====================================================

-- Primary lookup: market + time (most common query pattern)
CREATE INDEX idx_market_context_market_time 
    ON market_context(market_id, calculated_at DESC);

-- Outcome-specific lookups
CREATE INDEX idx_market_context_outcome_time 
    ON market_context(market_id, outcome_id, calculated_at DESC)
    WHERE outcome_id IS NOT NULL;

-- Recent context across all markets
CREATE INDEX idx_market_context_calculated_at 
    ON market_context(calculated_at DESC);

-- High exploitability opportunities
CREATE INDEX idx_market_context_exploitability 
    ON market_context(exploitability_score DESC, calculated_at DESC)
    WHERE exploitability_score > 50;

-- Active cascades
CREATE INDEX idx_market_context_cascades 
    ON market_context(cascade_stage, calculated_at DESC)
    WHERE cascade_active = TRUE;

-- Trade quality screening
CREATE INDEX idx_market_context_trade_quality 
    ON market_context(trade_quality_score DESC, liquidity_percentile DESC)
    WHERE trade_quality_score > 60;

-- Edge-based opportunities
CREATE INDEX idx_market_context_edge 
    ON market_context(edge DESC, kelly_fraction DESC)
    WHERE edge > 0.02;

-- Composite for strategy selection
CREATE INDEX idx_market_context_strategy_select 
    ON market_context(
        composite_factor_score DESC,
        exploitability_score DESC,
        calculated_at DESC
    );

-- Calculation tier for scheduled jobs
CREATE INDEX idx_market_context_tier 
    ON market_context(calculation_tier, market_id);

-- =====================================================
-- TimescaleDB Hypertable (if available)
-- =====================================================
-- Uncomment if using TimescaleDB for time-series optimization
-- SELECT create_hypertable('market_context', 'calculated_at', 
--     chunk_time_interval => INTERVAL '1 day',
--     if_not_exists => TRUE
-- );

-- =====================================================
-- Retention Policy
-- =====================================================
-- Keep detailed context for 90 days, then aggregate
-- (Implement via scheduled job or TimescaleDB policy)

-- =====================================================
-- Comments
-- =====================================================
COMMENT ON TABLE market_context IS 'Unified market context combining factors, metrics, and exploitability for strategy decisions and backtesting';

COMMENT ON COLUMN market_context.composite_factor_score IS 'Weighted average of all factor scores (0-100)';
COMMENT ON COLUMN market_context.trade_quality_score IS 'Overall trade attractiveness combining edge, liquidity, and quality (0-100)';
COMMENT ON COLUMN market_context.exploitability_score IS 'Combined score of behavioral biases that can be exploited (0-100)';
COMMENT ON COLUMN market_context.cascade_stage IS 'Information cascade stage: EARLY (follow), MIDDLE (caution), LATE (caution), EXHAUSTED (fade)';
COMMENT ON COLUMN market_context.calculation_tier IS '1=Top 100 markets (15min), 2=Active markets (60min), 3=All markets (daily)';

-- =====================================================
-- View for Latest Context per Market
-- =====================================================
CREATE OR REPLACE VIEW market_context_latest AS
SELECT DISTINCT ON (market_id, outcome_id)
    *
FROM market_context
ORDER BY market_id, outcome_id, calculated_at DESC;

COMMENT ON VIEW market_context_latest IS 'Latest market context for each market/outcome combination';

-- =====================================================
-- Function for Point-in-Time Lookups (Backtesting)
-- =====================================================
CREATE OR REPLACE FUNCTION get_market_context_as_of(
    p_market_id VARCHAR(255),
    p_outcome_id VARCHAR(255),
    p_as_of TIMESTAMPTZ
) RETURNS market_context AS $$
    SELECT *
    FROM market_context
    WHERE market_id = p_market_id
      AND (outcome_id = p_outcome_id OR (outcome_id IS NULL AND p_outcome_id IS NULL))
      AND calculated_at <= p_as_of
    ORDER BY calculated_at DESC
    LIMIT 1;
$$ LANGUAGE SQL STABLE;

COMMENT ON FUNCTION get_market_context_as_of IS 'Get market context as it was at a specific point in time (for backtesting)';
