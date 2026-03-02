-- Add execution telemetry columns to trades and orders tables.
-- Persists slippage measurements and fill timing that were previously in-memory only.

-- Slippage data on trades
ALTER TABLE trades ADD COLUMN IF NOT EXISTS expected_price NUMERIC(20, 8);
ALTER TABLE trades ADD COLUMN IF NOT EXISTS slippage_bps FLOAT;

-- Fill timing on orders (created_at already exists as submission time)
ALTER TABLE orders ADD COLUMN IF NOT EXISTS filled_at TIMESTAMPTZ;
