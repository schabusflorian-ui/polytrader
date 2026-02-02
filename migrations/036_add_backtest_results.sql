-- Migration 036: Add backtest_results table
-- Purpose: Persist backtest runs for tracking, comparison, and learning

-- Create backtest_results table
CREATE TABLE IF NOT EXISTS backtest_results (
    id SERIAL PRIMARY KEY,
    run_id UUID UNIQUE NOT NULL DEFAULT gen_random_uuid(),
    
    -- Agent and strategy identification
    agent_name VARCHAR(100) NOT NULL,
    strategy_name VARCHAR(255) NOT NULL,
    
    -- Time range of backtest
    start_date TIMESTAMP WITH TIME ZONE NOT NULL,
    end_date TIMESTAMP WITH TIME ZONE NOT NULL,
    
    -- Core performance metrics
    initial_capital NUMERIC(20, 8) NOT NULL DEFAULT 10000,
    final_equity NUMERIC(20, 8),
    total_return_pct NUMERIC(10, 4),
    sharpe_ratio NUMERIC(8, 4),
    sortino_ratio NUMERIC(8, 4),
    max_drawdown_pct NUMERIC(10, 4),
    win_rate NUMERIC(5, 4),
    profit_factor NUMERIC(8, 4),
    calmar_ratio NUMERIC(8, 4),
    
    -- Trade statistics
    total_trades INTEGER DEFAULT 0,
    winning_trades INTEGER DEFAULT 0,
    losing_trades INTEGER DEFAULT 0,
    avg_trade_duration_hours NUMERIC(10, 2),
    avg_edge_per_trade NUMERIC(8, 4),
    
    -- Risk metrics
    var_95 NUMERIC(10, 4),
    cvar_95 NUMERIC(10, 4),
    skewness NUMERIC(8, 4),
    kurtosis NUMERIC(8, 4),
    
    -- Data context
    resolved_markets_count INTEGER,
    total_markets_analyzed INTEGER,
    category_filter JSONB,  -- {"include": ["politics"], "exclude": ["sports"]}
    
    -- Parameters used
    parameters JSONB NOT NULL DEFAULT '{}',
    
    -- Validation methodology
    validation_method VARCHAR(50),  -- 'walk_forward', 'nested_cv', 'simple', 'monte_carlo'
    train_sharpe NUMERIC(8, 4),
    test_sharpe NUMERIC(8, 4),
    overfitting_score NUMERIC(5, 4),  -- train_sharpe - test_sharpe
    param_stability_score NUMERIC(5, 4),  -- 0-1, how stable are optimal params
    
    -- Confidence intervals (from bootstrap)
    sharpe_ci_lower NUMERIC(8, 4),
    sharpe_ci_upper NUMERIC(8, 4),
    return_ci_lower NUMERIC(10, 4),
    return_ci_upper NUMERIC(10, 4),
    
    -- Factor analysis
    alpha NUMERIC(10, 4),  -- Pure alpha after factor decomposition
    alpha_significant BOOLEAN,
    factor_exposures JSONB,  -- {"momentum": 0.3, "liquidity": -0.1}
    
    -- Regime analysis
    regime_performance JSONB,  -- {"calm": {"sharpe": 1.2}, "volatile": {"sharpe": 0.6}}
    regime_robust BOOLEAN,
    
    -- Category analysis  
    category_performance JSONB,  -- {"politics": {"sharpe": 1.5}, "crypto": {"sharpe": 0.8}}
    best_categories TEXT[],
    worst_categories TEXT[],
    
    -- Execution reality
    gross_sharpe NUMERIC(8, 4),  -- Before costs
    net_sharpe NUMERIC(8, 4),    -- After costs
    avg_cost_per_trade NUMERIC(8, 4),
    breakeven_edge NUMERIC(8, 4),
    
    -- Learnings and recommendations
    learnings JSONB,  -- Structured learnings from this run
    recommendations JSONB,  -- Recommended changes
    warnings TEXT[],  -- Risk warnings
    
    -- Status and metadata
    status VARCHAR(50) DEFAULT 'completed',  -- 'running', 'completed', 'failed'
    error_message TEXT,
    execution_time_seconds NUMERIC(10, 2),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    notes TEXT
);

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_backtest_results_agent ON backtest_results(agent_name, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_backtest_results_strategy ON backtest_results(strategy_name, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_backtest_results_agent_strategy ON backtest_results(agent_name, strategy_name, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_backtest_results_sharpe ON backtest_results(sharpe_ratio DESC NULLS LAST);
CREATE INDEX IF NOT EXISTS idx_backtest_results_date_range ON backtest_results(start_date, end_date);
CREATE INDEX IF NOT EXISTS idx_backtest_results_validation ON backtest_results(validation_method, overfitting_score);
CREATE INDEX IF NOT EXISTS idx_backtest_results_status ON backtest_results(status, created_at DESC);

-- Add comments
COMMENT ON TABLE backtest_results IS 'Stores backtest run results for tracking, comparison, and learning across all agents';
COMMENT ON COLUMN backtest_results.run_id IS 'Unique identifier for this backtest run';
COMMENT ON COLUMN backtest_results.overfitting_score IS 'Difference between train and test Sharpe - lower is better';
COMMENT ON COLUMN backtest_results.param_stability_score IS 'How consistent optimal params are across CV folds (0-1)';
COMMENT ON COLUMN backtest_results.learnings IS 'Structured learnings from this backtest run';
COMMENT ON COLUMN backtest_results.alpha IS 'Pure alpha after decomposing into factor exposures';

-- Create backtest_result_trades table for individual trade records
CREATE TABLE IF NOT EXISTS backtest_result_trades (
    id SERIAL PRIMARY KEY,
    backtest_run_id UUID REFERENCES backtest_results(run_id) ON DELETE CASCADE,
    trade_id VARCHAR(255) NOT NULL,
    market_id VARCHAR(255),
    outcome_id VARCHAR(255),
    entry_time TIMESTAMP WITH TIME ZONE NOT NULL,
    exit_time TIMESTAMP WITH TIME ZONE,
    entry_price NUMERIC(10, 8) NOT NULL,
    exit_price NUMERIC(10, 8),
    quantity NUMERIC(20, 8) NOT NULL,
    side VARCHAR(10) NOT NULL,  -- 'buy' or 'sell'
    pnl NUMERIC(20, 8),
    fee NUMERIC(20, 8),
    is_winning BOOLEAN,
    strategy_name VARCHAR(255),
    category VARCHAR(100),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_backtest_trades_run ON backtest_result_trades(backtest_run_id);
CREATE INDEX IF NOT EXISTS idx_backtest_trades_market ON backtest_result_trades(market_id);
CREATE INDEX IF NOT EXISTS idx_backtest_trades_pnl ON backtest_result_trades(pnl DESC NULLS LAST);

COMMENT ON TABLE backtest_result_trades IS 'Individual trades from backtest runs for detailed analysis';

-- Track migration
INSERT INTO migrations (id, name, applied_at)
VALUES (36, 'Add backtest_results and backtest_result_trades tables', CURRENT_TIMESTAMP)
ON CONFLICT (id) DO NOTHING;
