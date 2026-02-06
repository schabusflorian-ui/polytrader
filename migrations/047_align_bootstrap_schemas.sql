-- Migration 047: Align bootstrap-created tables with ORM models and migrations
-- Fixes schema mismatches when bootstrap runs on fresh DBs vs migration-created DBs.
-- All statements are idempotent (safe to re-run).

-- ============================================================================
-- 1. trader_profiles: Bootstrap uses trader_id as PK, ORM uses id SERIAL + trader_id UNIQUE
--    Add missing columns from ORM that bootstrap doesn't include.
-- ============================================================================

-- Add columns that ORM expects but bootstrap doesn't create
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS total_trades INTEGER DEFAULT 0;
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS profitable_trades INTEGER DEFAULT 0;
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS losing_trades INTEGER DEFAULT 0;
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS realized_pnl NUMERIC(20,8) DEFAULT 0;
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS unrealized_pnl NUMERIC(20,8) DEFAULT 0;
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS max_profit NUMERIC(20,8);
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS max_loss NUMERIC(20,8);
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS avg_position_size NUMERIC(20,8);
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS max_position_size NUMERIC(20,8);
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS total_volume_traded NUMERIC(20,8);
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS avg_hold_duration_hours NUMERIC(10,2);
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS median_hold_duration_hours NUMERIC(10,2);
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS trade_frequency_per_day NUMERIC(10,2);
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS preferred_categories TEXT[];
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS trader_tier VARCHAR(20);
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS risk_profile VARCHAR(20);
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS trading_style VARCHAR(20);
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS first_trade_date TIMESTAMPTZ;
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS last_trade_date TIMESTAMPTZ;
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW();

-- Indexes for trader_profiles
CREATE INDEX IF NOT EXISTS idx_trader_profiles_tier ON trader_profiles(trader_tier);
CREATE INDEX IF NOT EXISTS idx_trader_profiles_volume ON trader_profiles(total_volume_traded);
CREATE INDEX IF NOT EXISTS idx_trader_profiles_pnl ON trader_profiles(total_pnl);
CREATE INDEX IF NOT EXISTS idx_trader_profiles_last_trade ON trader_profiles(last_trade_date);

-- ============================================================================
-- 2. risk_controls: Bootstrap schema is completely wrong vs ORM model
--    Add missing ORM columns to bootstrap-created tables.
-- ============================================================================

ALTER TABLE risk_controls ADD COLUMN IF NOT EXISTS control_id VARCHAR(255);
ALTER TABLE risk_controls ADD COLUMN IF NOT EXISTS position_id VARCHAR(255);
ALTER TABLE risk_controls ADD COLUMN IF NOT EXISTS outcome_id VARCHAR(255);
ALTER TABLE risk_controls ADD COLUMN IF NOT EXISTS trigger_pnl_pct NUMERIC(10,6);
ALTER TABLE risk_controls ADD COLUMN IF NOT EXISTS trailing_distance NUMERIC(20,8);
ALTER TABLE risk_controls ADD COLUMN IF NOT EXISTS trailing_high_water_mark NUMERIC(20,8);
ALTER TABLE risk_controls ADD COLUMN IF NOT EXISTS time_based_exit_at TIMESTAMPTZ;
ALTER TABLE risk_controls ADD COLUMN IF NOT EXISTS trigger_reason TEXT;
ALTER TABLE risk_controls ADD COLUMN IF NOT EXISTS exit_order_id VARCHAR(255);

-- Indexes for risk_controls
CREATE INDEX IF NOT EXISTS idx_risk_controls_active ON risk_controls(status, position_id);
CREATE INDEX IF NOT EXISTS idx_risk_controls_position ON risk_controls(position_id);
CREATE INDEX IF NOT EXISTS idx_risk_controls_market ON risk_controls(market_id, outcome_id);
CREATE INDEX IF NOT EXISTS idx_risk_controls_type ON risk_controls(control_type);
CREATE INDEX IF NOT EXISTS idx_risk_controls_created ON risk_controls(created_at);
CREATE INDEX IF NOT EXISTS idx_risk_controls_triggered ON risk_controls(triggered_at);

-- ============================================================================
-- 3. ohlcv_bars: Add market_id to UNIQUE constraint for Polymarket data
--    Bootstrap has UNIQUE(outcome_id, timestamp, timeframe) but should include market_id.
--    We can't ALTER a unique constraint, so add a new one.
-- ============================================================================

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'uq_ohlcv_bars_market_outcome_time'
    ) THEN
        -- Add the correct unique constraint including market_id
        ALTER TABLE ohlcv_bars ADD CONSTRAINT uq_ohlcv_bars_market_outcome_time
            UNIQUE (market_id, outcome_id, timestamp, timeframe);
    END IF;
END $$;

