#!/usr/bin/env python3
"""
Initialize trader/whale tracking tables in the database.

Creates all necessary tables for Agent 04 data pipeline using raw SQL for SQLite compatibility.
"""

import os
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from sqlalchemy import create_engine, text
from polytrader.core.logging import get_logger

logger = get_logger(__name__)

# SQLite-compatible table creation SQL
TRADER_TABLES_SQL = """
-- trader_profiles
CREATE TABLE IF NOT EXISTS trader_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trader_id VARCHAR(255) UNIQUE NOT NULL,
    total_trades INTEGER DEFAULT 0,
    profitable_trades INTEGER DEFAULT 0,
    losing_trades INTEGER DEFAULT 0,
    win_rate DECIMAL(5,4),
    total_pnl DECIMAL(20,8) DEFAULT 0,
    realized_pnl DECIMAL(20,8) DEFAULT 0,
    unrealized_pnl DECIMAL(20,8) DEFAULT 0,
    max_profit DECIMAL(20,8),
    max_loss DECIMAL(20,8),
    avg_position_size DECIMAL(20,8),
    max_position_size DECIMAL(20,8),
    total_volume_traded DECIMAL(20,8),
    avg_hold_duration_hours DECIMAL(10,2),
    median_hold_duration_hours DECIMAL(10,2),
    trade_frequency_per_day DECIMAL(10,2),
    preferred_categories TEXT,
    trader_tier VARCHAR(20),
    risk_profile VARCHAR(20),
    trading_style VARCHAR(20),
    first_trade_date TIMESTAMP,
    last_trade_date TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CHECK (win_rate IS NULL OR (win_rate >= 0 AND win_rate <= 1))
);

CREATE INDEX IF NOT EXISTS idx_trader_profiles_tier ON trader_profiles(trader_tier);
CREATE INDEX IF NOT EXISTS idx_trader_profiles_volume ON trader_profiles(total_volume_traded);
CREATE INDEX IF NOT EXISTS idx_trader_profiles_pnl ON trader_profiles(total_pnl);
CREATE INDEX IF NOT EXISTS idx_trader_profiles_last_trade ON trader_profiles(last_trade_date);

-- trader_performance_rankings (from migration 018, SQLite-compatible)
CREATE TABLE IF NOT EXISTS trader_performance_rankings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trader_id VARCHAR(255) NOT NULL,
    ranking_type VARCHAR(50) NOT NULL,
    rank INTEGER NOT NULL,
    score DECIMAL(20,8) NOT NULL,
    percentile DECIMAL(5,2),
    calculated_date DATE NOT NULL DEFAULT CURRENT_DATE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(trader_id, ranking_type, calculated_date),
    FOREIGN KEY (trader_id) REFERENCES trader_profiles(trader_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_performance_rankings_type_rank ON trader_performance_rankings(ranking_type, rank);
CREATE INDEX IF NOT EXISTS idx_performance_rankings_date ON trader_performance_rankings(calculated_date);
CREATE INDEX IF NOT EXISTS idx_performance_rankings_trader ON trader_performance_rankings(trader_id);

-- trader_composite_scores (from migration 018, SQLite-compatible)
CREATE TABLE IF NOT EXISTS trader_composite_scores (
    trader_id VARCHAR(255) PRIMARY KEY,
    composite_score DECIMAL(10,4) NOT NULL,
    pnl_score DECIMAL(5,2),
    winrate_score DECIMAL(5,2),
    roi_score DECIMAL(5,2),
    sharpe_score DECIMAL(5,2),
    consistency_score DECIMAL(5,2),
    volume_score DECIMAL(5,2),
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (trader_id) REFERENCES trader_profiles(trader_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_composite_scores_score ON trader_composite_scores(composite_score);

-- trader_market_activity
CREATE TABLE IF NOT EXISTS trader_market_activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trader_id VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    total_trades INTEGER DEFAULT 0,
    total_volume DECIMAL(20,8),
    net_position DECIMAL(20,8),
    realized_pnl DECIMAL(20,8),
    unrealized_pnl DECIMAL(20,8),
    first_trade_timestamp TIMESTAMP,
    last_trade_timestamp TIMESTAMP,
    avg_entry_price DECIMAL(10,6),
    is_active BOOLEAN DEFAULT 1,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(trader_id, market_id),
    FOREIGN KEY (market_id) REFERENCES markets(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_trader_market_trader ON trader_market_activity(trader_id);
CREATE INDEX IF NOT EXISTS idx_trader_market_market ON trader_market_activity(market_id);
CREATE INDEX IF NOT EXISTS idx_trader_market_volume ON trader_market_activity(total_volume);

-- market_success_metrics
CREATE TABLE IF NOT EXISTS market_success_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    market_id VARCHAR(255) NOT NULL,
    total_traders INTEGER DEFAULT 0,
    unique_traders INTEGER DEFAULT 0,
    whale_traders INTEGER DEFAULT 0,
    profitable_traders INTEGER DEFAULT 0,
    losing_traders INTEGER DEFAULT 0,
    avg_trader_pnl DECIMAL(20,8),
    median_trader_pnl DECIMAL(20,8),
    stddev_trader_pnl DECIMAL(20,8),
    max_trader_profit DECIMAL(20,8),
    max_trader_loss DECIMAL(20,8),
    total_volume DECIMAL(20,8),
    whale_volume DECIMAL(20,8),
    whale_volume_pct DECIMAL(5,2),
    retail_volume_pct DECIMAL(5,2),
    resolution_date TIMESTAMP,
    resolution_quality_score DECIMAL(3,2),
    was_disputed BOOLEAN DEFAULT 0,
    dispute_duration_hours INTEGER,
    manipulation_score DECIMAL(3,2),
    price_manipulation_events INTEGER DEFAULT 0,
    sharpe_ratio DECIMAL(10,4),
    profit_factor DECIMAL(10,4),
    win_rate_all_traders DECIMAL(5,4),
    calculation_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CHECK (resolution_quality_score IS NULL OR (resolution_quality_score >= 0 AND resolution_quality_score <= 1)),
    CHECK (manipulation_score IS NULL OR (manipulation_score >= 0 AND manipulation_score <= 1)),
    FOREIGN KEY (market_id) REFERENCES markets(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_market_success_market_id ON market_success_metrics(market_id);
CREATE INDEX IF NOT EXISTS idx_market_success_quality ON market_success_metrics(resolution_quality_score);
CREATE INDEX IF NOT EXISTS idx_market_success_whale_pct ON market_success_metrics(whale_volume_pct);
CREATE INDEX IF NOT EXISTS idx_market_success_sharpe ON market_success_metrics(sharpe_ratio);

-- market_flow_metrics
CREATE TABLE IF NOT EXISTS market_flow_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,
    timestamp TIMESTAMP NOT NULL,
    buy_volume DECIMAL(20,8),
    sell_volume DECIMAL(20,8),
    total_volume DECIMAL(20,8),
    net_flow DECIMAL(20,8),
    flow_imbalance DECIMAL(5,4),
    small_trade_count INTEGER,
    medium_trade_count INTEGER,
    large_trade_count INTEGER,
    whale_trade_count INTEGER,
    whale_buy_volume DECIMAL(20,8),
    whale_sell_volume DECIMAL(20,8),
    whale_net_flow DECIMAL(20,8),
    whale_imbalance DECIMAL(5,4),
    orderbook_imbalance DECIMAL(5,4),
    bid_depth DECIMAL(20,8),
    ask_depth DECIMAL(20,8),
    spread_bps INTEGER,
    effective_spread_bps INTEGER,
    price_impact_1k DECIMAL(10,6),
    price_impact_10k DECIMAL(10,6),
    interval_minutes INTEGER DEFAULT 5,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CHECK (flow_imbalance IS NULL OR (flow_imbalance >= -1 AND flow_imbalance <= 1)),
    FOREIGN KEY (market_id) REFERENCES markets(id) ON DELETE CASCADE,
    FOREIGN KEY (outcome_id) REFERENCES outcomes(id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_flow_market_outcome_time ON market_flow_metrics(market_id, outcome_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_flow_market_time ON market_flow_metrics(market_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_flow_outcome_time ON market_flow_metrics(outcome_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_flow_whale_imbalance ON market_flow_metrics(whale_imbalance);
CREATE INDEX IF NOT EXISTS idx_flow_timestamp ON market_flow_metrics(timestamp);

-- whale_alerts
CREATE TABLE IF NOT EXISTS whale_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trader_id VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,
    alert_type VARCHAR(50),
    trade_size DECIMAL(20,8),
    trade_price DECIMAL(10,6),
    position_change DECIMAL(20,8),
    trader_win_rate DECIMAL(5,4),
    trader_tier VARCHAR(20),
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    notified BOOLEAN DEFAULT 0,
    notification_channels TEXT,
    FOREIGN KEY (market_id) REFERENCES markets(id) ON DELETE CASCADE,
    FOREIGN KEY (outcome_id) REFERENCES outcomes(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_whale_alerts_timestamp ON whale_alerts(timestamp);
CREATE INDEX IF NOT EXISTS idx_whale_alerts_market ON whale_alerts(market_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_whale_alerts_trader ON whale_alerts(trader_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_whale_alerts_notified ON whale_alerts(notified);

-- whale_position_snapshots (from migration 026)
CREATE TABLE IF NOT EXISTS whale_position_snapshots (
    id TEXT PRIMARY KEY,
    snapshot_timestamp TIMESTAMP NOT NULL,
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
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (snapshot_timestamp, trader_address, market_id, outcome_id)
);

CREATE INDEX IF NOT EXISTS idx_whale_snapshots_timestamp ON whale_position_snapshots(snapshot_timestamp);
CREATE INDEX IF NOT EXISTS idx_whale_snapshots_trader ON whale_position_snapshots(trader_address, snapshot_timestamp);
CREATE INDEX IF NOT EXISTS idx_whale_snapshots_market ON whale_position_snapshots(market_id, snapshot_timestamp);
CREATE INDEX IF NOT EXISTS idx_whale_snapshots_market_outcome ON whale_position_snapshots(market_id, outcome_id, snapshot_timestamp);
CREATE INDEX IF NOT EXISTS idx_whale_snapshots_tier ON whale_position_snapshots(trader_tier, snapshot_timestamp);

-- trader_performance_history (from migration 027)
CREATE TABLE IF NOT EXISTS trader_performance_history (
    id TEXT PRIMARY KEY,
    recorded_date DATE NOT NULL,
    trader_address VARCHAR(255) NOT NULL,
    total_pnl NUMERIC NOT NULL,
    win_rate NUMERIC NOT NULL,
    total_trades INTEGER NOT NULL,
    total_volume NUMERIC,
    sharpe_ratio NUMERIC,
    consistency_score NUMERIC,
    roi NUMERIC,
    composite_score NUMERIC NOT NULL,
    pnl_rank INTEGER,
    winrate_rank INTEGER,
    roi_rank INTEGER,
    sharpe_rank INTEGER,
    consistency_rank INTEGER,
    volume_rank INTEGER,
    composite_rank INTEGER,
    pnl_change NUMERIC,
    winrate_change NUMERIC,
    rank_change INTEGER,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (recorded_date, trader_address)
);

CREATE INDEX IF NOT EXISTS idx_trader_history_date ON trader_performance_history(recorded_date);
CREATE INDEX IF NOT EXISTS idx_trader_history_trader ON trader_performance_history(trader_address, recorded_date);
CREATE INDEX IF NOT EXISTS idx_trader_history_composite ON trader_performance_history(recorded_date, composite_score);
CREATE INDEX IF NOT EXISTS idx_trader_history_rank_change ON trader_performance_history(recorded_date, rank_change);
"""


