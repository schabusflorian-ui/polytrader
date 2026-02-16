-- Add idempotency_keys table for duplicate order prevention
-- This table is CRITICAL for production safety - prevents duplicate orders
-- when the trading loop restarts or retries failed requests.

CREATE TABLE IF NOT EXISTS idempotency_keys (
    key VARCHAR(255) PRIMARY KEY,
    request_hash VARCHAR(255) NOT NULL,
    result TEXT,  -- JSON serialized result
    status VARCHAR(50) NOT NULL DEFAULT 'pending',
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);

-- Index for cleanup of expired records
CREATE INDEX IF NOT EXISTS idx_idempotency_keys_expires_at ON idempotency_keys(expires_at);

-- Index for status queries
CREATE INDEX IF NOT EXISTS idx_idempotency_keys_status ON idempotency_keys(status);

-- Comment explaining the table
COMMENT ON TABLE idempotency_keys IS 'Idempotency keys for duplicate request prevention. Keys expire after TTL.';
