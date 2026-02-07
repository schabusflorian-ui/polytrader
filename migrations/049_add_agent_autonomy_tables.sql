-- Migration 049: Agent Autonomy Infrastructure
-- Phase 1: State Persistence System
-- Creates tables for autonomous agent lifecycle, learned parameters, and performance tracking

-- ============================================================================
-- Agent Deployment State
-- ============================================================================
-- Tracks current deployment status and configuration for each autonomous agent
CREATE TABLE IF NOT EXISTS agent_deployment_state (
    agent_name TEXT PRIMARY KEY,
    agent_version TEXT NOT NULL,

    -- Lifecycle stage
    deployment_mode TEXT NOT NULL CHECK (deployment_mode IN ('training', 'paper', 'canary', 'live', 'retired')),
    lifecycle_stage TEXT NOT NULL CHECK (lifecycle_stage IN ('TRAINING', 'PAPER', 'CANARY', 'LIVE', 'RETIRED')),

    -- Active strategies
    active_strategy_names TEXT[] NOT NULL DEFAULT '{}',

    -- Regime awareness
    current_regime TEXT,  -- Current detected regime (HIGH_VOLATILITY, MEAN_REVERTING, etc.)
    regime_strategy_map JSONB,  -- Map of regime -> strategy names (e.g., {"HIGH_VOLATILITY": ["orderflow_strategy"]})

    -- Learned parameters
    learned_parameters JSONB,  -- Strategy-specific learned parameters

    -- Capital allocation
    allocated_capital DECIMAL(20, 6) NOT NULL,
    initial_capital DECIMAL(20, 6) NOT NULL,

    -- Performance metrics (rolling windows)
    live_sharpe_ratio_1d DECIMAL(10, 4),
    live_sharpe_ratio_7d DECIMAL(10, 4),
    live_sharpe_ratio_30d DECIMAL(10, 4),

    -- Tournament ranking
    tournament_rank INTEGER,
    tournament_id TEXT,
    composite_score DECIMAL(10, 4),

    -- Risk monitoring
    max_drawdown_pct DECIMAL(10, 4),
    max_drawdown_trigger DECIMAL(10, 4) DEFAULT 20.0,  -- Auto-retire at this drawdown
    current_drawdown_pct DECIMAL(10, 4) DEFAULT 0.0,

    -- Governance
    promotion_date TIMESTAMPTZ,
    retirement_date TIMESTAMPTZ,
    retirement_reason TEXT,

    -- State management
    state_data JSONB,  -- Additional agent-specific state
    last_state_update TIMESTAMPTZ DEFAULT NOW(),

    -- Timestamps
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_agent_deployment_mode ON agent_deployment_state(deployment_mode);
CREATE INDEX IF NOT EXISTS idx_agent_lifecycle_stage ON agent_deployment_state(lifecycle_stage);
CREATE INDEX IF NOT EXISTS idx_agent_tournament_rank ON agent_deployment_state(tournament_rank) WHERE tournament_rank IS NOT NULL;

-- ============================================================================
-- Agent Strategy Parameters
-- ============================================================================
-- Stores optimized parameters for each strategy, per agent, per regime
CREATE TABLE IF NOT EXISTS agent_strategy_parameters (
    id SERIAL PRIMARY KEY,
    agent_name TEXT NOT NULL REFERENCES agent_deployment_state(agent_name) ON DELETE CASCADE,
    strategy_name TEXT NOT NULL,
    regime TEXT,  -- NULL means regime-agnostic parameters

    -- Parameter storage
    parameters JSONB NOT NULL,  -- Optimized parameter values

    -- Performance metrics for these parameters
    performance_metrics JSONB,  -- Sharpe, win rate, profit factor, etc.
    validation_sharpe DECIMAL(10, 4),
    parameter_stability_score DECIMAL(5, 4),  -- From nested CV, 0-1

    -- Provenance
    source TEXT NOT NULL CHECK (source IN ('nested_cv', 'walk_forward', 'online_learning', 'manual')),
    optimization_run_id TEXT,

    -- Version tracking
    version INTEGER NOT NULL DEFAULT 1,
    is_active BOOLEAN DEFAULT TRUE,  -- Current active parameters

    -- Timestamps
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Partial unique index to ensure only one active parameter set per agent/strategy/regime
CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_strategy_params_unique_active
    ON agent_strategy_parameters(agent_name, strategy_name, COALESCE(regime, '')) WHERE is_active = TRUE;

CREATE INDEX IF NOT EXISTS idx_agent_strategy_params_active ON agent_strategy_parameters(agent_name, strategy_name, regime) WHERE is_active = TRUE;
CREATE INDEX IF NOT EXISTS idx_agent_strategy_params_version ON agent_strategy_parameters(agent_name, strategy_name, version);

-- ============================================================================
-- Live Performance Snapshots
-- ============================================================================
-- Hourly snapshots of agent performance for monitoring and divergence detection
CREATE TABLE IF NOT EXISTS live_performance_snapshots (
    id SERIAL PRIMARY KEY,
    agent_name TEXT NOT NULL REFERENCES agent_deployment_state(agent_name) ON DELETE CASCADE,
    snapshot_time TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- Rolling Sharpe ratios
    sharpe_ratio_1d DECIMAL(10, 4),
    sharpe_ratio_7d DECIMAL(10, 4),
    sharpe_ratio_30d DECIMAL(10, 4),

    -- Returns
    total_return_pct DECIMAL(10, 4),
    daily_return_pct DECIMAL(10, 4),

    -- Risk metrics
    max_drawdown_pct DECIMAL(10, 4),
    current_drawdown_pct DECIMAL(10, 4),
    volatility DECIMAL(10, 4),

    -- Trade statistics
    total_trades INTEGER,
    win_rate DECIMAL(5, 4),
    profit_factor DECIMAL(10, 4),

    -- Divergence from backtest
    backtest_sharpe DECIMAL(10, 4),  -- Expected Sharpe from backtest
    divergence_score DECIMAL(10, 4),  -- (backtest - live) / backtest
    is_divergent BOOLEAN DEFAULT FALSE,  -- TRUE if divergence > threshold

    -- Current regime
    current_regime TEXT,
    regime_confidence DECIMAL(5, 4),

    -- Capital
    current_capital DECIMAL(20, 6),
    allocated_capital DECIMAL(20, 6),

    -- Metadata
    metadata JSONB
);

CREATE INDEX IF NOT EXISTS idx_live_perf_agent_time ON live_performance_snapshots(agent_name, snapshot_time DESC);
CREATE INDEX IF NOT EXISTS idx_live_perf_divergent ON live_performance_snapshots(agent_name) WHERE is_divergent = TRUE;

-- ============================================================================
-- Agent Regime Transitions
-- ============================================================================
-- History of regime changes and corresponding strategy adjustments
CREATE TABLE IF NOT EXISTS agent_regime_transitions (
    id SERIAL PRIMARY KEY,
    agent_name TEXT NOT NULL REFERENCES agent_deployment_state(agent_name) ON DELETE CASCADE,
    transition_time TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- Regime change
    from_regime TEXT,
    to_regime TEXT NOT NULL,
    regime_confidence DECIMAL(5, 4),

    -- Strategy changes
    strategies_before TEXT[],
    strategies_after TEXT[],
    strategies_added TEXT[],
    strategies_removed TEXT[],

    -- Parameters changed
    parameters_reloaded BOOLEAN DEFAULT FALSE,

    -- Trigger information
    trigger_reason TEXT,  -- 'scheduled_check', 'manual', 'performance_drop', etc.
    triggered_by TEXT,

    -- Smoothing (require N consecutive detections)
    consecutive_detections INTEGER DEFAULT 1,
    required_confirmations INTEGER DEFAULT 3,

    -- Metadata
    metadata JSONB
);

CREATE INDEX IF NOT EXISTS idx_regime_transitions_agent_time ON agent_regime_transitions(agent_name, transition_time DESC);
CREATE INDEX IF NOT EXISTS idx_regime_transitions_regime ON agent_regime_transitions(to_regime);

-- ============================================================================
-- Agent Learning Events
-- ============================================================================
-- Records when agents trigger re-optimization or parameter updates
CREATE TABLE IF NOT EXISTS agent_learning_events (
    id SERIAL PRIMARY KEY,
    agent_name TEXT NOT NULL REFERENCES agent_deployment_state(agent_name) ON DELETE CASCADE,
    event_time TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- Event type
    event_type TEXT NOT NULL CHECK (event_type IN ('online_update', 'offline_reoptimization', 'hot_reload', 'manual_update')),

    -- Trigger
    trigger_reason TEXT,  -- 'trade_outcome', 'schedule', '100_trades', '30_days', '30pct_drop', 'manual'

    -- Learning details
    strategy_name TEXT,
    num_new_trades INTEGER,
    performance_before JSONB,
    performance_after JSONB,

    -- Parameters
    parameters_before JSONB,
    parameters_after JSONB,
    parameter_changes TEXT[],  -- List of changed parameter names

    -- Outcome
    was_successful BOOLEAN,
    error_message TEXT,

    -- Metadata
    metadata JSONB
);

CREATE INDEX IF NOT EXISTS idx_learning_events_agent_time ON agent_learning_events(agent_name, event_time DESC);
CREATE INDEX IF NOT EXISTS idx_learning_events_type ON agent_learning_events(event_type);

-- ============================================================================
-- Deployment History
-- ============================================================================
-- Audit trail of all deployment actions (promotions, rollbacks, retirements)
CREATE TABLE IF NOT EXISTS agent_deployment_history (
    id SERIAL PRIMARY KEY,
    agent_name TEXT NOT NULL,
    deployment_time TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- Action
    action TEXT NOT NULL CHECK (action IN ('register', 'promote', 'demote', 'retire', 'rollback', 'update')),
    from_stage TEXT,
    to_stage TEXT,

    -- Details
    action_reason TEXT,
    triggered_by TEXT,  -- 'tournament', 'manual', 'performance_check', 'circuit_breaker'

    -- Version tracking
    agent_version TEXT,
    previous_version TEXT,

    -- Performance at deployment
    sharpe_at_deployment DECIMAL(10, 4),
    tournament_rank INTEGER,

    -- Capital changes
    capital_before DECIMAL(20, 6),
    capital_after DECIMAL(20, 6),

    -- Safety checks
    passed_safety_gates BOOLEAN,
    gate_results JSONB,

    -- Metadata
    metadata JSONB
);

CREATE INDEX IF NOT EXISTS idx_deployment_history_agent_time ON agent_deployment_history(agent_name, deployment_time DESC);
CREATE INDEX IF NOT EXISTS idx_deployment_history_action ON agent_deployment_history(action);

-- ============================================================================
-- Circuit Breaker Events
-- ============================================================================
-- Records when circuit breakers trigger and agents are paused
CREATE TABLE IF NOT EXISTS circuit_breaker_events (
    id SERIAL PRIMARY KEY,
    agent_name TEXT NOT NULL REFERENCES agent_deployment_state(agent_name) ON DELETE CASCADE,
    trigger_time TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- Trigger condition
    trigger_type TEXT NOT NULL CHECK (trigger_type IN ('consecutive_losses', 'max_drawdown', 'divergence', 'manual')),
    trigger_value DECIMAL(10, 4),
    threshold_value DECIMAL(10, 4),

    -- State
    breaker_opened BOOLEAN DEFAULT TRUE,
    breaker_closed_time TIMESTAMPTZ,
    auto_closed BOOLEAN DEFAULT FALSE,

    -- Impact
    trades_halted INTEGER,
    capital_protected DECIMAL(20, 6),

    -- Resolution
    resolution_action TEXT,  -- 'auto_retire', 'manual_fix', 'rollback', 'resume'
    resolved_by TEXT,
    resolution_notes TEXT,

    -- Metadata
    metadata JSONB
);

CREATE INDEX IF NOT EXISTS idx_circuit_breaker_agent_time ON circuit_breaker_events(agent_name, trigger_time DESC);
CREATE INDEX IF NOT EXISTS idx_circuit_breaker_open ON circuit_breaker_events(agent_name) WHERE breaker_opened = TRUE AND breaker_closed_time IS NULL;

-- ============================================================================
-- Update Triggers
-- ============================================================================
-- Automatically update updated_at timestamps
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER update_agent_deployment_state_updated_at
    BEFORE UPDATE ON agent_deployment_state
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_agent_strategy_parameters_updated_at
    BEFORE UPDATE ON agent_strategy_parameters
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- ============================================================================
-- Migration Complete
-- ============================================================================
-- This migration creates the full autonomous agent infrastructure
