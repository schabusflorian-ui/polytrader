#!/usr/bin/env python3
"""
Backfill migration tracking for migrations that have already been applied.

This script detects which migrations have been applied by checking for
the existence of tables/columns they create.
"""

from polytrader.data.storage.database import get_database
from sqlalchemy import text


def get_existing_tables():
    """Get list of existing tables."""
    db = get_database()
    with db.session() as session:
        result = session.execute(text("""
            SELECT table_name 
            FROM information_schema.tables 
            WHERE table_schema = 'public' 
            ORDER BY table_name
        """))
        return set(row[0] for row in result)


def mark_migration_applied(version: str, name: str):
    """Mark a migration as applied."""
    db = get_database()
    with db.session() as session:
        session.execute(
            text("""
                INSERT INTO schema_migrations (version, name, applied_at)
                VALUES (:version, :name, NOW())
                ON CONFLICT (version) DO NOTHING
            """),
            {"version": version, "name": name}
        )


def backfill():
    """Backfill migration tracking based on existing tables."""
    print("\n" + "="*60)
    print("BACKFILLING MIGRATION TRACKING")
    print("="*60 + "\n")
    
    existing_tables = get_existing_tables()
    print(f"Found {len(existing_tables)} existing tables\n")
    
    # Map migrations to their key tables
    migration_indicators = {
        "000": ("schema_migrations",),
        "001": ("markets", "outcomes", "orderbook_snapshots"),
        "002": ("ohlcv_bars", "signals", "positions"),
        "003": ("orderbook_snapshots",),  # Adds indexes
        "004": ("orderbook_snapshots",),  # TimescaleDB (optional)
        "005": ("orderbook_snapshots",),  # More indexes
        "006": ("whale_alerts",),
        "007": ("risk_controls",),
        "008": ("risk_controls",),  # Modifies existing table
        "009": ("trader_profiles", "market_data_quality"),
        "010": ("markets",),  # Adds indexes
        "011": ("strategy_performance", "strategy_results"),
        "012": ("strategy_executions",),
        "013": ("news_events", "social_sentiment"),
        "014": ("retention_policies",),  # Creates policies, not tables
        "015": ("v_recent_factor_performance",),  # Creates views
        "016": ("market_metrics", "factor_performance"),
        "017": ("trader_profiles", "market_data_quality"),
        "018": ("trader_performance_history", "insider_scores"),
        "019": ("factor_predictions", "strategy_predictions"),
        "020": ("market_flow_metrics",),
        "021": ("bet_clv_tracking",),
        "022": ("strategy_performance",),
        "023": ("strategy_calibration",),
        "024": ("portfolio_correlations",),
        "025": ("social_sentiment", "news_events"),  # Alternative data
        "026": ("cross_platform_markets", "cross_platform_prices", "whale_position_snapshots"),
        "027": ("leaderboard_verification", "trader_performance_history"),
        "028": ("market_resolutions",),  # UMA intelligence
        "029": ("unified_signals",),
        "030": ("cross_platform_markets",),  # Enhances existing
        "031": ("cross_platform_prices",),  # Enhances existing
        "032": ("arbitrage_opportunities",),
        "033": ("arbitrage_opportunities",),  # Adds snapshot columns
    }
    
    applied_count = 0
    
    for version, indicator_tables in sorted(migration_indicators.items()):
        # Check if all indicator tables exist
        all_exist = all(table in existing_tables for table in indicator_tables)
        
        if all_exist:
            migration_name = f"Migration_{version}"
            mark_migration_applied(version, migration_name)
            print(f"✅ Marked migration {version} as applied (found {', '.join(indicator_tables)})")
            applied_count += 1
        else:
            missing = [t for t in indicator_tables if t not in existing_tables]
            print(f"⏳ Migration {version} not applied (missing: {', '.join(missing)})")
    
    print(f"\n{'='*60}")
    print(f"Backfilled {applied_count} migrations")
    print("="*60 + "\n")


if __name__ == "__main__":
    backfill()
