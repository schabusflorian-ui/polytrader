-- Fix numeric overflow on fresh_wallet_alerts.position_pct_of_liquidity
-- Column was DECIMAL(5,4) (max 9.9999). Position % of liquidity can exceed 10%.
-- Widen to DECIMAL(10,4) so values up to 999999.9999 are valid.

ALTER TABLE fresh_wallet_alerts
    ALTER COLUMN "position_pct_of_liquidity" TYPE DECIMAL(10, 4);
