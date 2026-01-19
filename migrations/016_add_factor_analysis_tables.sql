-- Migration 016: Add Factor Analysis Tables
-- Description: Add tables for market factor analysis, daily factor returns, and portfolio factor exposures
-- Date: 2026-01-17
-- Agent: 14 - Factor Analysis Framework

-- =====================================================
-- Market Factor Scores
-- =====================================================
-- Stores factor scores for individual markets at specific dates
CREATE TABLE IF NOT EXISTS market_factor_scores (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    score_date TIMESTAMP NOT NULL,
    
    -- Raw factor values
    liquidity_factor FLOAT,          -- log(liquidity + 1)
    volume_factor FLOAT,             -- log(volume_24h + 1)
    time_to_close_factor FLOAT,      -- log(days_until_close)
    
    -- Category factors (one-hot encoded, 0 or 1)
    category_politics FLOAT,
    category_crypto FLOAT,
    category_sports FLOAT,
    
    -- Derived factors
    momentum_factor FLOAT,           -- 7-day price change
    volatility_factor FLOAT,         -- 7-day price volatility
    
    -- Percentile ranks (0-100)
    liquidity_percentile FLOAT,
    volume_percentile FLOAT,
    momentum_percentile FLOAT,
    volatility_percentile FLOAT,
    
    -- Composite scores
    composite_score FLOAT,           -- Overall factor score
    
    -- Metadata
    universe_size INTEGER,           -- Number of markets in calculation
    calculation_version VARCHAR(50) DEFAULT '1.0',
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    
    CONSTRAINT market_factor_scores_unique UNIQUE(market_id, score_date)
);

-- Indexes for market_factor_scores
CREATE INDEX IF NOT EXISTS idx_market_factor_scores_market_id ON market_factor_scores(market_id);
CREATE INDEX IF NOT EXISTS idx_market_factor_scores_score_date ON market_factor_scores(score_date DESC);
CREATE INDEX IF NOT EXISTS idx_market_factor_scores_market_date ON market_factor_scores(market_id, score_date DESC);
CREATE INDEX IF NOT EXISTS idx_market_factor_scores_composite ON market_factor_scores(composite_score DESC) WHERE composite_score IS NOT NULL;

-- =====================================================
-- Daily Factor Returns
-- =====================================================
-- Stores daily returns for each factor (long-short portfolio returns)
CREATE TABLE IF NOT EXISTS daily_factor_returns (
    id SERIAL PRIMARY KEY,
    return_date DATE NOT NULL,
    
    -- Market factor
    mkt_rf FLOAT,                    -- Market excess return (market - risk_free)
    
    -- Polymarket-specific factors
    liq FLOAT,                       -- Liquidity factor (high liquidity - low liquidity)
    vol_factor FLOAT,                -- Volume factor (high volume - low volume)
    mom FLOAT,                       -- Momentum (winners - losers)
    ttc FLOAT,                       -- Time-to-close factor (far - near)
    
    -- Category factors
    politics FLOAT,                  -- Politics category return
    crypto FLOAT,                    -- Crypto category return
    sports FLOAT,                    -- Sports category return
    
    -- Metadata
    universe_size INTEGER,           -- Number of markets used
    calculation_method VARCHAR(100) DEFAULT 'long_short_terciles',
    created_at TIMESTAMP DEFAULT NOW(),
    
    CONSTRAINT daily_factor_returns_unique UNIQUE(return_date)
);

-- Indexes for daily_factor_returns
CREATE INDEX IF NOT EXISTS idx_daily_factor_returns_date ON daily_factor_returns(return_date DESC);

-- =====================================================
-- Portfolio Factor Exposures
-- =====================================================
-- Stores portfolio-level factor exposures at specific snapshots
CREATE TABLE IF NOT EXISTS portfolio_factor_exposures (
    id SERIAL PRIMARY KEY,
    portfolio_id INTEGER,            -- NULL for strategy-level analysis
    strategy_name VARCHAR(255),      -- Strategy identifier (if not portfolio)
    snapshot_date TIMESTAMP NOT NULL,
    
    -- Average factor scores (weighted by position size)
    avg_liquidity_score FLOAT,
    avg_volume_score FLOAT,
    avg_momentum_score FLOAT,
    avg_volatility_score FLOAT,
    
    -- Factor tilts (-1 to +1, relative to market neutral)
    liquidity_tilt FLOAT,
    volume_tilt FLOAT,
    momentum_tilt FLOAT,
    volatility_tilt FLOAT,
    
    -- Category exposures (% of portfolio)
    politics_exposure FLOAT,
    crypto_exposure FLOAT,
    sports_exposure FLOAT,
    
    -- Portfolio statistics
    position_count INTEGER,
    total_notional FLOAT,
    herfindahl_index FLOAT,          -- Concentration metric (0-1)
    
    -- Risk metrics
    estimated_beta FLOAT,            -- Portfolio beta to market
    estimated_alpha FLOAT,           -- Alpha (annualized)
    r_squared FLOAT,                 -- Goodness of fit
    
    -- Metadata
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    
    CONSTRAINT portfolio_factor_exposures_check CHECK (
        (portfolio_id IS NOT NULL AND strategy_name IS NULL) OR
        (portfolio_id IS NULL AND strategy_name IS NOT NULL)
    )
);

