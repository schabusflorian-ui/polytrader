-- Migration 049: Add strategy_market_affinity table
-- Tracks strategy performance across market categories and regimes.
-- Used by the autonomous learning system to select markets and detect edge decay.

CREATE TABLE IF NOT EXISTS strategy_market_affinity (
    id SERIAL PRIMARY KEY,
    strategy_name VARCHAR(255) NOT NULL,
    category VARCHAR(255) NOT NULL,
    regime VARCHAR(100) NOT NULL,

    -- Performance metrics (EMA-smoothed across backtest windows)
    sharpe_ratio FLOAT DEFAULT 0.0,
    win_rate FLOAT DEFAULT 0.0,
    avg_pnl FLOAT DEFAULT 0.0,
    total_trades INTEGER DEFAULT 0,
    profit_factor FLOAT DEFAULT 0.0,
    max_drawdown_pct FLOAT DEFAULT 0.0,
    avg_edge FLOAT DEFAULT 0.0,

    -- Statistical confidence
    sample_size INTEGER DEFAULT 0,
    confidence_score FLOAT DEFAULT 0.0,

    -- Decay tracking
    recent_sharpe FLOAT DEFAULT 0.0,
    baseline_sharpe FLOAT DEFAULT 0.0,
    edge_decay_rate FLOAT DEFAULT 0.0,

    -- Timestamps
    last_updated TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- Unique constraint: one entry per (strategy, category, regime)
    CONSTRAINT uq_strategy_category_regime UNIQUE (strategy_name, category, regime)
);

-- Indexes for common query patterns
CREATE INDEX IF NOT EXISTS idx_affinity_strategy ON strategy_market_affinity (strategy_name);
CREATE INDEX IF NOT EXISTS idx_affinity_category ON strategy_market_affinity (category);
CREATE INDEX IF NOT EXISTS idx_affinity_sharpe ON strategy_market_affinity (sharpe_ratio);
CREATE INDEX IF NOT EXISTS idx_affinity_decay ON strategy_market_affinity (edge_decay_rate);

-- Composite index for the most common query: "best categories for strategy X"
CREATE INDEX IF NOT EXISTS idx_affinity_strategy_sharpe
    ON strategy_market_affinity (strategy_name, sharpe_ratio DESC);
