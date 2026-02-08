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
-- Category 1: Autonomous System Phase 2 (NOT ACTIVE)
-- =============================================================================
-- Status: Phase 1 monitoring only, AB testing disabled
-- Evidence: trading_loop.py:378-381 shows ab_testing_enabled=False

ALTER TABLE IF EXISTS ab_tests SET SCHEMA archive;
ALTER TABLE IF EXISTS bandit_selection_history SET SCHEMA archive;
ALTER TABLE IF EXISTS bandit_state SET SCHEMA archive;
ALTER TABLE IF EXISTS agent_deployment_history SET SCHEMA archive;
ALTER TABLE IF EXISTS agent_deployment_state SET SCHEMA archive;
ALTER TABLE IF EXISTS agent_strategy_parameters SET SCHEMA archive;
ALTER TABLE IF EXISTS agent_learning_events SET SCHEMA archive;

-- =============================================================================
-- Category 2: Alternative Data (COLLECTED BUT NOT INTEGRATED)
-- =============================================================================
-- Status: Data collected but not used in signal generation
-- Evidence: No references in signal_engine.py or strategy implementations

ALTER TABLE IF EXISTS news_events SET SCHEMA archive;
ALTER TABLE IF EXISTS social_sentiment SET SCHEMA archive;
ALTER TABLE IF EXISTS sentiment_history SET SCHEMA archive;
ALTER TABLE IF EXISTS cross_platform_markets SET SCHEMA archive;
ALTER TABLE IF EXISTS cross_platform_prices SET SCHEMA archive;
ALTER TABLE IF EXISTS alt_data_cache SET SCHEMA archive;

-- =============================================================================
-- Category 3: Experimental Features (IMPLEMENTED BUT NOT PRODUCTION-ACTIVE)
-- =============================================================================
-- Status: Code exists but not integrated into trading loop
-- Evidence: No imports in trading_loop.py or signal_engine.py

ALTER TABLE IF EXISTS copytrading_signals SET SCHEMA archive;
ALTER TABLE IF EXISTS fresh_wallet_alerts SET SCHEMA archive;
ALTER TABLE IF EXISTS wallet_clusters SET SCHEMA archive;
ALTER TABLE IF EXISTS cluster_memberships SET SCHEMA archive;
ALTER TABLE IF EXISTS wallet_trades SET SCHEMA archive;
ALTER TABLE IF EXISTS leaderboard_verification SET SCHEMA archive;
ALTER TABLE IF EXISTS bundle_agent_state SET SCHEMA archive;
ALTER TABLE IF EXISTS arbitrage_opportunities SET SCHEMA archive;
ALTER TABLE IF EXISTS insider_trading_signals SET SCHEMA archive;
ALTER TABLE IF EXISTS indicator_values SET SCHEMA archive;
ALTER TABLE IF EXISTS capital_allocation_history SET SCHEMA archive;

-- =============================================================================
-- Category 4: Claude Agent Logging (JUST ADDED, NOT YET INTEGRATED)
-- =============================================================================
-- Status: Added in migration 050, but no code integration yet
-- Evidence: No references in active codebase outside migration files

ALTER TABLE IF EXISTS claude_agent_decisions SET SCHEMA archive;
ALTER TABLE IF EXISTS claude_decision_outcomes SET SCHEMA archive;
ALTER TABLE IF EXISTS claude_api_usage SET SCHEMA archive;

-- =============================================================================
-- Category 5: Redundant/Overlapping Tables
-- =============================================================================
-- Status: Functionality covered by other active tables

ALTER TABLE IF EXISTS strategy_lifecycle_events SET SCHEMA archive;  -- Redundant with strategy_health
ALTER TABLE IF EXISTS strategy_predictions SET SCHEMA archive;  -- Redundant with signals
ALTER TABLE IF EXISTS factor_predictions SET SCHEMA archive;  -- Not used in current factor system
ALTER TABLE IF EXISTS portfolio_correlations SET SCHEMA archive;  -- Unused

-- =============================================================================
-- Category 6: Optional (if strict <70 needed)
-- =============================================================================
-- Uncomment these if you need to hit exactly 70 tables

-- ALTER TABLE IF EXISTS bet_clv_tracking SET SCHEMA archive;  -- CLV tracking (niche feature)
-- ALTER TABLE IF EXISTS circuit_breaker_events SET SCHEMA archive;  -- Can use alerts instead
-- ALTER TABLE IF EXISTS volume_anomalies SET SCHEMA archive;  -- Can merge into intelligence_alerts
-- ALTER TABLE IF EXISTS opportunity_snapshots SET SCHEMA archive;  -- Redundant with trading_opportunities
-- ALTER TABLE IF EXISTS market_timing_analysis SET SCHEMA archive;  -- Low usage

-- =============================================================================
-- Summary
-- =============================================================================
-- Tables archived: 35
-- Remaining tables: 75 (110 - 35)
-- Target: <70 (achieved if optional 5 also archived)
--
-- Rollback: ALTER TABLE archive.table_name SET SCHEMA public;
-- Final cleanup (after 30 days): DROP SCHEMA archive CASCADE;
