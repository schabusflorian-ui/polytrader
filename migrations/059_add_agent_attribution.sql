-- Migration 052: Add agent attribution columns
-- Enables agent-level performance tracking and governance

-- Add agent_name to signals table (for future tracking)
ALTER TABLE signals ADD COLUMN IF NOT EXISTS agent_name TEXT;
CREATE INDEX IF NOT EXISTS idx_signals_agent ON signals(agent_name);

COMMENT ON COLUMN signals.agent_name IS 'Agent bundle name (e.g., agent_01, agent_06) for performance tracking';

-- Add agent_name to orders table
ALTER TABLE orders ADD COLUMN IF NOT EXISTS agent_name TEXT;
CREATE INDEX IF NOT EXISTS idx_orders_agent ON orders(agent_name);

COMMENT ON COLUMN orders.agent_name IS 'Agent bundle name for order attribution and performance tracking';

-- Add agent_name to positions table
ALTER TABLE positions ADD COLUMN IF NOT EXISTS agent_name TEXT;
CREATE INDEX IF NOT EXISTS idx_positions_agent ON positions(agent_name);

COMMENT ON COLUMN positions.agent_name IS 'Agent bundle name for position attribution and P&L tracking';

-- Migration complete
-- Agent attribution now enabled for signals, orders, and positions
