-- Migration: Add alerts table for in-app alerting
-- Description: Stores alerts from Prometheus and system events
-- Date: 2024-01-16

CREATE TABLE IF NOT EXISTS alerts (
    id SERIAL PRIMARY KEY,
    severity VARCHAR(20) NOT NULL CHECK (severity IN ('critical', 'warning', 'info')),
    title VARCHAR(255) NOT NULL,
    message TEXT NOT NULL,
    strategy_name VARCHAR(255),
    component VARCHAR(100),
    alert_rule VARCHAR(255),
    metadata JSONB,
    acknowledged BOOLEAN NOT NULL DEFAULT FALSE,
    acknowledged_at TIMESTAMP WITH TIME ZONE,
    resolved BOOLEAN NOT NULL DEFAULT FALSE,
    resolved_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_alerts_severity ON alerts (severity) WHERE NOT resolved;
CREATE INDEX IF NOT EXISTS idx_alerts_strategy ON alerts (strategy_name) WHERE NOT resolved;
CREATE INDEX IF NOT EXISTS idx_alerts_component ON alerts (component) WHERE NOT resolved;
CREATE INDEX IF NOT EXISTS idx_alerts_created ON alerts (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_alerts_active ON alerts (resolved, acknowledged, created_at DESC) WHERE NOT resolved;
