-- Migration 046: Add CHECK constraints to ohlcv_bars for prediction market price bounds
-- Prediction market prices must be in [0, 1] range
-- Also fixes enhanced_edge_calculator circular import (code change, no SQL needed)

-- Add CHECK constraints (idempotent — ignore if already exist)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'ohlcv_bars_open_range'
    ) THEN
        ALTER TABLE ohlcv_bars ADD CONSTRAINT ohlcv_bars_open_range CHECK (open >= 0 AND open <= 1);
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'ohlcv_bars_high_range'
    ) THEN
        ALTER TABLE ohlcv_bars ADD CONSTRAINT ohlcv_bars_high_range CHECK (high >= 0 AND high <= 1);
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'ohlcv_bars_low_range'
    ) THEN
        ALTER TABLE ohlcv_bars ADD CONSTRAINT ohlcv_bars_low_range CHECK (low >= 0 AND low <= 1);
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'ohlcv_bars_close_range'
    ) THEN
        ALTER TABLE ohlcv_bars ADD CONSTRAINT ohlcv_bars_close_range CHECK (close >= 0 AND close <= 1);
    END IF;
END $$;
