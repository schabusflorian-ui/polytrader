-- Migration 075: Add orderbook_skip_list table
-- Persists (market_id, clob_token_id) pairs that return CLOB 404 so the collector
-- skips them across restarts and reduces failed requests.

CREATE TABLE IF NOT EXISTS orderbook_skip_list (
    market_id VARCHAR(255) NOT NULL,
    clob_token_id VARCHAR(512) NOT NULL,
    reason VARCHAR(64) NOT NULL DEFAULT 'orderbook_404',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (market_id, clob_token_id)
);

CREATE INDEX IF NOT EXISTS idx_orderbook_skip_list_market_id ON orderbook_skip_list(market_id);
