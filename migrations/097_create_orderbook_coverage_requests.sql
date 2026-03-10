-- Migration 097: Create orderbook_coverage_requests table
-- Bridges market universe gap between trading loop and orderbook-collection.
-- Trading loop writes markets it wants to trade but lack orderbook data;
-- orderbook-collection reads this table per-cycle and starts tracking them.
-- See G-066, DL-045 in docs/ref/.

CREATE TABLE IF NOT EXISTS orderbook_coverage_requests (
    market_id TEXT PRIMARY KEY REFERENCES markets(id) ON DELETE CASCADE,
    outcome_ids JSONB NOT NULL,
    requested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    source TEXT NOT NULL DEFAULT 'trading_loop'
);

CREATE INDEX IF NOT EXISTS idx_ocr_requested_at ON orderbook_coverage_requests(requested_at);
