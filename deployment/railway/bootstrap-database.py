#!/usr/bin/env python3
"""
Bootstrap database schema for Railway deployment.

This creates all essential tables in the correct order, handling dependencies.
Run this INSTEAD of run-migrations.py for fresh Railway deployments.

Usage:
    railway run python deployment/railway/bootstrap-database.py
"""

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / 'src'))

# Advisory lock ID for bootstrap (arbitrary but unique to this operation)
# Using a fixed ID ensures all services compete for the same lock
BOOTSTRAP_LOCK_ID = 8675309  # Unique ID for polytrader bootstrap lock



# Schema repair SQL — runs EVERY startup to fix missing columns.
# All statements are idempotent (safe to re-run).
# This fixes the problem where CREATE TABLE IF NOT EXISTS doesn't add columns
# that were added to the schema AFTER the initial bootstrap.
# Each statement on its own line, NO SQL comments (-- comments break the semicolon splitter).
SCHEMA_REPAIR_SQL = [
    "ALTER TABLE ohlcv_bars ADD COLUMN IF NOT EXISTS symbol VARCHAR(255) NULL",
    "ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS api_last_updated TIMESTAMPTZ DEFAULT NOW()",
    "CREATE INDEX IF NOT EXISTS idx_trader_profiles_api_last_updated ON trader_profiles(api_last_updated)",
    "UPDATE trader_profiles SET api_last_updated = COALESCE(updated_at, created_at, NOW()) WHERE api_last_updated IS NULL",
    "ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS best_bid_price NUMERIC(5,4)",
    "ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS best_bid_size NUMERIC(20,8)",
    "ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS best_ask_price NUMERIC(5,4)",
    "ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS best_ask_size NUMERIC(20,8)",
    "ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS midpoint NUMERIC(5,4)",
    "ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS spread NUMERIC(5,4)",
    "ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS bids JSONB",
    "ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS asks JSONB",
    "ALTER TABLE market_factor_scores ADD COLUMN IF NOT EXISTS smart_money_factor FLOAT",
    "ALTER TABLE market_factor_scores ADD COLUMN IF NOT EXISTS whale_activity_factor FLOAT",
    "ALTER TABLE market_factor_scores ADD COLUMN IF NOT EXISTS quality_factor FLOAT",
    # Required for flow metrics ON CONFLICT upsert
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_flow_market_outcome_timestamp ON market_flow_metrics (market_id, outcome_id, timestamp)",
    # Whales: daily performance script expects composite_rank (calculate_trader_performance.py).
    # Table may not exist on fresh deploys (created by init_trader_tables elsewhere); only add column if table exists.
    "DO $$ BEGIN IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = 'trader_performance_history') THEN ALTER TABLE trader_performance_history ADD COLUMN IF NOT EXISTS composite_rank INTEGER; END IF; END $$",
]


