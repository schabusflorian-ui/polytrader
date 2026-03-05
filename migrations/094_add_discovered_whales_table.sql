-- Migration 094: Add discovered_whales table for whale persistence
--
-- Problem: add_discovered_whale() stores wallets in-memory only.
-- All dynamically discovered whales (from leaderboard, API, detector)
-- are lost on every Railway redeploy/restart.
--
-- Fix: persist discovered whales to this table. On startup,
-- load rows back into the CuratedWhaleManager in-memory cache.

CREATE TABLE IF NOT EXISTS discovered_whales (
    address VARCHAR(42) PRIMARY KEY,
    name VARCHAR(255),
    source VARCHAR(50) NOT NULL DEFAULT 'unknown',
    estimated_volume FLOAT,
    metadata JSONB,
    discovered_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_discovered_whales_source ON discovered_whales (source);
CREATE INDEX IF NOT EXISTS idx_discovered_whales_discovered_at ON discovered_whales (discovered_at DESC);
