-- Migration: Add symbol column to ohlcv_bars
-- Purpose: OHLCVBarModel expects symbol (legacy). Bootstrap/create omitted it so SELECT/INSERT fail.
-- Add nullable column so ORM and DB match. Polymarket uses market_id/outcome_id. Symbol remains optional.
-- Date: 2026-02-06

ALTER TABLE ohlcv_bars ADD COLUMN IF NOT EXISTS symbol VARCHAR(255) NULL;

COMMENT ON COLUMN ohlcv_bars.symbol IS 'Legacy: for traditional trading; Polymarket uses market_id/outcome_id';