BOOTSTRAP_SQL = """
-- ============================================================================
-- POLYTRADER BOOTSTRAP SCHEMA
-- Creates all essential tables in dependency order for PostgreSQL
-- ============================================================================

-- Migration tracking
CREATE TABLE IF NOT EXISTS _migrations (
    id SERIAL PRIMARY KEY,
    filename VARCHAR(255) NOT NULL UNIQUE,
    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(50) DEFAULT 'applied'
);

-- ============================================================================
-- CORE TABLES
-- ============================================================================

-- Markets (core entity)
-- Align with migrations/001_add_polymarket_schema.sql so collection and discovery work.
CREATE TABLE IF NOT EXISTS markets (
    id VARCHAR(255) PRIMARY KEY,
    slug VARCHAR(255),
    question TEXT NOT NULL,
    description TEXT,
    category VARCHAR(255),
    status VARCHAR(50) DEFAULT 'open',
    market_type VARCHAR(50) DEFAULT 'binary',
    volume NUMERIC(20,8) DEFAULT 0,
    volume_total NUMERIC(20,8) DEFAULT 0,
    volume_24h NUMERIC(20,8) DEFAULT 0,
    liquidity NUMERIC(20,8) DEFAULT 0,
    start_date TIMESTAMP,
    end_date TIMESTAMP,
    resolution_date TIMESTAMP,
    resolved_outcome VARCHAR(255),
    resolved_outcome_id VARCHAR(255),
    condition_id VARCHAR(255),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb
);

-- Outcomes (depends on markets)
CREATE TABLE IF NOT EXISTS outcomes (
    id VARCHAR(255) PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL REFERENCES markets(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    price NUMERIC(10,6) DEFAULT 0.5,
    resolved_price NUMERIC(5,4),
    is_winning BOOLEAN,
    clob_token_id VARCHAR(255),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- OHLCV bars (price data)
-- Prediction market prices are in [0, 1] range
CREATE TABLE IF NOT EXISTS ohlcv_bars (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(255) NULL,
    outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE,
    market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
    timestamp TIMESTAMP NOT NULL,
    timeframe VARCHAR(10) DEFAULT '1h',
    open NUMERIC(10,6) CHECK (open >= 0 AND open <= 1),
    high NUMERIC(10,6) CHECK (high >= 0 AND high <= 1),
    low NUMERIC(10,6) CHECK (low >= 0 AND low <= 1),
    close NUMERIC(10,6) CHECK (close >= 0 AND close <= 1),
    volume NUMERIC(20,8) DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(market_id, outcome_id, timestamp, timeframe)
);

-- Orderbook snapshots (column names must match ORM model: OrderbookSnapshotModel)
CREATE TABLE IF NOT EXISTS orderbook_snapshots (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
    outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE,
    timestamp TIMESTAMP NOT NULL,
    best_bid_price NUMERIC(5,4),
    best_bid_size NUMERIC(20,8),
    best_ask_price NUMERIC(5,4),
    best_ask_size NUMERIC(20,8),
    midpoint NUMERIC(5,4),
    spread NUMERIC(5,4),
    bids JSONB,
    asks JSONB,
    created_at TIMESTAMP DEFAULT NOW()
);

-- ============================================================================
-- ACCOUNT & TRADING TABLES
-- ============================================================================

-- Accounts
CREATE TABLE IF NOT EXISTS accounts (
    account_id VARCHAR(255) PRIMARY KEY DEFAULT 'default',
    cash NUMERIC(20,8) DEFAULT 10000,
    equity NUMERIC(20,8) DEFAULT 10000,
    margin_used NUMERIC(20,8) DEFAULT 0,
    unrealized_pnl NUMERIC(20,8) DEFAULT 0,
    realized_pnl NUMERIC(20,8) DEFAULT 0,
    initial_balance NUMERIC(20,8) DEFAULT 10000,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Insert default account
INSERT INTO accounts (account_id, cash, equity, initial_balance) 
VALUES ('default', 10000, 10000, 10000)
ON CONFLICT (account_id) DO NOTHING;

-- Account transactions
CREATE TABLE IF NOT EXISTS account_transactions (
    id SERIAL PRIMARY KEY,
    account_id VARCHAR(255) REFERENCES accounts(account_id) ON DELETE CASCADE,
    transaction_type VARCHAR(50) NOT NULL,
    amount NUMERIC(20,8) NOT NULL,
    balance_after NUMERIC(20,8),
    description TEXT,
    reference_id VARCHAR(255),
    created_at TIMESTAMP DEFAULT NOW()
);

-- Orders
CREATE TABLE IF NOT EXISTS orders (
    id VARCHAR(255) PRIMARY KEY,
    market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
    outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE,
    side VARCHAR(10) NOT NULL,
    order_type VARCHAR(20) DEFAULT 'limit',
    status VARCHAR(20) DEFAULT 'pending',
    size NUMERIC(20,8) NOT NULL,
    price NUMERIC(10,6),
    filled_size NUMERIC(20,8) DEFAULT 0,
    average_fill_price NUMERIC(10,6),
    strategy_id VARCHAR(255),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb
);

-- Positions
CREATE TABLE IF NOT EXISTS positions (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
    outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE,
    side VARCHAR(10) NOT NULL,
    size NUMERIC(20,8) NOT NULL,
    entry_price NUMERIC(10,6) NOT NULL,
    current_price NUMERIC(10,6),
    unrealized_pnl NUMERIC(20,8) DEFAULT 0,
    realized_pnl NUMERIC(20,8) DEFAULT 0,
    strategy_id VARCHAR(255),
    opened_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    closed_at TIMESTAMP,
    UNIQUE(market_id, outcome_id, side)
);

-- Trades
CREATE TABLE IF NOT EXISTS trades (
    id VARCHAR(255) PRIMARY KEY,
    order_id VARCHAR(255) REFERENCES orders(id) ON DELETE CASCADE,
    market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
    outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE,
    side VARCHAR(10) NOT NULL,
    size NUMERIC(20,8) NOT NULL,
    price NUMERIC(10,6) NOT NULL,
    fee NUMERIC(20,8) DEFAULT 0,
    pnl NUMERIC(20,8),
    strategy_id VARCHAR(255),
    executed_at TIMESTAMP DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb
);

-- ============================================================================
-- STRATEGY & SIGNALS TABLES
-- ============================================================================

-- Strategy state
CREATE TABLE IF NOT EXISTS strategy_state (
    id SERIAL PRIMARY KEY,
    strategy_name VARCHAR(255) NOT NULL UNIQUE,
    state JSONB DEFAULT '{}'::jsonb,
    last_signal_at TIMESTAMP,
    is_active BOOLEAN DEFAULT true,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Strategy performance
CREATE TABLE IF NOT EXISTS strategy_performance (
    id SERIAL PRIMARY KEY,
    strategy_name VARCHAR(255) NOT NULL,
    timestamp TIMESTAMP NOT NULL,
    total_trades INTEGER DEFAULT 0,
    winning_trades INTEGER DEFAULT 0,
    pnl NUMERIC(20,8) DEFAULT 0,
    sharpe_ratio NUMERIC(10,4),
    win_rate NUMERIC(5,4),
    max_drawdown NUMERIC(5,4),
    created_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(strategy_name, timestamp)
);

-- Unified signals
CREATE TABLE IF NOT EXISTS unified_signals (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
    outcome_id VARCHAR(255),
    timestamp TIMESTAMP NOT NULL,
    direction VARCHAR(10) NOT NULL,
    strength NUMERIC(5,4) NOT NULL,
    confidence NUMERIC(5,4),
    edge NUMERIC(10,6),
    sources JSONB DEFAULT '[]'::jsonb,
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMP DEFAULT NOW()
);

-- ============================================================================
-- ANALYTICS TABLES
-- ============================================================================

-- Trader profiles (matches ORM: TraderProfileModel)
CREATE TABLE IF NOT EXISTS trader_profiles (
    id SERIAL PRIMARY KEY,
    trader_id VARCHAR(255) UNIQUE NOT NULL,
    total_trades INTEGER DEFAULT 0,
    profitable_trades INTEGER DEFAULT 0,
    losing_trades INTEGER DEFAULT 0,
    win_rate NUMERIC(5,4),
    total_pnl NUMERIC(20,8) DEFAULT 0,
    realized_pnl NUMERIC(20,8) DEFAULT 0,
    unrealized_pnl NUMERIC(20,8) DEFAULT 0,
    max_profit NUMERIC(20,8),
    max_loss NUMERIC(20,8),
    avg_position_size NUMERIC(20,8),
    max_position_size NUMERIC(20,8),
    total_volume_traded NUMERIC(20,8),
    avg_hold_duration_hours NUMERIC(10,2),
    median_hold_duration_hours NUMERIC(10,2),
    trade_frequency_per_day NUMERIC(10,2),
    preferred_categories TEXT[],
    trader_tier VARCHAR(20),
    risk_profile VARCHAR(20),
    trading_style VARCHAR(20),
    quality_score NUMERIC(3,2),
    first_trade_date TIMESTAMPTZ,
    last_trade_date TIMESTAMPTZ,
    api_last_updated TIMESTAMPTZ DEFAULT NOW(),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb
);

-- Whale positions (matches migration 026d)
CREATE TABLE IF NOT EXISTS whale_position_snapshots (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    snapshot_timestamp TIMESTAMPTZ NOT NULL,
    trader_address VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,
    shares NUMERIC NOT NULL,
    entry_price NUMERIC,
    current_price NUMERIC NOT NULL,
    position_value_usd NUMERIC NOT NULL,
    unrealized_pnl NUMERIC,
    trader_tier VARCHAR(50),
    market_title TEXT,
    outcome_title TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_snapshot UNIQUE (snapshot_timestamp, trader_address, market_id, outcome_id)
);

-- Whale aggregate snapshots (one row per whale per time; used by WhalePositionMonitor)
CREATE TABLE IF NOT EXISTS whale_aggregate_snapshots (
    id SERIAL PRIMARY KEY,
    whale_address VARCHAR(255) NOT NULL,
    snapshot_timestamp TIMESTAMPTZ NOT NULL,
    positions JSONB NOT NULL DEFAULT '[]'::jsonb,
    total_value NUMERIC(20,8) NOT NULL DEFAULT 0,
    total_pnl NUMERIC(20,8) NOT NULL DEFAULT 0,
    position_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (whale_address, snapshot_timestamp)
);
CREATE INDEX IF NOT EXISTS idx_whale_aggregate_snapshots_whale ON whale_aggregate_snapshots(whale_address);
CREATE INDEX IF NOT EXISTS idx_whale_aggregate_snapshots_timestamp ON whale_aggregate_snapshots(snapshot_timestamp DESC);

-- Trader composite scores (for whale rankings)
CREATE TABLE IF NOT EXISTS trader_composite_scores (
    trader_id VARCHAR(255) PRIMARY KEY REFERENCES trader_profiles(trader_id) ON DELETE CASCADE,
    composite_score DECIMAL(10,4) NOT NULL,
    pnl_score DECIMAL(5,2),
    winrate_score DECIMAL(5,2),
    roi_score DECIMAL(5,2),
    sharpe_score DECIMAL(5,2),
    consistency_score DECIMAL(5,2),
    volume_score DECIMAL(5,2),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_composite_scores_score ON trader_composite_scores(composite_score DESC);

-- Trader performance rankings
CREATE TABLE IF NOT EXISTS trader_performance_rankings (
    id SERIAL PRIMARY KEY,
    trader_id VARCHAR(255) NOT NULL REFERENCES trader_profiles(trader_id) ON DELETE CASCADE,
    ranking_type VARCHAR(50) NOT NULL,
    rank INT NOT NULL,
    score DECIMAL(20,8) NOT NULL,
    percentile DECIMAL(5,2),
    calculated_date DATE NOT NULL DEFAULT CURRENT_DATE,
    created_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(trader_id, ranking_type, calculated_date)
);

CREATE INDEX IF NOT EXISTS idx_performance_rankings_type_rank ON trader_performance_rankings(ranking_type, rank);

-- Factor metrics
CREATE TABLE IF NOT EXISTS factor_metrics (
    id SERIAL PRIMARY KEY,
    factor_name VARCHAR(255) NOT NULL,
    timestamp TIMESTAMP NOT NULL,
    ic NUMERIC(10,6),
    ic_pvalue NUMERIC(10,6),
    turnover NUMERIC(10,6),
    coverage NUMERIC(5,4),
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(factor_name, timestamp)
);

-- IC metrics
CREATE TABLE IF NOT EXISTS ic_metrics (
    id SERIAL PRIMARY KEY,
    factor_name VARCHAR(255) NOT NULL,
    timeframe VARCHAR(20) NOT NULL,
    timestamp TIMESTAMP NOT NULL,
    ic NUMERIC(10,6),
    rank_ic NUMERIC(10,6),
    ic_ir NUMERIC(10,6),
    sample_size INTEGER,
    created_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(factor_name, timeframe, timestamp)
);

-- ============================================================================
-- RISK & MONITORING TABLES
-- ============================================================================

-- Risk controls (matches ORM: RiskControlModel)
CREATE TABLE IF NOT EXISTS risk_controls (
    control_id VARCHAR(255) PRIMARY KEY,
    position_id VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,
    control_type VARCHAR(50) NOT NULL,
    trigger_price NUMERIC(20,8),
    trigger_pnl_pct NUMERIC(10,6),
    trailing_distance NUMERIC(20,8),
    trailing_high_water_mark NUMERIC(20,8),
    time_based_exit_at TIMESTAMPTZ,
    status VARCHAR(50) NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    triggered_at TIMESTAMPTZ,
    trigger_reason TEXT,
    exit_order_id VARCHAR(255),
    metadata JSONB
);

-- System state (persistent flags and configuration)
CREATE TABLE IF NOT EXISTS system_state (
    key VARCHAR(255) PRIMARY KEY,
    value TEXT NOT NULL,
    value_type VARCHAR(50) DEFAULT 'string',
    description TEXT,
    updated_at TIMESTAMP DEFAULT NOW(),
    updated_by VARCHAR(255),
    metadata JSONB DEFAULT '{}'::jsonb
);

-- Insert default emergency_halt state
INSERT INTO system_state (key, value, value_type, description, updated_by)
VALUES ('emergency_halt', 'false', 'boolean', 'Emergency trading halt flag - set to true to block all trading', 'system')
ON CONFLICT (key) DO NOTHING;

-- Idempotency keys (prevents duplicate orders on service restart)
CREATE TABLE IF NOT EXISTS idempotency_keys (
    key VARCHAR(255) PRIMARY KEY,
    request_hash VARCHAR(64) NOT NULL,
    result TEXT,
    status VARCHAR(20) DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT NOW(),
    expires_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Index for efficient cleanup of expired keys
CREATE INDEX IF NOT EXISTS idx_idempotency_expires ON idempotency_keys(expires_at);

-- Alerts
CREATE TABLE IF NOT EXISTS alerts (
    id SERIAL PRIMARY KEY,
    alert_type VARCHAR(50) NOT NULL,
    severity VARCHAR(20) DEFAULT 'info',
    title VARCHAR(255) NOT NULL,
    message TEXT,
    market_id VARCHAR(255),
    acknowledged BOOLEAN DEFAULT false,
    created_at TIMESTAMP DEFAULT NOW(),
    acknowledged_at TIMESTAMP,
    metadata JSONB DEFAULT '{}'::jsonb
);

-- CLV tracking
CREATE TABLE IF NOT EXISTS clv_observations (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
    outcome_id VARCHAR(255),
    timestamp TIMESTAMP NOT NULL,
    entry_price NUMERIC(10,6),
    current_price NUMERIC(10,6),
    closing_price NUMERIC(10,6),
    clv NUMERIC(10,6),
    created_at TIMESTAMP DEFAULT NOW()
);

-- Calibration tracking
CREATE TABLE IF NOT EXISTS calibration_buckets (
    id SERIAL PRIMARY KEY,
    bucket_start NUMERIC(5,4) NOT NULL,
    bucket_end NUMERIC(5,4) NOT NULL,
    predicted_count INTEGER DEFAULT 0,
    actual_yes_count INTEGER DEFAULT 0,
    mean_predicted NUMERIC(10,6),
    mean_actual NUMERIC(10,6),
    brier_contribution NUMERIC(10,6),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(bucket_start, bucket_end)
);

-- ============================================================================
-- SLO METRICS TABLES
-- ============================================================================

-- Position reconciliation history (for position sync SLO)
CREATE TABLE IF NOT EXISTS reconciliation_history (
    id SERIAL PRIMARY KEY,
    check_time TIMESTAMP NOT NULL DEFAULT NOW(),
    total_positions INTEGER NOT NULL DEFAULT 0,
    matched_positions INTEGER NOT NULL DEFAULT 0,
    mismatch_count INTEGER NOT NULL DEFAULT 0,
    has_critical_mismatch BOOLEAN DEFAULT FALSE,
    check_type VARCHAR(50) DEFAULT 'scheduled',  -- scheduled, manual, startup
    duration_ms INTEGER,
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_reconciliation_history_time ON reconciliation_history(check_time DESC);

-- API call metrics (for API response time SLO)
CREATE TABLE IF NOT EXISTS api_call_metrics (
    id SERIAL PRIMARY KEY,
    api_name VARCHAR(100) NOT NULL,  -- clob_api, gamma_api, data_api, subgraph
    endpoint VARCHAR(255),
    method VARCHAR(10) DEFAULT 'GET',
    call_time TIMESTAMP NOT NULL DEFAULT NOW(),
    latency_ms INTEGER NOT NULL,
    success BOOLEAN NOT NULL DEFAULT TRUE,
    status_code INTEGER,
    error_type VARCHAR(100),
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_api_metrics_time ON api_call_metrics(call_time DESC);
CREATE INDEX IF NOT EXISTS idx_api_metrics_api_time ON api_call_metrics(api_name, call_time DESC);

-- Signal generation metrics (for signal generation SLO)
CREATE TABLE IF NOT EXISTS signal_generation_metrics (
    id SERIAL PRIMARY KEY,
    generation_time TIMESTAMP NOT NULL DEFAULT NOW(),
    markets_processed INTEGER NOT NULL DEFAULT 0,
    signals_generated INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL,
    success BOOLEAN NOT NULL DEFAULT TRUE,
    error_message TEXT,
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_signal_metrics_time ON signal_generation_metrics(generation_time DESC);

-- Order execution metrics (for order execution SLO)
CREATE TABLE IF NOT EXISTS order_execution_metrics (
    id SERIAL PRIMARY KEY,
    execution_time TIMESTAMP NOT NULL DEFAULT NOW(),
    order_id VARCHAR(255),
    market_id VARCHAR(255),
    order_type VARCHAR(50),
    success BOOLEAN NOT NULL DEFAULT TRUE,
    latency_ms INTEGER,
    error_type VARCHAR(100),
    error_message TEXT,
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_order_metrics_time ON order_execution_metrics(execution_time DESC);

-- ============================================================================
-- ALTERNATIVE DATA TABLES
-- ============================================================================

-- News events
CREATE TABLE IF NOT EXISTS news_events (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) REFERENCES markets(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    description TEXT,
    source VARCHAR(255) NOT NULL,
    url TEXT,
    published_at TIMESTAMP NOT NULL,
    sentiment_score NUMERIC(5,4),
    sentiment_label VARCHAR(20),
    confidence NUMERIC(5,4),
    created_at TIMESTAMP DEFAULT NOW()
);

-- Social sentiment
CREATE TABLE IF NOT EXISTS social_sentiment (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) REFERENCES markets(id) ON DELETE SET NULL,
    platform VARCHAR(50) NOT NULL,
    content TEXT,
    author VARCHAR(255),
    sentiment_score NUMERIC(5,4),
    engagement_score NUMERIC(10,2),
    created_at TIMESTAMP DEFAULT NOW(),
    collected_at TIMESTAMP DEFAULT NOW()
);

-- Cross-platform markets
CREATE TABLE IF NOT EXISTS cross_platform_markets (
    id SERIAL PRIMARY KEY,
    polymarket_market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
    platform VARCHAR(50) NOT NULL,
    platform_market_id VARCHAR(255) NOT NULL,
    platform_ticker VARCHAR(255),
    question_similarity NUMERIC(5,4),
    verification_status VARCHAR(50) DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(platform, platform_market_id)
);

-- Cross-platform prices
CREATE TABLE IF NOT EXISTS cross_platform_prices (
    id SERIAL PRIMARY KEY,
    cross_platform_market_id INTEGER REFERENCES cross_platform_markets(id) ON DELETE CASCADE,
    timestamp TIMESTAMP NOT NULL,
    poly_bid NUMERIC(10,6),
    poly_ask NUMERIC(10,6),
    poly_mid NUMERIC(10,6),
    platform_bid NUMERIC(10,6),
    platform_ask NUMERIC(10,6),
    platform_mid NUMERIC(10,6),
    price_differential NUMERIC(10,6),
    created_at TIMESTAMP DEFAULT NOW()
);

-- ============================================================================
-- ADD MISSING COLUMNS (existing DBs that ran bootstrap before schema update)
-- Required for collection: _get_active_markets() uses volume_24h, slug, etc.
-- ============================================================================

ALTER TABLE markets ADD COLUMN IF NOT EXISTS slug VARCHAR(255);
ALTER TABLE markets ADD COLUMN IF NOT EXISTS volume_total NUMERIC(20,8) DEFAULT 0;
ALTER TABLE markets ADD COLUMN IF NOT EXISTS volume_24h NUMERIC(20,8) DEFAULT 0;
ALTER TABLE markets ADD COLUMN IF NOT EXISTS resolved_outcome_id VARCHAR(255);
ALTER TABLE outcomes ADD COLUMN IF NOT EXISTS resolved_price NUMERIC(5,4);
ALTER TABLE outcomes ADD COLUMN IF NOT EXISTS is_winning BOOLEAN;

-- ============================================================================
-- INDEXES
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_markets_status ON markets(status);
CREATE INDEX IF NOT EXISTS idx_markets_category ON markets(category);
CREATE INDEX IF NOT EXISTS idx_markets_end_date ON markets(end_date);
CREATE INDEX IF NOT EXISTS idx_outcomes_market_id ON outcomes(market_id);
CREATE INDEX IF NOT EXISTS idx_ohlcv_outcome_timestamp ON ohlcv_bars(outcome_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_ohlcv_market_timestamp ON ohlcv_bars(market_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_orders_market ON orders(market_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_positions_market ON positions(market_id);
CREATE INDEX IF NOT EXISTS idx_trades_market ON trades(market_id);
CREATE INDEX IF NOT EXISTS idx_trades_executed ON trades(executed_at);
CREATE INDEX IF NOT EXISTS idx_unified_signals_market ON unified_signals(market_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_whale_snapshots_timestamp ON whale_position_snapshots(snapshot_timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_whale_snapshots_trader ON whale_position_snapshots(trader_address, snapshot_timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_whale_snapshots_market ON whale_position_snapshots(market_id, snapshot_timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_alerts_created ON alerts(created_at);
CREATE INDEX IF NOT EXISTS idx_news_market ON news_events(market_id);
CREATE INDEX IF NOT EXISTS idx_news_published ON news_events(published_at);

-- ============================================================================
-- MARK BOOTSTRAP COMPLETE
-- ============================================================================

INSERT INTO _migrations (filename, status) VALUES ('_bootstrap_complete', 'applied')
ON CONFLICT (filename) DO UPDATE SET applied_at = NOW();

"""


