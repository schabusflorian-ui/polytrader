-- Migration: Fix deployment schema mismatches
-- Purpose: Align database schema with ORM models for Railway deployment.
--   1. Add api_last_updated to trader_profiles (referenced by many queries but missing from schema)
--   2. Fix orderbook_snapshots columns: bootstrap created best_bid/best_ask/mid_price
--      but ORM expects best_bid_price/best_bid_size/best_ask_price/best_ask_size/midpoint
-- Date: 2026-02-06

-- ============================================================================
-- 1. Add api_last_updated to trader_profiles
-- ============================================================================
ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS api_last_updated TIMESTAMP DEFAULT NOW();
CREATE INDEX IF NOT EXISTS idx_trader_profiles_api_last_updated ON trader_profiles(api_last_updated);

-- ============================================================================
-- 2. Fix orderbook_snapshots columns if created by bootstrap with wrong names
-- ============================================================================

-- Add correct columns that ORM expects (IF NOT EXISTS for idempotency)
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS best_bid_price NUMERIC(5,4);
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS best_bid_size NUMERIC(20,8);
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS best_ask_price NUMERIC(5,4);
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS best_ask_size NUMERIC(20,8);
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS midpoint NUMERIC(5,4);

-- If bootstrap columns exist (best_bid, best_ask, mid_price), migrate data and drop them
DO $$
BEGIN
    -- Migrate best_bid -> best_bid_price
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_name = 'orderbook_snapshots' AND column_name = 'best_bid') THEN
        UPDATE orderbook_snapshots SET best_bid_price = best_bid WHERE best_bid_price IS NULL AND best_bid IS NOT NULL;
        ALTER TABLE orderbook_snapshots DROP COLUMN best_bid;
    END IF;

    -- Migrate best_ask -> best_ask_price
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_name = 'orderbook_snapshots' AND column_name = 'best_ask') THEN
        UPDATE orderbook_snapshots SET best_ask_price = best_ask WHERE best_ask_price IS NULL AND best_ask IS NOT NULL;
        ALTER TABLE orderbook_snapshots DROP COLUMN best_ask;
    END IF;

    -- Migrate mid_price -> midpoint
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_name = 'orderbook_snapshots' AND column_name = 'mid_price') THEN
        UPDATE orderbook_snapshots SET midpoint = mid_price WHERE midpoint IS NULL AND mid_price IS NOT NULL;
        ALTER TABLE orderbook_snapshots DROP COLUMN mid_price;
    END IF;
END $$;

-- Ensure spread column exists (both bootstrap and migration define it)
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS spread NUMERIC(5,4);

-- Ensure bids/asks JSONB columns exist
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS bids JSONB;
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS asks JSONB;
