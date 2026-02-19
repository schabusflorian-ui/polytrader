-- Migration 016: Add market_metrics table for calculated metrics
-- This table stores real-time calculated metrics for prediction markets
-- Similar to fundamental ratios (P/E, ROI) in stock trading

-- Create market_metrics table (without inline foreign keys for idempotency)
CREATE TABLE IF NOT EXISTS market_metrics (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255),  -- Nullable for market-level metrics
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    timeframe VARCHAR(50) NOT NULL,

    -- Liquidity Metrics
    spread_bps NUMERIC(10, 4),  -- Bid-ask spread in basis points
    liquidity_score NUMERIC(5, 2),  -- 0-100 score
    market_depth NUMERIC(20, 8),  -- Total size within 5% of mid
    market_impact_1k NUMERIC(10, 6),  -- Price impact for $1000 trade

    -- Volatility Metrics
    atr_14 NUMERIC(20, 8),  -- 14-period Average True Range
    volatility_30d NUMERIC(10, 6),  -- 30-day historical volatility
    price_velocity NUMERIC(10, 6),  -- Rate of price change
    momentum_score NUMERIC(6, 2),  -- -100 to +100

    -- Value Metrics (like P/E, ROI for prediction markets)
    implied_probability NUMERIC(5, 4),  -- Market-implied probability (price)
    true_probability_estimate NUMERIC(5, 4),  -- Model-estimated true probability
    edge NUMERIC(5, 4),  -- true_prob - implied_prob
    mispricing_score NUMERIC(5, 2),  -- Confidence in mispricing (0-100)
    value_ratio NUMERIC(10, 4),  -- true_prob / implied_prob (like P/E)

    -- Efficiency Metrics
    information_ratio NUMERIC(10, 4),  -- Signal to noise ratio
    price_discovery_speed NUMERIC(10, 6),  -- How fast price reflects info
    arbitrage_opportunity NUMERIC(10, 6),  -- Cross-market arbitrage potential

    -- Risk Metrics
    var_95 NUMERIC(20, 8),  -- Value at Risk (95th percentile)
    cvar_95 NUMERIC(20, 8),  -- Conditional VaR
    sharpe_ratio NUMERIC(10, 4),  -- Risk-adjusted return
    sortino_ratio NUMERIC(10, 4),  -- Downside risk-adjusted return
    max_drawdown NUMERIC(10, 6),  -- Maximum observed drawdown
    kelly_fraction NUMERIC(5, 4),  -- Optimal bet size per Kelly criterion

    -- Resolution Metrics
    calibration_accuracy NUMERIC(5, 4),  -- How accurate past predictions were
    category_win_rate NUMERIC(5, 4),  -- Historical win rate for this category
    resolution_confidence NUMERIC(5, 4),  -- Confidence in predicted outcome
    days_to_resolution INTEGER,  -- Days until market resolves

    -- Metadata
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- Check constraints (inline, these are idempotent with IF NOT EXISTS table)
    CONSTRAINT check_liquidity_score CHECK (liquidity_score IS NULL OR (liquidity_score >= 0 AND liquidity_score <= 100)),
    CONSTRAINT check_momentum_score CHECK (momentum_score IS NULL OR (momentum_score >= -100 AND momentum_score <= 100)),
    CONSTRAINT check_mispricing_score CHECK (mispricing_score IS NULL OR (mispricing_score >= 0 AND mispricing_score <= 100)),
    CONSTRAINT check_probabilities CHECK (
        (implied_probability IS NULL OR (implied_probability >= 0 AND implied_probability <= 1)) AND
        (true_probability_estimate IS NULL OR (true_probability_estimate >= 0 AND true_probability_estimate <= 1)) AND
        (calibration_accuracy IS NULL OR (calibration_accuracy >= 0 AND calibration_accuracy <= 1)) AND
        (category_win_rate IS NULL OR (category_win_rate >= 0 AND category_win_rate <= 1)) AND
        (resolution_confidence IS NULL OR (resolution_confidence >= 0 AND resolution_confidence <= 1)) AND
        (kelly_fraction IS NULL OR (kelly_fraction >= 0 AND kelly_fraction <= 1))
    )
);

