-- Migration 052: Archive unused and experimental tables
-- Phase 3.2: Database Schema Cleanup
--
-- Current: 110 tables
-- Target: 70-75 tables
-- Method: Move to archive schema (reversible)
--
-- Tables can be restored with: ALTER TABLE archive.table_name SET SCHEMA public;

-- Create archive schema
CREATE SCHEMA IF NOT EXISTS archive;

-- =============================================================================
-- Experimental Features (NOT INTEGRATED INTO PRODUCTION)
-- =============================================================================
-- Status: Code exists but NOT integrated into trading loop or signal engine
-- Safe to archive: No production dependencies found

-- 1. Copy-trading signals (not in signal pipeline)
ALTER TABLE IF EXISTS copytrading_signals SET SCHEMA archive;

-- 2. Fresh wallet detection (diagnostic scripts only)
ALTER TABLE IF EXISTS fresh_wallet_alerts SET SCHEMA archive;

-- 3. Wallet clustering (incomplete implementation)
ALTER TABLE IF EXISTS wallet_clusters SET SCHEMA archive;
ALTER TABLE IF EXISTS cluster_memberships SET SCHEMA archive;

-- 4. Wallet trades (redundant with trader_market_activity)
ALTER TABLE IF EXISTS wallet_trades SET SCHEMA archive;

-- 5. Bundle agent state (test-only)
ALTER TABLE IF EXISTS bundle_agent_state SET SCHEMA archive;

-- 6. Technical indicators (unused)
ALTER TABLE IF EXISTS indicator_values SET SCHEMA archive;

-- 7. Capital allocation history (redundant with positions/trades)
ALTER TABLE IF EXISTS capital_allocation_history SET SCHEMA archive;

-- 8. Opportunity snapshots (redundant with trading_opportunities)
ALTER TABLE IF EXISTS opportunity_snapshots SET SCHEMA archive;

-- 9. Insider trading signals (redundant with insider_alerts)
ALTER TABLE IF EXISTS insider_trading_signals SET SCHEMA archive;

-- 10. Arbitrage opportunities (redundant with unified_signals)
ALTER TABLE IF EXISTS arbitrage_opportunities SET SCHEMA archive;

-- =============================================================================
-- Summary
-- =============================================================================
-- Tables archived: 11
-- Remaining tables: 99 (110 - 11)
--
-- KEPT (per user request):
-- - Autonomous Phase 2 tables (7): ab_tests, bandit_*, agent_* (being built)
-- - Alternative data tables (6): news_events, social_sentiment, cross_platform_* (to be wired up)
-- - Questionable tables (4): leaderboard_verification, claude_agent_*, claude_api_usage
-- - Optional tables (5): bet_clv_tracking, circuit_breaker_events, volume_anomalies, market_timing_analysis, strategy_lifecycle_events
--
-- Rollback: ALTER TABLE archive.table_name SET SCHEMA public;
-- Final cleanup (after 30 days): DROP SCHEMA archive CASCADE;
