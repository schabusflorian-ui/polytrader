-- Migration: Add strategy tracking to orders, positions, and trades
-- Purpose: Enable risk attribution and multi-strategy budgeting
-- Date: 2026-01-21

-- Add strategy_id to orders table
ALTER TABLE orders
ADD COLUMN strategy_id VARCHAR(255);

CREATE INDEX idx_orders_strategy_id ON orders(strategy_id);

-- Add strategy_id to positions table
ALTER TABLE positions
ADD COLUMN strategy_id VARCHAR(255);

CREATE INDEX idx_positions_strategy_id ON positions(strategy_id);

-- Add strategy_id to trades table
ALTER TABLE trades
ADD COLUMN strategy_id VARCHAR(255);

CREATE INDEX idx_trades_strategy_id ON trades(strategy_id);

-- Update existing records to have NULL strategy_id (will be populated by application logic)
-- No data update needed - new column defaults to NULL which is acceptable