def _check_schema_complete(conn) -> bool:
    """Fast check if schema repair is needed.

    Checks if all required columns and indexes exist. If everything exists,
    we can skip schema repair entirely - no lock needed, instant startup.

    Returns:
        True if schema is complete (no repair needed), False if repair needed
    """
    from sqlalchemy import text

    try:
        # Check the most critical index that takes longest to create
        result = conn.execute(text("""
            SELECT 1 FROM pg_indexes
            WHERE indexname = 'idx_flow_market_outcome_timestamp'
        """))
        if not result.fetchone():
            return False  # Index missing, need repair

        # Check a sample of columns that are added by schema repair
        result = conn.execute(text("""
            SELECT 1 FROM information_schema.columns
            WHERE table_name = 'market_factor_scores'
            AND column_name = 'quality_factor'
        """))
        if not result.fetchone():
            return False  # Column missing, need repair

        return True  # Schema is complete
    except Exception:
        return False  # Error checking, assume repair needed


def _try_acquire_lock_nowait(conn) -> bool:
    """Try to acquire lock without waiting. Returns immediately."""
    from sqlalchemy import text

    try:
        result = conn.execute(text(
            f"SELECT pg_try_advisory_lock({BOOTSTRAP_LOCK_ID})"
        ))
        return result.scalar() is True
    except Exception:
        return False


