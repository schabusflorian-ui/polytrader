-- Migration: Add live performance metrics tables
-- Date: 2026-01-18
-- Purpose: Support real-time performance monitoring and autonomous optimization

-- Live strategy metrics table (time-series data)
CREATE TABLE IF NOT EXISTS live_strategy_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_name TEXT NOT NULL,
    timestamp TIMESTAMP NOT NULL,
    
    -- 1-hour window metrics
    sharpe_1h REAL DEFAULT 0.0,
    win_rate_1h REAL DEFAULT 0.0,
    pnl_1h TEXT DEFAULT '0',  -- Stored as string for Decimal precision
    drawdown_1h REAL DEFAULT 0.0,
    trades_1h INTEGER DEFAULT 0,
    
    -- 24-hour window metrics
    sharpe_24h REAL DEFAULT 0.0,
    win_rate_24h REAL DEFAULT 0.0,
    pnl_24h TEXT DEFAULT '0',
    drawdown_24h REAL DEFAULT 0.0,
    trades_24h INTEGER DEFAULT 0,
    
    -- 7-day window metrics
    sharpe_7d REAL DEFAULT 0.0,
    win_rate_7d REAL DEFAULT 0.0,
    pnl_7d TEXT DEFAULT '0',
    drawdown_7d REAL DEFAULT 0.0,
    trades_7d INTEGER DEFAULT 0,
    
    -- 30-day window metrics
    sharpe_30d REAL DEFAULT 0.0,
    win_rate_30d REAL DEFAULT 0.0,
    pnl_30d TEXT DEFAULT '0',
    drawdown_30d REAL DEFAULT 0.0,
    trades_30d INTEGER DEFAULT 0,
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for efficient time-series queries
CREATE INDEX IF NOT EXISTS idx_live_metrics_strategy_time 
ON live_strategy_metrics(strategy_name, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_live_metrics_timestamp 
ON live_strategy_metrics(timestamp DESC);

-- Performance alerts table
CREATE TABLE IF NOT EXISTS performance_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_name TEXT NOT NULL,
    alert_type TEXT NOT NULL,  -- 'performance_degradation', 'loss_streak', 'drawdown_limit'
    severity TEXT NOT NULL,    -- 'warning', 'critical'
    timestamp TIMESTAMP NOT NULL,
    details TEXT,              -- JSON string with alert details
    acknowledged BOOLEAN DEFAULT FALSE,
    acknowledged_at TIMESTAMP,
    acknowledged_by TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_alerts_strategy_time 
ON performance_alerts(strategy_name, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_alerts_unacknowledged 
ON performance_alerts(acknowledged, timestamp DESC) 
WHERE acknowledged = FALSE;

-- A/B test tracking table
CREATE TABLE IF NOT EXISTS ab_tests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    test_id TEXT UNIQUE NOT NULL,
    base_strategy_name TEXT NOT NULL,
    variant_strategy_name TEXT NOT NULL,
    variant_params TEXT,       -- JSON string with parameter changes
    test_allocation REAL NOT NULL,  -- Fraction of traffic to variant (0.0-1.0)
    status TEXT NOT NULL,      -- 'running', 'completed', 'cancelled'
    
    -- Test configuration
    min_samples INTEGER DEFAULT 100,
    significance_level REAL DEFAULT 0.05,
    
    -- Results
    control_trades INTEGER DEFAULT 0,
    variant_trades INTEGER DEFAULT 0,
    p_value REAL,
    winner TEXT,               -- 'control', 'variant', 'inconclusive'
    
    started_at TIMESTAMP NOT NULL,
    ended_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_abtests_status 
ON ab_tests(status, started_at DESC);

-- Strategy parameter history (for online learning tracking)
CREATE TABLE IF NOT EXISTS strategy_parameter_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_name TEXT NOT NULL,
    parameter_name TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    update_reason TEXT,        -- 'online_learning', 'ab_test_winner', 'manual', 'regime_change'
    performance_before TEXT,   -- JSON with metrics before change
    performance_after TEXT,    -- JSON with metrics after change
    timestamp TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_param_history_strategy 
ON strategy_parameter_history(strategy_name, timestamp DESC);

-- Capital allocation history
CREATE TABLE IF NOT EXISTS capital_allocation_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_name TEXT NOT NULL,
    previous_allocation TEXT,  -- Stored as string for Decimal precision
    new_allocation TEXT,
    allocation_reason TEXT,    -- 'ranking_update', 'performance_trigger', 'regime_change', 'bandit_decision'
    rank INTEGER,
    sharpe_ratio REAL,
    timestamp TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_allocation_history_strategy 
ON capital_allocation_history(strategy_name, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_allocation_history_time 
ON capital_allocation_history(timestamp DESC);

-- Regime detection history
CREATE TABLE IF NOT EXISTS market_regime_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    regime TEXT NOT NULL,      -- 'trending', 'mean_reverting', 'volatile', 'stable', 'normal'
    confidence REAL,           -- Confidence in regime classification (0.0-1.0)
    volatility REAL,
    trend_strength REAL,
    volume_profile TEXT,
    detected_at TIMESTAMP NOT NULL,
    ended_at TIMESTAMP,
    duration_seconds INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_regime_history_time 
ON market_regime_history(detected_at DESC);

-- Multi-armed bandit state (Thompson Sampling)
CREATE TABLE IF NOT EXISTS bandit_state (
    strategy_name TEXT PRIMARY KEY,
    alpha REAL NOT NULL DEFAULT 1.0,  -- Beta distribution alpha parameter
    beta REAL NOT NULL DEFAULT 1.0,   -- Beta distribution beta parameter
    total_selections INTEGER DEFAULT 0,
    successful_outcomes INTEGER DEFAULT 0,
    last_updated TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Bandit selection history
CREATE TABLE IF NOT EXISTS bandit_selection_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_name TEXT NOT NULL,
    selection_score REAL,      -- Sampled value from distribution
    was_selected BOOLEAN NOT NULL,
    outcome BOOLEAN,           -- Whether trade was successful (if selected)
    timestamp TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_bandit_history_strategy 
ON bandit_selection_history(strategy_name, timestamp DESC);
