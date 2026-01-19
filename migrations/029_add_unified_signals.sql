-- Migration: Add Unified Signals Tables
-- Description: Adds tables for unified signal fusion system
-- Date: 2026-01-19
-- Dependencies: None (new tables)

-- Unified Signals Table
-- Stores rich, multi-source signals with composition tracking and explanations
CREATE TABLE IF NOT EXISTS unified_signals (
    signal_id UUID PRIMARY KEY,
    market_id TEXT NOT NULL,
    outcome_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Core signal
    direction TEXT NOT NULL CHECK (direction IN ('BUY', 'SELL', 'NEUTRAL')),
    strength FLOAT NOT NULL CHECK (strength >= 0 AND strength <= 1),
    confidence FLOAT NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    
    -- Signal composition
    contributing_signals JSONB NOT NULL,  -- Map of source_id → score
    signal_weights JSONB NOT NULL,        -- Map of source_id → weight used
    
    -- Staleness tracking (from critical review)
    signal_age FLOAT,                     -- Seconds since oldest contributing signal
    is_stale BOOLEAN DEFAULT FALSE,
    
    -- Context
    expected_edge FLOAT,                  -- Expected profit as percentage
    risk_score FLOAT CHECK (risk_score >= 0 AND risk_score <= 1),
    time_horizon TEXT CHECK (time_horizon IN ('immediate', 'short_term', 'medium_term')),
    
    -- Explanation
    primary_reason TEXT,                  -- Human-readable main reason
    supporting_reasons TEXT[],            -- Supporting factors
    contrary_signals TEXT[],              -- Opposing indicators
    
    -- Metadata
    signal_quality TEXT CHECK (signal_quality IN ('high', 'medium', 'low')),
    recommended_position_size FLOAT,
    expires_at TIMESTAMPTZ,
    metadata JSONB
);

-- Signal Outcomes Table
-- Tracks actual outcomes of acting on unified signals for performance analysis
CREATE TABLE IF NOT EXISTS signal_outcomes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    signal_id UUID NOT NULL REFERENCES unified_signals(signal_id) ON DELETE CASCADE,
    trade_id UUID,                        -- Link to trade if executed
    executed_at TIMESTAMPTZ,              -- When trade was executed
    closed_at TIMESTAMPTZ,                -- When position was closed
    realized_pnl NUMERIC,                 -- Actual profit/loss
    actual_edge FLOAT,                    -- Realized edge vs expected
    was_profitable BOOLEAN,               -- Simple win/loss flag
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for Performance
-- Market-time index for querying recent signals by market
CREATE INDEX idx_unified_signals_market_time 
    ON unified_signals(market_id, created_at DESC);

-- Quality index for finding high-quality signals
CREATE INDEX idx_unified_signals_quality 
    ON unified_signals(signal_quality, confidence DESC)
    WHERE signal_quality IS NOT NULL;

-- Expiry index for cleanup and filtering expired signals
CREATE INDEX idx_unified_signals_expires 
    ON unified_signals(expires_at) 
    WHERE expires_at IS NOT NULL;

-- Direction index for filtering by signal type
CREATE INDEX idx_unified_signals_direction 
    ON unified_signals(direction, created_at DESC);

-- Signal outcomes index for tracking
CREATE INDEX idx_signal_outcomes_signal 
    ON signal_outcomes(signal_id);

-- Outcomes by execution time for time-series analysis
CREATE INDEX idx_signal_outcomes_executed 
    ON signal_outcomes(executed_at)
    WHERE executed_at IS NOT NULL;

-- Performance tracking index
CREATE INDEX idx_signal_outcomes_profitability 
    ON signal_outcomes(was_profitable, closed_at)
    WHERE closed_at IS NOT NULL;

-- Comments for documentation
COMMENT ON TABLE unified_signals IS 'Unified signals combining multiple sources with rich metadata and explanations';
COMMENT ON TABLE signal_outcomes IS 'Tracks actual outcomes of unified signals for performance analysis';

COMMENT ON COLUMN unified_signals.contributing_signals IS 'JSONB map of source_id to signal score';
COMMENT ON COLUMN unified_signals.signal_weights IS 'JSONB map of source_id to weight used in fusion';
COMMENT ON COLUMN unified_signals.signal_age IS 'Age in seconds of oldest contributing signal';
COMMENT ON COLUMN unified_signals.is_stale IS 'True if any contributing signal exceeds staleness threshold';
COMMENT ON COLUMN unified_signals.expected_edge IS 'Expected profit as decimal (e.g., 0.10 = 10%)';
COMMENT ON COLUMN unified_signals.recommended_position_size IS 'Recommended size as fraction of portfolio';

COMMENT ON COLUMN signal_outcomes.actual_edge IS 'Realized edge: (exit_price - entry_price) / entry_price';

-- Grant permissions (if using role-based access)
-- GRANT SELECT, INSERT ON unified_signals TO polytrader_app;
-- GRANT SELECT, INSERT, UPDATE ON signal_outcomes TO polytrader_app;

-- Verification Query
-- SELECT 
--     COUNT(*) as total_signals,
--     COUNT(DISTINCT market_id) as unique_markets,
--     AVG(confidence) as avg_confidence,
--     signal_quality,
--     COUNT(*) 
-- FROM unified_signals 
-- GROUP BY signal_quality;
