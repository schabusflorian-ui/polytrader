-- Add trade_side column to fresh_wallet_alerts
-- Stores the actual on-chain trade side (BUY/SELL) so downstream signal
-- converter uses real direction instead of guessing from price.
-- Nullable: existing alerts don't have this data.

ALTER TABLE fresh_wallet_alerts ADD COLUMN IF NOT EXISTS trade_side VARCHAR(4);