def init_trader_tables():
    """Initialize all trader/whale tracking tables."""
    try:
        # Use DATABASE_URL if set; otherwise SQLite at project root (same as calculate_trader_performance)
        database_url = os.environ.get("DATABASE_URL")
        if not database_url:
            project_root = Path(__file__).resolve().parent.parent.parent.parent
            db_path = project_root / "polytrader.db"
            database_url = f"sqlite:///{db_path}"
        else:
            db_path = database_url
        
        logger.info(f"Initializing trader tables in: {db_path if isinstance(db_path, Path) else '(DATABASE_URL)'}")
        
        # Create engine
        engine = create_engine(database_url)
        
        # Execute all CREATE TABLE statements
        with engine.begin() as conn:
            # Split statements and execute one by one
            statements = [s.strip() for s in TRADER_TABLES_SQL.split(';') if s.strip()]
            for statement in statements:
                try:
                    conn.execute(text(statement))
                except Exception as e:
                    # Ignore "table already exists" errors
                    if "already exists" not in str(e).lower():
                        logger.warning(f"Statement failed: {statement[:50]}... - {e}")
        
        logger.info("✅ Trader tables initialized successfully")
        
        # Verify tables were created
        with engine.connect() as conn:
            result = conn.execute(text(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND (name LIKE '%trader%' OR name LIKE '%whale%' OR name LIKE '%flow%')"
            ))
            tables = [row[0] for row in result]
            
            logger.info(f"Found {len(tables)} trader/whale tables:")
            for table in sorted(tables):
                logger.info(f"  - {table}")
        
        engine.dispose()
        return True
        
    except Exception as e:
        logger.error(f"Failed to initialize trader tables: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = init_trader_tables()
    sys.exit(0 if success else 1)