def _release_bootstrap_lock(conn):
    """Release the advisory lock."""
    from sqlalchemy import text

    try:
        conn.execute(text(f"SELECT pg_advisory_unlock({BOOTSTRAP_LOCK_ID})"))
        print("  Advisory lock released")
    except Exception as e:
        print(f"  Warning: Could not release lock: {e}")


def _run_schema_repair(engine):
    """Run idempotent schema repair statements.

    Adds missing columns that the ORM expects but the DB may lack.
    Safe to call on every startup — all statements use IF NOT EXISTS.
    SCHEMA_REPAIR_SQL is a plain Python list of SQL strings (no parsing needed).

    Uses advisory lock to prevent multiple services from running simultaneously.
    """
    from sqlalchemy import text
    import re

    repaired = 0
    errors = 0
    skipped = 0

    # Large tables that need longer timeout for ALTER TABLE
    LARGE_TABLES = {'ohlcv_bars', 'orderbook_snapshots', 'trades', 'market_flow_metrics'}

    with engine.connect() as conn:
        # FAST PATH: Check if schema is already complete (most common case)
        print("  Checking if schema repair needed...")
        if _check_schema_complete(conn):
            print("  Schema is complete - no repair needed (instant startup)")
            return

        # Schema repair needed - try to acquire lock
        print("  Schema repair needed, acquiring lock...")
        if not _try_acquire_lock_nowait(conn):
            # Another service has the lock - wait for them to finish
            print("  Another service is running schema repair...")
            for wait_attempt in range(30):  # Wait up to 30 * 10s = 5 minutes
                time.sleep(10)
                if _check_schema_complete(conn):
                    print("  Schema now complete (repaired by another service)")
                    return
                print(f"  Still waiting for schema repair... ({(wait_attempt + 1) * 10}s)")

            # If we get here, schema still not complete after 5 minutes
            # Try to acquire lock ourselves (maybe the other service crashed)
            if not _try_acquire_lock_nowait(conn):
                print("  WARNING: Could not acquire lock and schema still incomplete")
                print("  Continuing anyway - may encounter errors")
                return

        print("  Lock acquired, running schema repair...")
        try:
            for stmt in SCHEMA_REPAIR_SQL:
                stmt = stmt.strip()
                if not stmt:
                    continue

                # Parse ALTER TABLE statements to check column existence first (fast check)
                alter_match = re.match(
                    r'ALTER TABLE (\w+) ADD COLUMN IF NOT EXISTS (\w+)',
                    stmt,
                    re.IGNORECASE
                )
                if alter_match:
                    table_name = alter_match.group(1)
                    column_name = alter_match.group(2)

                    # Check if column already exists (fast information_schema query)
                    try:
                        conn.execute(text("SET statement_timeout = '5s'"))
                        result = conn.execute(text("""
                            SELECT 1 FROM information_schema.columns
                            WHERE table_name = :table AND column_name = :column
                        """), {"table": table_name, "column": column_name})
                        conn.commit()

                        if result.fetchone():
                            skipped += 1
                            print(f"  SKIP (exists): {table_name}.{column_name}")
                            continue
                    except Exception as e:
                        conn.rollback()
                        print(f"  Warning: Could not check column existence: {e}")

                    # Use longer timeout for large tables
                    if table_name.lower() in LARGE_TABLES:
                        try:
                            conn.execute(text("SET statement_timeout = '120s'"))
                            conn.commit()
                            print(f"  Set 120s timeout for large table: {table_name}")
                        except Exception as e:
                            conn.rollback()
                            print(f"  Warning: Could not set timeout: {e}")
                    else:
                        try:
                            conn.execute(text("SET statement_timeout = '10s'"))
                            conn.commit()
                        except Exception:
                            conn.rollback()
                else:
                    # Check for CREATE INDEX statements - skip if index exists
                    index_match = re.match(
                        r'CREATE (?:UNIQUE )?INDEX IF NOT EXISTS (\w+)',
                        stmt,
                        re.IGNORECASE
                    )
                    if index_match:
                        index_name = index_match.group(1)
                        try:
                            conn.execute(text("SET statement_timeout = '5s'"))
                            result = conn.execute(text("""
                                SELECT 1 FROM pg_indexes WHERE indexname = :index_name
                            """), {"index_name": index_name})
                            conn.commit()

                            if result.fetchone():
                                skipped += 1
                                print(f"  SKIP (exists): index {index_name}")
                                continue
                        except Exception as e:
                            conn.rollback()
                            print(f"  Warning: Could not check index existence: {e}")

                    # Non-ALTER statements (like CREATE INDEX) get longer timeout
                    try:
                        conn.execute(text("SET statement_timeout = '300s'"))
                        conn.commit()
                    except Exception:
                        conn.rollback()

                try:
                    conn.execute(text(stmt))
                    conn.commit()
                    repaired += 1
                    print(f"  OK: {stmt[:70]}")
                except Exception as e:
                    conn.rollback()
                    error_msg = str(e).lower()
                    if 'already exists' in error_msg or 'duplicate' in error_msg:
                        repaired += 1
                        print(f"  OK (exists): {stmt[:70]}")
                    elif 'timeout' in error_msg or 'lock' in error_msg:
                        # CRITICAL: Don't skip on timeout - fail the entire bootstrap
                        # Skipping could result in missing tables/indexes and silent corruption
                        print(f"  FATAL TIMEOUT/LOCK: {stmt[:100]}")
                        print(f"  Error: {e}")
                        print("  Bootstrap CANNOT skip statements - this would cause silent schema corruption")
                        raise RuntimeError(
                            f"Bootstrap failed due to timeout/lock on: {stmt[:100]}. "
                            "This likely indicates database contention. "
                            "Retry bootstrap when database is less busy or increase statement_timeout."
                        ) from e
                    else:
                        errors += 1
                        print(f"  FAIL: {stmt[:70]} — {e}")

            print(f"  Schema repair: {repaired} applied, {skipped} skipped, {errors} failed")
        finally:
            # Always release the lock
            _release_bootstrap_lock(conn)


