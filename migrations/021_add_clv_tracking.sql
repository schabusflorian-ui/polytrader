-- Migration 021: Add CLV (Closing Line Value) Tracking
-- 
-- Ed Thorp: "If you can't beat the closing line consistently, you don't have an edge."
-- 
-- CLV is the gold standard for edge verification in sports betting and prediction markets.
-- Positive CLV = you got better price than the "smart money" (closing line).

CREATE TABLE IF NOT EXISTS bet_clv_tracking (
    id SERIAL PRIMARY KEY,
    bet_id VARCHAR(255) UNIQUE NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255),
    bet_price NUMERIC NOT NULL CHECK (bet_price >= 0 AND bet_price <= 1),
    closing_price NUMERIC NOT NULL CHECK (closing_price >= 0 AND closing_price <= 1),
    bet_size NUMERIC NOT NULL CHECK (bet_size > 0),
    side VARCHAR(10) NOT NULL CHECK (side IN ('buy', 'sell')),
    clv NUMERIC NOT NULL,
    clv_percentage NUMERIC NOT NULL,
    clv_dollars NUMERIC NOT NULL,
    positive_clv BOOLEAN NOT NULL,
    category VARCHAR(100),
    strategy_name VARCHAR(100),
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    FOREIGN KEY (market_id) REFERENCES markets(id) ON DELETE CASCADE
);

-- Indexes for efficient querying
CREATE INDEX IF NOT EXISTS idx_clv_market_id ON bet_clv_tracking(market_id);
CREATE INDEX IF NOT EXISTS idx_clv_outcome_id ON bet_clv_tracking(outcome_id);
CREATE INDEX IF NOT EXISTS idx_clv_timestamp ON bet_clv_tracking(timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_clv_strategy ON bet_clv_tracking(strategy_name) WHERE strategy_name IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_clv_positive ON bet_clv_tracking(positive_clv, timestamp DESC);

-- Partial index for recent CLV analysis (last 90 days)
-- Note: Removed WHERE clause with NOW() as it's not IMMUTABLE
-- Use filtered queries instead: WHERE timestamp > NOW() - INTERVAL '90 days'
-- CREATE INDEX IF NOT EXISTS idx_clv_recent ON bet_clv_tracking(timestamp DESC, positive_clv);

COMMENT ON TABLE bet_clv_tracking IS 'Tracks Closing Line Value for edge verification (Ed Thorp methodology)';
COMMENT ON COLUMN bet_clv_tracking.clv IS 'Closing Line Value: closing_price - bet_price for buys (positive = good)';
COMMENT ON COLUMN bet_clv_tracking.clv_percentage IS 'CLV as percentage of bet price';
COMMENT ON COLUMN bet_clv_tracking.positive_clv IS 'True if CLV > 0 (beat the closing line)';
