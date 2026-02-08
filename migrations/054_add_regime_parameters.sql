-- Migration 054: Add regime support to agent_strategy_parameters
-- Phase 3: Regime-Aware Parameters

-- Add regime column to agent_strategy_parameters table
ALTER TABLE agent_strategy_parameters
ADD COLUMN IF NOT EXISTS regime TEXT;

-- Index for querying by agent, strategy, and regime
CREATE INDEX IF NOT EXISTS idx_agent_strategy_params_regime
    ON agent_strategy_parameters(agent_name, strategy_name, regime);

-- Table to track regime transitions
CREATE TABLE IF NOT EXISTS agent_regime_transitions (
    id SERIAL PRIMARY KEY,
    agent_name TEXT NOT NULL REFERENCES agent_deployment_state(agent_name) ON DELETE CASCADE,
    transition_time TIMESTAMP NOT NULL DEFAULT NOW(),
    from_regime TEXT,
    to_regime TEXT NOT NULL,

    -- Context at transition
    strategies_before TEXT[],
    strategies_after TEXT[],
    parameters_changed JSONB,

    -- Trigger information
    trigger_reason TEXT,  -- 'regime_detected', 'manual', 'performance_degradation'
    confidence FLOAT,  -- Classification confidence (0-1)

    -- Market conditions at transition
    market_conditions JSONB,

    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

-- Index for querying by agent
CREATE INDEX IF NOT EXISTS idx_regime_transitions_agent
    ON agent_regime_transitions(agent_name);

-- Index for querying by time
CREATE INDEX IF NOT EXISTS idx_regime_transitions_time
    ON agent_regime_transitions(transition_time DESC);

-- Index for querying by regime
CREATE INDEX IF NOT EXISTS idx_regime_transitions_regime
    ON agent_regime_transitions(to_regime);

-- Comments
COMMENT ON COLUMN agent_strategy_parameters.regime IS 'Market regime for these parameters (NULL = default, or specific regime like HIGH_VOLATILITY)';
COMMENT ON TABLE agent_regime_transitions IS 'Log of regime transitions for agents with context and parameters changed';
COMMENT ON COLUMN agent_regime_transitions.confidence IS 'Confidence in regime classification (0-1)';
COMMENT ON COLUMN agent_regime_transitions.market_conditions IS 'JSONB with volatility, trend, liquidity at transition time';
