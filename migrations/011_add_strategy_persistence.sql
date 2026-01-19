-- Migration: Add strategy framework persistence tables
-- Description: Adds tables for strategy performance, health, results, and execution history
-- Date: 2024-01-16
-- 
-- These tables enable:
-- - Strategy performance tracking across restarts
-- - Health monitoring with circuit breakers
-- - Audit trail of strategy decisions
-- - Execution history for analysis
--
-- Optimized for:
-- - High-frequency writes (batch operations)
-- - Efficient queries (proper indexes)
-- - Scalability (partitioning ready)

-- ============================================================================
-- STRATEGY PERFORMANCE TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS strategy_performance (
    strategy_name VARCHAR(255) PRIMARY KEY,
    total_signals INTEGER NOT NULL DEFAULT 0,
    total_trades INTEGER NOT NULL DEFAULT 0,
    profitable_trades INTEGER NOT NULL DEFAULT 0,
    total_pnl NUMERIC(20, 8) NOT NULL DEFAULT 0,
    win_rate NUMERIC(5, 4) NOT NULL DEFAULT 0,
    average_pnl NUMERIC(20, 8) NOT NULL DEFAULT 0,
    last_signal_time TIMESTAMP WITH TIME ZONE,
    last_trade_time TIMESTAMP WITH TIME ZONE,
    performance_by_condition JSONB,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_strategy_performance_win_rate 
    ON strategy_performance (win_rate DESC) 
    WHERE total_trades > 0;

CREATE INDEX IF NOT EXISTS idx_strategy_performance_total_pnl 
    ON strategy_performance (total_pnl DESC);

-- ============================================================================
-- STRATEGY HEALTH TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS strategy_health (
    strategy_name VARCHAR(255) PRIMARY KEY,
    status VARCHAR(50) NOT NULL DEFAULT 'healthy',
    total_executions INTEGER NOT NULL DEFAULT 0,
    error_count INTEGER NOT NULL DEFAULT 0,
    success_count INTEGER NOT NULL DEFAULT 0,
    average_latency_ms NUMERIC(10, 2) NOT NULL DEFAULT 0,
    last_error_time TIMESTAMP WITH TIME ZONE,
    last_success_time TIMESTAMP WITH TIME ZONE,
    circuit_breaker_opened_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_strategy_health_status 
    ON strategy_health (status) 
    WHERE status IN ('degraded', 'unhealthy', 'circuit_open');

CREATE INDEX IF NOT EXISTS idx_strategy_health_latency 
    ON strategy_health (average_latency_ms DESC);

-- ============================================================================
-- STRATEGY RESULTS TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS strategy_results (
    id SERIAL PRIMARY KEY,
    strategy_name VARCHAR(255) NOT NULL,
    market_id VARCHAR(255),
    outcome_id VARCHAR(255),
    signals_generated INTEGER NOT NULL DEFAULT 0,
    confidence NUMERIC(5, 4) NOT NULL,
    market_conditions JSONB,
    metadata JSONB,
    execution_latency_ms NUMERIC(10, 2) NOT NULL,
    timestamp TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    
    CONSTRAINT fk_strategy_results_market 
        FOREIGN KEY (market_id) REFERENCES markets(id) ON DELETE CASCADE,
    CONSTRAINT fk_strategy_results_outcome 
        FOREIGN KEY (outcome_id) REFERENCES outcomes(id) ON DELETE CASCADE
);

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_strategy_results_strategy_timestamp 
    ON strategy_results (strategy_name, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_strategy_results_market_timestamp 
    ON strategy_results (market_id, timestamp DESC) 
    WHERE market_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_strategy_results_confidence 
    ON strategy_results (confidence DESC);

-- BRIN index for time-series queries (efficient for sequential writes)
CREATE INDEX IF NOT EXISTS idx_strategy_results_timestamp_brin 
    ON strategy_results USING BRIN (timestamp);

-- GIN index for JSONB queries
CREATE INDEX IF NOT EXISTS idx_strategy_results_conditions_gin 
    ON strategy_results USING GIN (market_conditions) 
    WHERE market_conditions IS NOT NULL;

-- Optimize for high-frequency writes
ALTER TABLE strategy_results SET (fillfactor = 90);

-- ============================================================================
-- STRATEGY EXECUTION HISTORY TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS strategy_executions (
    id SERIAL PRIMARY KEY,
    strategy_name VARCHAR(255) NOT NULL,
    market_id VARCHAR(255),
    outcome_id VARCHAR(255),
    execution_time_ms NUMERIC(10, 2) NOT NULL,
    success BOOLEAN NOT NULL DEFAULT TRUE,
    error_message TEXT,
    error_type VARCHAR(255),
    signals_generated INTEGER NOT NULL DEFAULT 0,
    timestamp TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    
    CONSTRAINT fk_strategy_executions_market 
        FOREIGN KEY (market_id) REFERENCES markets(id) ON DELETE CASCADE,
    CONSTRAINT fk_strategy_executions_outcome 
        FOREIGN KEY (outcome_id) REFERENCES outcomes(id) ON DELETE CASCADE
);

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_strategy_executions_strategy_timestamp 
    ON strategy_executions (strategy_name, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_strategy_executions_success 
    ON strategy_executions (success, timestamp DESC) 
    WHERE success = FALSE;

CREATE INDEX IF NOT EXISTS idx_strategy_executions_market_timestamp 
    ON strategy_executions (market_id, timestamp DESC) 
    WHERE market_id IS NOT NULL;

-- BRIN index for time-series queries
CREATE INDEX IF NOT EXISTS idx_strategy_executions_timestamp_brin 
    ON strategy_executions USING BRIN (timestamp);

-- Optimize for high-frequency writes
ALTER TABLE strategy_executions SET (fillfactor = 90);

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON TABLE strategy_performance IS 'Tracks performance metrics per strategy for meta-strategy selection';
COMMENT ON TABLE strategy_health IS 'Tracks health metrics per strategy with circuit breaker support';
COMMENT ON TABLE strategy_results IS 'Audit trail of strategy execution results and decisions';
COMMENT ON TABLE strategy_executions IS 'Execution history for performance analysis and debugging';

COMMENT ON COLUMN strategy_performance.performance_by_condition IS 'Performance breakdown by market condition (JSONB)';
COMMENT ON COLUMN strategy_health.status IS 'Health status: healthy, degraded, unhealthy, circuit_open';
COMMENT ON COLUMN strategy_results.market_conditions IS 'Market conditions at time of execution (JSONB)';
COMMENT ON COLUMN strategy_results.metadata IS 'Strategy-specific metadata (JSONB)';