-- ============================================================================
-- 4. backtest_results + backtest_result_trades: Create if not exists
--    These are needed for the newly-enabled backtest router.
-- ============================================================================

CREATE TABLE IF NOT EXISTS backtest_results (
    id SERIAL PRIMARY KEY,
    run_id UUID UNIQUE NOT NULL,
    agent_name VARCHAR(100) NOT NULL,
    strategy_name VARCHAR(255) NOT NULL,
    start_date TIMESTAMPTZ NOT NULL,
    end_date TIMESTAMPTZ NOT NULL,
    initial_capital NUMERIC(20,8) NOT NULL DEFAULT 10000,
    final_equity NUMERIC(20,8),
    total_return_pct NUMERIC(10,4),
    sharpe_ratio NUMERIC(8,4),
    sortino_ratio NUMERIC(8,4),
    max_drawdown_pct NUMERIC(10,4),
    win_rate NUMERIC(5,4),
    profit_factor NUMERIC(8,4),
    calmar_ratio NUMERIC(8,4),
    total_trades INTEGER DEFAULT 0,
    winning_trades INTEGER DEFAULT 0,
    losing_trades INTEGER DEFAULT 0,
    avg_trade_duration_hours NUMERIC(10,2),
    avg_edge_per_trade NUMERIC(8,4),
    var_95 NUMERIC(10,4),
    cvar_95 NUMERIC(10,4),
    skewness NUMERIC(8,4),
    kurtosis NUMERIC(8,4),
    resolved_markets_count INTEGER,
    total_markets_analyzed INTEGER,
    category_filter JSONB,
    parameters JSONB NOT NULL DEFAULT '{}'::jsonb,
    validation_method VARCHAR(50),
    train_sharpe NUMERIC(8,4),
    test_sharpe NUMERIC(8,4),
    overfitting_score NUMERIC(5,4),
    param_stability_score NUMERIC(5,4),
    sharpe_ci_lower NUMERIC(8,4),
    sharpe_ci_upper NUMERIC(8,4),
    return_ci_lower NUMERIC(10,4),
    return_ci_upper NUMERIC(10,4),
    alpha NUMERIC(10,4),
    alpha_significant BOOLEAN,
    factor_exposures JSONB,
    regime_performance JSONB,
    regime_robust BOOLEAN,
    category_performance JSONB,
    best_categories TEXT[],
    worst_categories TEXT[],
    gross_sharpe NUMERIC(8,4),
    net_sharpe NUMERIC(8,4),
    avg_cost_per_trade NUMERIC(8,4),
    breakeven_edge NUMERIC(8,4),
    learnings JSONB,
    recommendations JSONB,
    warnings TEXT[],
    status VARCHAR(50) DEFAULT 'completed',
    error_message TEXT,
    execution_time_seconds NUMERIC(10,2),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_backtest_results_agent ON backtest_results(agent_name, created_at);
CREATE INDEX IF NOT EXISTS idx_backtest_results_strategy ON backtest_results(strategy_name, created_at);
CREATE INDEX IF NOT EXISTS idx_backtest_results_agent_strategy ON backtest_results(agent_name, strategy_name, created_at);
CREATE INDEX IF NOT EXISTS idx_backtest_results_sharpe ON backtest_results(sharpe_ratio);
CREATE INDEX IF NOT EXISTS idx_backtest_results_date_range ON backtest_results(start_date, end_date);
CREATE INDEX IF NOT EXISTS idx_backtest_results_validation ON backtest_results(validation_method, overfitting_score);
CREATE INDEX IF NOT EXISTS idx_backtest_results_status ON backtest_results(status, created_at);

CREATE TABLE IF NOT EXISTS backtest_result_trades (
    id SERIAL PRIMARY KEY,
    backtest_run_id UUID REFERENCES backtest_results(run_id) ON DELETE CASCADE,
    trade_id VARCHAR(255) NOT NULL,
    market_id VARCHAR(255),
    outcome_id VARCHAR(255),
    entry_time TIMESTAMPTZ NOT NULL,
    exit_time TIMESTAMPTZ,
    entry_price NUMERIC(10,8) NOT NULL,
    exit_price NUMERIC(10,8),
    quantity NUMERIC(20,8) NOT NULL,
    side VARCHAR(10) NOT NULL,
    pnl NUMERIC(20,8),
    fee NUMERIC(20,8),
    is_winning BOOLEAN,
    strategy_name VARCHAR(255),
    category VARCHAR(100),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_backtest_trades_run ON backtest_result_trades(backtest_run_id);
CREATE INDEX IF NOT EXISTS idx_backtest_trades_market ON backtest_result_trades(market_id);
CREATE INDEX IF NOT EXISTS idx_backtest_trades_pnl ON backtest_result_trades(pnl);
