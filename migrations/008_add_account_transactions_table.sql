-- Migration: Add account_transactions table for audit trail
-- Date: 2024-01-20
-- Description: Creates transaction history table for complete audit trail of account changes

CREATE TABLE IF NOT EXISTS account_transactions (
    id SERIAL PRIMARY KEY,
    account_id VARCHAR(255) NOT NULL,
    transaction_type VARCHAR(50) NOT NULL, -- 'TRADE', 'RESOLUTION', 'DEPOSIT', 'WITHDRAWAL', 'EQUITY_UPDATE'
    amount NUMERIC(20, 8) NOT NULL,
    balance_before NUMERIC(20, 8) NOT NULL,
    balance_after NUMERIC(20, 8) NOT NULL,
    equity_before NUMERIC(20, 8),
    equity_after NUMERIC(20, 8),
    reference_id VARCHAR(255), -- order_id, trade_id, market_id
    description TEXT,
    metadata JSONB,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_account_transactions_account_id ON account_transactions(account_id);
CREATE INDEX IF NOT EXISTS idx_account_transactions_created_at ON account_transactions(created_at);
CREATE INDEX IF NOT EXISTS idx_account_transactions_account_created ON account_transactions(account_id, created_at);
CREATE INDEX IF NOT EXISTS idx_account_transactions_type ON account_transactions(transaction_type);
CREATE INDEX IF NOT EXISTS idx_account_transactions_reference ON account_transactions(reference_id);

COMMENT ON TABLE account_transactions IS 'Complete audit trail of all account balance and equity changes';
COMMENT ON COLUMN account_transactions.transaction_type IS 'Type of transaction: TRADE, RESOLUTION, DEPOSIT, WITHDRAWAL, EQUITY_UPDATE';
COMMENT ON COLUMN account_transactions.reference_id IS 'Reference to source: order_id, trade_id, market_id, etc.';
