-- Migration 057: Add recalibration history tracking
-- Created: 2026-02-09
-- Purpose: Track factor weight changes and recalibration events for audit trail

-- ============================================================================
-- Table: factor_weight_history
-- Purpose: Track evolution of factor weights over time for Bill Benter-style recalibration
-- ============================================================================

CREATE TABLE factor_weight_history (
    id SERIAL PRIMARY KEY,
    factor_name TEXT NOT NULL,
    weight NUMERIC(10,6) NOT NULL,
    version INTEGER NOT NULL,
    category TEXT,  -- NULL for global weights, specific category for category-specific weights
    optimization_run_id UUID,  -- Groups weight changes from same optimization run
    reason TEXT,  -- ic_improvement, daily_recalib, category_adjustment, manual, etc.
    metadata JSONB,  -- Flexible storage for optimization metrics, IC values, etc.
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

-- Indexes for efficient queries
CREATE INDEX idx_factor_weight_time ON factor_weight_history(factor_name, created_at DESC);
CREATE INDEX idx_factor_category ON factor_weight_history(category, created_at DESC) WHERE category IS NOT NULL;
CREATE INDEX idx_factor_version ON factor_weight_history(factor_name, version DESC);
CREATE INDEX idx_optimization_run ON factor_weight_history(optimization_run_id) WHERE optimization_run_id IS NOT NULL;

COMMENT ON TABLE factor_weight_history IS 'Historical record of factor weight changes from recalibration';
COMMENT ON COLUMN factor_weight_history.factor_name IS 'Name of the factor/strategy being weighted';
COMMENT ON COLUMN factor_weight_history.weight IS 'Weight value (typically 0-1, can be negative for short)';
COMMENT ON COLUMN factor_weight_history.version IS 'Monotonically increasing version number for tracking';
COMMENT ON COLUMN factor_weight_history.category IS 'Market category if category-specific weight, NULL for global';
COMMENT ON COLUMN factor_weight_history.optimization_run_id IS 'UUID linking weights changed in same optimization run';
COMMENT ON COLUMN factor_weight_history.reason IS 'Why weight was changed';
COMMENT ON COLUMN factor_weight_history.metadata IS 'Additional context (IC values, performance metrics, etc.)';

-- ============================================================================
-- Table: recalibration_events
-- Purpose: Track when and why recalibration runs occurred
-- ============================================================================

CREATE TABLE recalibration_events (
    id SERIAL PRIMARY KEY,
    event_type TEXT NOT NULL,  -- ic_check, weight_update, retirement, category_adjustment, etc.
    details JSONB,  -- Event-specific data (factors checked, IC values, etc.)
    changes_made JSONB,  -- What changed (e.g., {factor_name: {old_weight, new_weight}})
    timestamp TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    success BOOLEAN NOT NULL DEFAULT TRUE,
    error_message TEXT,  -- If success=false, what went wrong
    metadata JSONB  -- Additional context
);

-- Indexes for efficient queries
CREATE INDEX idx_recal_time ON recalibration_events(timestamp DESC);
CREATE INDEX idx_recal_type_time ON recalibration_events(event_type, timestamp DESC);
CREATE INDEX idx_recal_success ON recalibration_events(success, timestamp DESC);

COMMENT ON TABLE recalibration_events IS 'Audit trail of recalibration system activity';
COMMENT ON COLUMN recalibration_events.event_type IS 'Type of event (ic_check, weight_update, retirement, etc.)';
COMMENT ON COLUMN recalibration_events.details IS 'Event-specific details (factors analyzed, thresholds, etc.)';
COMMENT ON COLUMN recalibration_events.changes_made IS 'What changed as result of this event (weight updates, retirements)';
COMMENT ON COLUMN recalibration_events.success IS 'Whether event completed successfully';
COMMENT ON COLUMN recalibration_events.error_message IS 'Error details if success=false';

-- ============================================================================
-- Verification queries (for testing)
-- ============================================================================

-- After daily recalibration, verify weights are persisted:
-- SELECT factor_name, weight, version, reason, created_at
-- FROM factor_weight_history
-- WHERE created_at > NOW() - INTERVAL '1 day'
-- ORDER BY created_at DESC;

-- Track weight evolution over time:
-- SELECT
--     factor_name,
--     DATE(created_at) as date,
--     AVG(weight) as avg_weight
-- FROM factor_weight_history
-- WHERE created_at > NOW() - INTERVAL '30 days'
-- GROUP BY factor_name, DATE(created_at)
-- ORDER BY factor_name, date;

-- Verify recalibration events are logged:
-- SELECT event_type, success, timestamp
-- FROM recalibration_events
-- WHERE timestamp > NOW() - INTERVAL '1 day'
-- ORDER BY timestamp DESC;

-- Count events by type:
-- SELECT
--     event_type,
--     COUNT(*) as total_events,
--     SUM(CASE WHEN success THEN 1 ELSE 0 END) as successful,
--     SUM(CASE WHEN NOT success THEN 1 ELSE 0 END) as failed
-- FROM recalibration_events
-- WHERE timestamp > NOW() - INTERVAL '7 days'
-- GROUP BY event_type;
