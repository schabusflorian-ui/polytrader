-- Migration tracking table
-- This allows us to track which migrations have been applied

CREATE TABLE IF NOT EXISTS schema_migrations (
    version VARCHAR(255) PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TIMESTAMP NOT NULL DEFAULT NOW()
);

-- Create index for faster lookups
CREATE INDEX IF NOT EXISTS idx_schema_migrations_applied_at 
ON schema_migrations(applied_at DESC);

-- Add comment
COMMENT ON TABLE schema_migrations IS 'Tracks applied database migrations';
