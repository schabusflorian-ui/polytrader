-- Migration 050: Claude AI Decision Logging
-- Tracks all decisions made by BundleClaudeAgent instances
-- Provides audit trail and learning feedback for AI agent system

-- ============================================================================
-- Claude Agent Decisions
-- ============================================================================
-- Records every decision made by Claude agents for audit trail and analysis
CREATE TABLE IF NOT EXISTS claude_agent_decisions (
    id SERIAL PRIMARY KEY,
    bundle_name TEXT NOT NULL,  -- e.g., "agent_01", "agent_06"
    decision_time TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- Decision category
    category TEXT NOT NULL CHECK (category IN (
        'tournament_preparation',
        'performance_analysis',
        'promotion_check',
        'parameter_tuning',
        'strategy_selection',
        'retirement_recommendation'
    )),

    -- Claude API details
    model TEXT NOT NULL,  -- e.g., "claude-opus-4-5", "claude-3-5-sonnet"
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    total_tokens INTEGER,
    api_cost_usd DECIMAL(10, 6),

    -- Input context
    input_context JSONB NOT NULL,  -- Context provided to Claude

    -- Decision output
    decision JSONB NOT NULL,  -- Parsed JSON decision from Claude
    raw_response TEXT,  -- Full Claude response text

    -- Decision metadata
    confidence DECIMAL(5, 4),  -- 0.0-1.0 confidence if provided
    reasoning TEXT,  -- Extracted reasoning from response

    -- Execution tracking
    was_executed BOOLEAN DEFAULT FALSE,
    execution_time TIMESTAMPTZ,
    execution_result TEXT,

    -- Outcome tracking (for learning)
    outcome_measured BOOLEAN DEFAULT FALSE,
    outcome_success BOOLEAN,
    outcome_metrics JSONB,  -- Performance after decision was executed

    -- Reference to related entities
    agent_name TEXT,  -- References agent_deployment_state if applicable
    tournament_id TEXT,
    strategy_names TEXT[],

    -- Metadata
    metadata JSONB
);

CREATE INDEX IF NOT EXISTS idx_claude_decisions_bundle_time ON claude_agent_decisions(bundle_name, decision_time DESC);
CREATE INDEX IF NOT EXISTS idx_claude_decisions_category ON claude_agent_decisions(category);
CREATE INDEX IF NOT EXISTS idx_claude_decisions_executed ON claude_agent_decisions(bundle_name) WHERE was_executed = TRUE;
CREATE INDEX IF NOT EXISTS idx_claude_decisions_outcome ON claude_agent_decisions(bundle_name) WHERE outcome_measured = TRUE;

-- ============================================================================
-- Claude API Usage Tracking
-- ============================================================================
-- Aggregated API usage for cost monitoring
CREATE TABLE IF NOT EXISTS claude_api_usage (
    id SERIAL PRIMARY KEY,
    bundle_name TEXT NOT NULL,
    period_start TIMESTAMPTZ NOT NULL,
    period_end TIMESTAMPTZ NOT NULL,

    -- Usage by model
    opus_calls INTEGER DEFAULT 0,
    opus_tokens INTEGER DEFAULT 0,
    opus_cost_usd DECIMAL(10, 6) DEFAULT 0,

    sonnet_calls INTEGER DEFAULT 0,
    sonnet_tokens INTEGER DEFAULT 0,
    sonnet_cost_usd DECIMAL(10, 6) DEFAULT 0,

    -- Totals
    total_calls INTEGER DEFAULT 0,
    total_tokens INTEGER DEFAULT 0,
    total_cost_usd DECIMAL(10, 6) DEFAULT 0,

    -- Metadata
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_claude_usage_bundle_period ON claude_api_usage(bundle_name, period_start, period_end);
CREATE INDEX IF NOT EXISTS idx_claude_usage_period ON claude_api_usage(period_start, period_end);

-- ============================================================================
-- Claude Decision Outcomes
-- ============================================================================
-- Links decisions to their measurable outcomes for learning
CREATE TABLE IF NOT EXISTS claude_decision_outcomes (
    id SERIAL PRIMARY KEY,
    decision_id INTEGER NOT NULL REFERENCES claude_agent_decisions(id) ON DELETE CASCADE,
    outcome_time TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- Outcome type
    outcome_type TEXT NOT NULL CHECK (outcome_type IN (
        'tournament_result',
        'performance_change',
        'promotion_result',
        'parameter_effectiveness',
        'strategy_performance'
    )),

    -- Outcome metrics
    success BOOLEAN NOT NULL,
    performance_delta JSONB,  -- Before/after metrics

    -- Specific metrics
    sharpe_before DECIMAL(10, 4),
    sharpe_after DECIMAL(10, 4),
    rank_before INTEGER,
    rank_after INTEGER,

    -- Analysis
    outcome_notes TEXT,
    lessons_learned TEXT,

    -- Metadata
    metadata JSONB
);

CREATE INDEX IF NOT EXISTS idx_decision_outcomes_decision ON claude_decision_outcomes(decision_id);
CREATE INDEX IF NOT EXISTS idx_decision_outcomes_type ON claude_decision_outcomes(outcome_type);
CREATE INDEX IF NOT EXISTS idx_decision_outcomes_success ON claude_decision_outcomes(success);

-- ============================================================================
-- Bundle Agent State
-- ============================================================================
-- Lightweight state tracking for BundleClaudeAgent instances
CREATE TABLE IF NOT EXISTS bundle_agent_state (
    bundle_name TEXT PRIMARY KEY,  -- e.g., "agent_01"

    -- Bundle metadata
    specialization TEXT NOT NULL,  -- e.g., "value-based", "sentiment"
    strategy_names TEXT[] NOT NULL,  -- Available strategies in bundle

    -- Current configuration
    active_strategies TEXT[],  -- Currently active strategies
    current_parameters JSONB,  -- Current parameter settings

    -- Performance tracking
    last_tournament_rank INTEGER,
    last_tournament_sharpe DECIMAL(10, 4),
    lifetime_decisions INTEGER DEFAULT 0,
    successful_decisions INTEGER DEFAULT 0,

    -- Cost tracking
    lifetime_api_cost_usd DECIMAL(10, 6) DEFAULT 0,

    -- State
    is_active BOOLEAN DEFAULT TRUE,
    last_decision_time TIMESTAMPTZ,

    -- Timestamps
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_bundle_state_active ON bundle_agent_state(bundle_name) WHERE is_active = TRUE;
CREATE INDEX IF NOT EXISTS idx_bundle_state_specialization ON bundle_agent_state(specialization);

-- ============================================================================
-- Update Trigger
-- ============================================================================
CREATE TRIGGER update_bundle_agent_state_updated_at
    BEFORE UPDATE ON bundle_agent_state
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- ============================================================================
-- Migration Complete
-- ============================================================================