def run_bootstrap():
    """Bootstrap the database schema."""
    print("=" * 60)
    print("POLYTRADER DATABASE BOOTSTRAP")
    print("=" * 60)
    print()
    
    database_url = os.environ.get('DATABASE_URL')
    if not database_url:
        print("ERROR: DATABASE_URL environment variable not set")
        return 1
    
    # Handle Railway's postgres:// vs postgresql://
    if database_url.startswith('postgres://'):
        database_url = database_url.replace('postgres://', 'postgresql://', 1)
    
    display_url = database_url.split('@')[-1] if '@' in database_url else 'local'
    print(f"Database: {display_url}")
    print()
    
    try:
        from sqlalchemy import create_engine, text

        engine = create_engine(database_url)

        # Check if already bootstrapped
        already_bootstrapped = False
        with engine.connect() as conn:
            try:
                result = conn.execute(text(
                    "SELECT 1 FROM _migrations WHERE filename = '_bootstrap_complete'"
                ))
                if result.fetchone():
                    already_bootstrapped = True
            except Exception:
                pass  # Table doesn't exist yet, continue

        # ALWAYS run schema repair (idempotent ALTER TABLE statements).
        # This fixes columns missing from tables that were created by an older
        # bootstrap or by migrations that didn't include them.
        # Runs BEFORE the early return so already-bootstrapped DBs still get repaired.
        if already_bootstrapped:
            print("Database already bootstrapped — running schema repair...")
            _run_schema_repair(engine)
            print("Schema repair complete.")
            return 0
        
        print("Creating schema...")
        print()

        # Execute bootstrap SQL
        with engine.connect() as conn:
            # Set statement timeout to prevent hanging on locks
            try:
                conn.execute(text("SET statement_timeout = '10s'"))
                conn.commit()
                print("Set statement timeout to 10 seconds")
                print()
            except Exception as e:
                print(f"Warning: Could not set statement timeout: {e}")
                print()

            # Split by double newline to get logical blocks
            # but execute each CREATE TABLE separately
            statements = []
            current = []

            for line in BOOTSTRAP_SQL.split('\n'):
                current.append(line)
                if line.strip().endswith(';'):
                    stmt = '\n'.join(current).strip()
                    if stmt and not all(l.strip().startswith('--') or not l.strip() for l in stmt.split('\n')):
                        statements.append(stmt)
                    current = []

            success = 0
            errors = 0

            for stmt in statements:
                # Skip comment-only statements
                lines = [l for l in stmt.split('\n') if l.strip() and not l.strip().startswith('--')]
                if not lines:
                    continue
                
                try:
                    conn.execute(text(stmt))
                    conn.commit()
                    success += 1
                except Exception as e:
                    # CRITICAL: Must rollback after any error before next statement
                    conn.rollback()
                    error_msg = str(e).lower()
                    if 'already exists' in error_msg or 'duplicate' in error_msg:
                        success += 1  # Idempotent success
                    elif 'timeout' in error_msg or 'lock' in error_msg:
                        # CRITICAL: Don't skip on timeout - fail the entire bootstrap
                        # Skipping could result in missing tables and silent corruption
                        first_line = lines[0][:100] if lines else "unknown"
                        print(f"  FATAL TIMEOUT/LOCK: {first_line}...")
                        print(f"  Error: {e}")
                        print("  Bootstrap CANNOT skip statements - this would cause silent schema corruption")
                        raise RuntimeError(
                            f"Bootstrap failed due to timeout/lock on: {first_line}. "
                            "This likely indicates database contention. "
                            "Retry bootstrap when database is less busy or increase statement_timeout."
                        ) from e
                    else:
                        errors += 1
                        # Print only for real errors
                        first_line = lines[0][:60] if lines else "unknown"
                        print(f"  Error: {first_line}...")
                        print(f"         {e}")

        print()
        print("=" * 60)
        if errors > 0:
            print("BOOTSTRAP COMPLETED WITH ERRORS")
            print(f"  Statements executed: {success}")
            print(f"  Errors: {errors}")
            print("=" * 60)
            print("WARNING: Some statements failed. Review errors above.")
            print("         Database may be incomplete - check schema manually.")
            return 1  # Return error code so Railway knows bootstrap failed
        else:
            print("BOOTSTRAP COMPLETE")
            print(f"  Statements executed: {success}")
            print("=" * 60)
            return 0
        
    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(run_bootstrap())
