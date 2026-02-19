-- Migration: Add index for keyset pagination on markets table
-- Purpose: Optimize market discovery by replacing slow OFFSET pagination with keyset pagination
-- Performance: Reduces market ID loading from 200-300s to <30s on 61k+ markets

-- Index supports: WHERE status = ? AND id > ? ORDER BY id LIMIT ?
-- This enables efficient cursor-based pagination without scanning/skipping rows
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_markets_status_id
ON markets(status, id);

COMMENT ON INDEX idx_markets_status_id IS
'Supports keyset pagination for market discovery - replaces slow OFFSET queries. Query pattern: WHERE status = :status AND id > :last_id ORDER BY id LIMIT :batch_size';