-- Add foreign key constraints separately (idempotent - will fail gracefully if exists or if parent table missing)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE constraint_name = 'fk_market_metrics_market' AND table_name = 'market_metrics'
    ) THEN
        BEGIN
            ALTER TABLE market_metrics ADD CONSTRAINT fk_market_metrics_market
                FOREIGN KEY (market_id) REFERENCES markets(id) ON DELETE CASCADE;
        EXCEPTION WHEN OTHERS THEN
            RAISE NOTICE 'Could not add fk_market_metrics_market: %', SQLERRM;
        END;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE constraint_name = 'fk_market_metrics_outcome' AND table_name = 'market_metrics'
    ) THEN
        BEGIN
            ALTER TABLE market_metrics ADD CONSTRAINT fk_market_metrics_outcome
                FOREIGN KEY (outcome_id) REFERENCES outcomes(id) ON DELETE CASCADE;
        EXCEPTION WHEN OTHERS THEN
            RAISE NOTICE 'Could not add fk_market_metrics_outcome: %', SQLERRM;
        END;
    END IF;
END $$;

-- Create indexes for fast queries (all idempotent with IF NOT EXISTS)

-- Primary index for historical lookups per market
CREATE INDEX IF NOT EXISTS idx_market_metrics_market_timestamp
    ON market_metrics(market_id, timestamp DESC);

-- Index for outcome-specific queries with timeframe
CREATE INDEX IF NOT EXISTS idx_market_metrics_outcome_timeframe_timestamp
    ON market_metrics(outcome_id, timeframe, timestamp DESC);

-- Index for recent metrics across all markets
CREATE INDEX IF NOT EXISTS idx_market_metrics_timestamp
    ON market_metrics(timestamp DESC);

-- Partial index for finding undervalued markets (value_ratio > 1.1 means undervalued)
CREATE INDEX IF NOT EXISTS idx_market_metrics_undervalued
    ON market_metrics(value_ratio DESC, liquidity_score DESC)
    WHERE value_ratio > 1.1 AND liquidity_score > 50;

-- Index for finding best opportunities by mispricing score
CREATE INDEX IF NOT EXISTS idx_market_metrics_mispricing
    ON market_metrics(mispricing_score DESC, timestamp DESC)
    WHERE mispricing_score > 60;

-- Index for Kelly criterion recommendations
CREATE INDEX IF NOT EXISTS idx_market_metrics_kelly
    ON market_metrics(kelly_fraction DESC, edge DESC)
    WHERE kelly_fraction > 0 AND edge > 0;

-- Index for high momentum markets
CREATE INDEX IF NOT EXISTS idx_market_metrics_momentum
    ON market_metrics(momentum_score DESC, timestamp DESC)
    WHERE momentum_score > 50;

-- Composite index for market screener queries
CREATE INDEX IF NOT EXISTS idx_market_metrics_screener
    ON market_metrics(value_ratio, edge, liquidity_score, timestamp DESC);

-- Foreign key indexes for joins
CREATE INDEX IF NOT EXISTS idx_market_metrics_market_id ON market_metrics(market_id);
CREATE INDEX IF NOT EXISTS idx_market_metrics_outcome_id ON market_metrics(outcome_id);

-- Comment on table
COMMENT ON TABLE market_metrics IS 'Real-time calculated metrics for prediction markets, analogous to P/E ratios and other fundamentals in stock trading';

-- Comments on key columns
COMMENT ON COLUMN market_metrics.value_ratio IS 'Like P/E ratio: true_probability / implied_probability. > 1.1 = undervalued, < 0.9 = overvalued';
COMMENT ON COLUMN market_metrics.edge IS 'Expected edge: true_probability - implied_probability - transaction_costs. Positive = profitable opportunity';
COMMENT ON COLUMN market_metrics.kelly_fraction IS 'Optimal bet size using Kelly criterion for maximizing long-term growth';
COMMENT ON COLUMN market_metrics.liquidity_score IS '0-100 score combining spread, depth, and volume';
COMMENT ON COLUMN market_metrics.mispricing_score IS 'Confidence that market is mispriced (0-100)';
