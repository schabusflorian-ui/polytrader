-- Migration 025: Add IC Metrics Table
-- Description: Add table for storing Information Coefficient metrics for strategies
-- Date: 2026-01-18
-- Purpose: Enable continuous IC tracking and historical trend analysis

-- =====================================================
-- Strategy IC Metrics
-- =====================================================
-- Stores IC analysis results for strategies over time
CREATE TABLE IF NOT EXISTS strategy_ic_metrics (
    id SERIAL PRIMARY KEY,
    strategy_name VARCHAR(255) NOT NULL,
    analysis_timestamp TIMESTAMP NOT NULL,
    lookback_days INTEGER NOT NULL DEFAULT 90,
    
    -- Core IC metrics
    ic FLOAT NOT NULL,                      -- Information Coefficient (Spearman correlation)
    ic_pvalue FLOAT NOT NULL,               -- Statistical significance (p-value)
    ic_pvalue_adjusted FLOAT,               -- FDR-adjusted p-value
    is_significant BOOLEAN NOT NULL,        -- Whether IC is statistically significant
    is_significant_adjusted BOOLEAN,        -- Whether IC is significant after FDR correction
    
    -- Enhanced metrics
    mutual_info FLOAT DEFAULT 0.0,          -- Mutual information (non-linear dependency)
    combined_score FLOAT DEFAULT 0.0,       -- Combined IC + MI score
    ic_std FLOAT DEFAULT 0.0,               -- Standard deviation of IC
    icir FLOAT DEFAULT 0.0,                 -- IC Information Ratio (IC / std(IC))
    
    -- Performance metrics
    num_signals INTEGER NOT NULL,           -- Number of signals analyzed
    mean_return FLOAT NOT NULL,             -- Average return
    win_rate FLOAT NOT NULL,                -- Win rate
    sharpe_ratio FLOAT NOT NULL,            -- Sharpe ratio
    
    -- Classification
    status VARCHAR(50) NOT NULL,            -- STRONG | WEAK | NEGATIVE | INSUFFICIENT_DATA | NOT_SIGNIFICANT
    
    -- Metadata
    created_at TIMESTAMP DEFAULT NOW(),
    
    CONSTRAINT strategy_ic_metrics_unique UNIQUE(strategy_name, analysis_timestamp, lookback_days)
);

-- Indexes for strategy_ic_metrics
CREATE INDEX IF NOT EXISTS idx_strategy_ic_metrics_strategy ON strategy_ic_metrics(strategy_name, analysis_timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_strategy_ic_metrics_timestamp ON strategy_ic_metrics(analysis_timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_strategy_ic_metrics_ic ON strategy_ic_metrics(ic DESC) WHERE is_significant = TRUE;
CREATE INDEX IF NOT EXISTS idx_strategy_ic_metrics_status ON strategy_ic_metrics(status, strategy_name);
CREATE INDEX IF NOT EXISTS idx_strategy_ic_metrics_icir ON strategy_ic_metrics(icir DESC) WHERE icir IS NOT NULL;

-- =====================================================
-- IC Decay Tracking
-- =====================================================
-- Stores IC calculated over multiple time windows for decay detection
CREATE TABLE IF NOT EXISTS strategy_ic_decay (
    id SERIAL PRIMARY KEY,
    strategy_name VARCHAR(255) NOT NULL,
    analysis_timestamp TIMESTAMP NOT NULL,
    
    -- IC by window
    ic_30d FLOAT,                           -- IC over last 30 days
    ic_90d FLOAT,                           -- IC over last 90 days
    ic_180d FLOAT,                          -- IC over last 180 days
    
    -- Sample sizes
    signals_30d INTEGER,
    signals_90d INTEGER,
    signals_180d INTEGER,
    
    -- Decay metrics
    decay_rate FLOAT,                       -- Linear decay rate (IC_30d - IC_180d) / 150 days
    is_decaying BOOLEAN,                    -- Whether IC is declining
    
    -- Metadata
    created_at TIMESTAMP DEFAULT NOW(),
    
    CONSTRAINT strategy_ic_decay_unique UNIQUE(strategy_name, analysis_timestamp)
);

-- Indexes for strategy_ic_decay
CREATE INDEX IF NOT EXISTS idx_strategy_ic_decay_strategy ON strategy_ic_decay(strategy_name, analysis_timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_strategy_ic_decay_decaying ON strategy_ic_decay(is_decaying, strategy_name) WHERE is_decaying = TRUE;

-- =====================================================
-- Comments
-- =====================================================
COMMENT ON TABLE strategy_ic_metrics IS 'Information Coefficient metrics for strategy validation';
COMMENT ON TABLE strategy_ic_decay IS 'IC decay tracking across multiple time windows';

COMMENT ON COLUMN strategy_ic_metrics.ic IS 'Spearman rank correlation between signal strength and realized returns';
COMMENT ON COLUMN strategy_ic_metrics.icir IS 'IC Information Ratio - stability metric (IC / std(IC))';
COMMENT ON COLUMN strategy_ic_metrics.mutual_info IS 'Mutual information - captures non-linear dependencies';
COMMENT ON COLUMN strategy_ic_metrics.combined_score IS 'Weighted combination of IC and mutual information';
COMMENT ON COLUMN strategy_ic_metrics.status IS 'Classification: STRONG (IC > 0.10), WEAK (IC > 0.05), NEGATIVE (IC < 0), NOT_SIGNIFICANT (p > 0.05), INSUFFICIENT_DATA';

COMMENT ON COLUMN strategy_ic_decay.decay_rate IS 'Linear decay rate in IC points per day';
COMMENT ON COLUMN strategy_ic_decay.is_decaying IS 'TRUE if IC_30d < IC_180d by more than 0.02';

-- =====================================================
-- Grant permissions (adjust as needed for your setup)
-- =====================================================
-- GRANT SELECT, INSERT, UPDATE ON strategy_ic_metrics TO polytrader_app;
-- GRANT SELECT, INSERT, UPDATE ON strategy_ic_decay TO polytrader_app;
