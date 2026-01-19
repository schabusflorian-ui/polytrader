-- Migration: Add accounts table for bankroll management
-- Date: 2024-01-20
-- Description: Creates accounts table to track account equity, cash, and P&L

CREATE TABLE IF NOT EXISTS accounts (
    account_id VARCHAR(255) PRIMARY KEY,
    equity NUMERIC(20, 8) NOT NULL DEFAULT 0,
    cash NUMERIC(20, 8) NOT NULL DEFAULT 0,
    margin_used NUMERIC(20, 8) NOT NULL DEFAULT 0,
    margin_available NUMERIC(20, 8) NOT NULL DEFAULT 0,
    unrealized_pnl NUMERIC(20, 8) NOT NULL DEFAULT 0,
    realized_pnl NUMERIC(20, 8) NOT NULL DEFAULT 0,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_accounts_updated_at ON accounts(updated_at);

-- Insert default account if it doesn't exist
INSERT INTO accounts (account_id, equity, cash)
VALUES ('default', 10000, 10000)
ON CONFLICT (account_id) DO NOTHING;