-- Indexes for portfolio_factor_exposures
CREATE INDEX IF NOT EXISTS idx_portfolio_factor_exposures_portfolio ON portfolio_factor_exposures(portfolio_id, snapshot_date DESC) WHERE portfolio_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_portfolio_factor_exposures_strategy ON portfolio_factor_exposures(strategy_name, snapshot_date DESC) WHERE strategy_name IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_portfolio_factor_exposures_date ON portfolio_factor_exposures(snapshot_date DESC);

-- =====================================================
-- Market Factor Exposures (Regression Results)
-- =====================================================
-- Stores factor regression results for individual markets
CREATE TABLE IF NOT EXISTS market_factor_exposures (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    analysis_date TIMESTAMP NOT NULL,
    lookback_days INTEGER DEFAULT 30,
    
    -- Factor betas (exposure coefficients)
    beta_mkt FLOAT,                  -- Market beta
    beta_liq FLOAT,                  -- Liquidity factor beta
    beta_vol FLOAT,                  -- Volume factor beta
    beta_mom FLOAT,                  -- Momentum factor beta
    beta_ttc FLOAT,                  -- Time-to-close factor beta
    
    -- Regression statistics
    alpha FLOAT,                     -- Intercept (annualized)
    r_squared FLOAT,                 -- R²
    residual_vol FLOAT,              -- Residual volatility (annualized)
    information_ratio FLOAT,         -- Alpha / residual_vol
    
    -- Data quality
    observations INTEGER,            -- Number of data points
    
    -- Metadata
    created_at TIMESTAMP DEFAULT NOW(),
    
    CONSTRAINT market_factor_exposures_unique UNIQUE(market_id, analysis_date, lookback_days)
);

-- Indexes for market_factor_exposures
CREATE INDEX IF NOT EXISTS idx_market_factor_exposures_market ON market_factor_exposures(market_id, analysis_date DESC);
CREATE INDEX IF NOT EXISTS idx_market_factor_exposures_alpha ON market_factor_exposures(alpha DESC) WHERE alpha IS NOT NULL;

-- =====================================================
-- Comments
-- =====================================================
COMMENT ON TABLE market_factor_scores IS 'Factor scores for individual markets (characteristics-based)';
COMMENT ON TABLE daily_factor_returns IS 'Daily returns of factor portfolios (long-short)';
COMMENT ON TABLE portfolio_factor_exposures IS 'Portfolio-level factor exposures and tilts';
COMMENT ON TABLE market_factor_exposures IS 'Factor regression results for individual markets';

COMMENT ON COLUMN market_factor_scores.liquidity_factor IS 'Log-transformed liquidity';
COMMENT ON COLUMN market_factor_scores.momentum_factor IS '7-day price change percentage';
COMMENT ON COLUMN market_factor_scores.volatility_factor IS '7-day annualized volatility';

COMMENT ON COLUMN daily_factor_returns.mkt_rf IS 'Market excess return (market - risk_free_rate)';
COMMENT ON COLUMN daily_factor_returns.liq IS 'High liquidity minus low liquidity portfolio return';
COMMENT ON COLUMN daily_factor_returns.mom IS 'Winners minus losers portfolio return';

COMMENT ON COLUMN portfolio_factor_exposures.herfindahl_index IS 'Sum of squared weights (concentration metric, 0=diversified, 1=concentrated)';
COMMENT ON COLUMN portfolio_factor_exposures.estimated_beta IS 'Portfolio beta from factor regression';

-- =====================================================
-- Grant permissions (adjust as needed for your setup)
-- =====================================================
-- GRANT SELECT, INSERT, UPDATE ON market_factor_scores TO polytrader_app;
-- GRANT SELECT, INSERT ON daily_factor_returns TO polytrader_app;
-- GRANT SELECT, INSERT, UPDATE ON portfolio_factor_exposures TO polytrader_app;
-- GRANT SELECT, INSERT ON market_factor_exposures TO polytrader_app;
