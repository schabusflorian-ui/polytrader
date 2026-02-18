-- Migration: Add strategy tracking to orders, positions, and trades
-- Purpose: Enable risk attribution and multi-strategy budgeting
-- Date: 2026-01-21

-- Add strategy_id to orders table (idempotent)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name = 'orders' AND column_name = 'strategy_id') THEN
        ALTER TABLE orders ADD COLUMN strategy_id VARCHAR(255);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_orders_strategy_id ON orders(strategy_id);

-- Add strategy_id to positions table (idempotent)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name = 'positions' AND column_name = 'strategy_id') THEN
        ALTER TABLE positions ADD COLUMN strategy_id VARCHAR(255);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_positions_strategy_id ON positions(strategy_id);

-- Add strategy_id to trades table (idempotent)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name = 'trades' AND column_name = 'strategy_id') THEN
        ALTER TABLE trades ADD COLUMN strategy_id VARCHAR(255);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_trades_strategy_id ON trades(strategy_id);

-- Update existing records to have NULL strategy_id (will be populated by application logic)
-- No data update needed - new column defaults to NULL which is acceptable
