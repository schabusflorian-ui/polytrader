#!/usr/bin/env python3
"""
Data Completeness Verification Script

Runs SQL queries to verify that all required data is present for the
recently integrated features (IC Calculator, FactorCalculator, OrderbookAnalyzer).

Usage:
    python scripts/verify_data_completeness.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from sqlalchemy import text
from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database

setup_logging()
logger = get_logger(__name__)


def verify_ic_metrics(session):
    """Verify IC metrics availability."""
    print("\n" + "="*60)
    print("VERIFYING IC METRICS")
    print("="*60)
    
    result = session.execute(text("""
        SELECT 
            strategy_name, 
            COUNT(*) as records, 
            MAX(analysis_timestamp) as last_updated
        FROM strategy_ic_metrics
        GROUP BY strategy_name
        ORDER BY COUNT(*) DESC
    """))
    
    rows = result.fetchall()
    
    if not rows:
        print("❌ NO IC METRICS FOUND")
        print("   Impact: IC-based strategy filtering will not work")
        print("   Action: Run IC calculation backtest to populate metrics")
        return False
    
    print(f"✅ Found IC metrics for {len(rows)} strategies:")
    for row in rows:
        print(f"   - {row[0]}: {row[1]} records, last updated {row[2]}")
    
    return True


def verify_trader_profiles(session):
    """Verify trader profiles availability."""
    print("\n" + "="*60)
    print("VERIFYING TRADER PROFILES")
    print("="*60)
    
    result = session.execute(text("""
        SELECT 
            COUNT(*) as total_traders, 
            COUNT(DISTINCT CASE WHEN trader_tier = 'whale' THEN trader_id END) as whales,
            COUNT(DISTINCT CASE WHEN trader_tier = 'profitable' THEN trader_id END) as profitable,
            MAX(last_trade_date) as last_updated
        FROM trader_profiles
    """))
    
    row = result.fetchone()
    
    if not row or row[0] == 0:
        print("❌ NO TRADER PROFILES FOUND")
        print("   Impact: Smart money factors will return zeros")
        print("   Action: Run unified backfill to populate trader data")
        return False
    
    print(f"✅ Found {row[0]} trader profiles:")
    print(f"   - Whales: {row[1]}")
    print(f"   - Profitable: {row[2]}")
    print(f"   - Last updated: {row[3]}")
    
    return True


def verify_factor_scores(session):
    """Verify market factor scores availability."""
    print("\n" + "="*60)
    print("VERIFYING MARKET FACTOR SCORES")
    print("="*60)
    
    result = session.execute(text("""
        SELECT 
            COUNT(DISTINCT market_id) as markets_with_factors,
            MAX(score_date) as last_calculated,
            AVG(composite_score) as avg_composite_score
        FROM market_factor_scores
    """))
    
    row = result.fetchone()
    
    if not row or row[0] == 0:
        print("❌ NO FACTOR SCORES FOUND")
        print("   Impact: Factor enrichment will not work")
        print("   Action: Run unified backfill to calculate factors")
        return False
    
    print(f"✅ Found factor scores for {row[0]} markets:")
    print(f"   - Last calculated: {row[1]}")
    print(f"   - Avg composite score: {row[2]:.3f}" if row[2] else "   - Avg composite score: N/A")
    
    return True


def verify_orderbook_snapshots(session):
    """Verify orderbook snapshots availability."""
    print("\n" + "="*60)
    print("VERIFYING ORDERBOOK SNAPSHOTS")
    print("="*60)
    
    result = session.execute(text("""
        SELECT 
            COUNT(*) as snapshots, 
            MAX(timestamp) as last_snapshot,
            COUNT(DISTINCT market_id) as markets_with_orderbook
        FROM orderbook_snapshots
        WHERE timestamp > NOW() - INTERVAL '1 hour'
    """))
    
    row = result.fetchone()
    
    if not row or row[0] == 0:
        print("⚠️  NO RECENT ORDERBOOK SNAPSHOTS FOUND")
        print("   Impact: Orderbook enhancement will not work")
        print("   Action: Start orderbook streaming service if desired")
        print("   Note: This is optional - system works without orderbook data")
        return False
    
    print(f"✅ Found {row[0]} orderbook snapshots in last hour:")
    print(f"   - Markets with orderbook: {row[2]}")
    print(f"   - Last snapshot: {row[1]}")
    
    return True


def verify_ohlcv_bars(session):
    """Verify OHLCV bars availability."""
    print("\n" + "="*60)
    print("VERIFYING OHLCV BARS")
    print("="*60)
    
    result = session.execute(text("""
        SELECT 
            COUNT(*) as total_bars,
            COUNT(DISTINCT market_id) as markets_with_bars,
            MAX(timestamp) as last_bar
        FROM ohlcv_bars
    """))
    
    row = result.fetchone()
    
    if not row or row[0] == 0:
        print("❌ NO OHLCV BARS FOUND")
        print("   Impact: Technical analysis strategies will not work")
        print("   Action: Run unified backfill to collect price history")
        return False
    
    print(f"✅ Found {row[0]} OHLCV bars:")
    print(f"   - Markets with bars: {row[1]}")
    print(f"   - Last bar: {row[2]}")
    
    return True


def verify_backfill_status(session):
    """Check the status of the running backfill test."""
    print("\n" + "="*60)
    print("BACKFILL TEST STATUS")
    print("="*60)
    
    # Check if backfill test has created recent data
    result = session.execute(text("""
        SELECT 
            COUNT(DISTINCT mfs.market_id) as markets_with_recent_factors,
            COUNT(DISTINCT tp.trader_id) as traders_discovered
        FROM market_factor_scores mfs
        FULL OUTER JOIN trader_profiles tp ON TRUE
        WHERE mfs.created_at > NOW() - INTERVAL '2 hours'
           OR tp.created_at > NOW() - INTERVAL '2 hours'
    """))
    
    row = result.fetchone()
    
    if row[0] > 0 or row[1] > 0:
        print(f"✅ Backfill test is actively populating data:")
        print(f"   - Markets with recent factors: {row[0]}")
        print(f"   - Traders discovered: {row[1]}")
    else:
        print("⚠️  No recent backfill activity detected")
        print("   The backfill test may have completed or not started yet")


def main():
    """Run all data completeness checks."""
    print("\n" + "="*60)
    print("DATA COMPLETENESS VERIFICATION")
    print("="*60)
    print("Checking data availability for recently integrated features...")
    
    database = get_database()
    
    results = {}
    
    with database.session() as session:
        # Run all verification checks
        results["ic_metrics"] = verify_ic_metrics(session)
        results["trader_profiles"] = verify_trader_profiles(session)
        results["factor_scores"] = verify_factor_scores(session)
        results["orderbook_snapshots"] = verify_orderbook_snapshots(session)
        results["ohlcv_bars"] = verify_ohlcv_bars(session)
        
        # Check backfill status
        verify_backfill_status(session)
    
    # Summary
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)
    
    critical_checks = ["ic_metrics", "trader_profiles", "factor_scores", "ohlcv_bars"]
    optional_checks = ["orderbook_snapshots"]
    
    critical_passed = sum(results[check] for check in critical_checks)
    optional_passed = sum(results[check] for check in optional_checks)
    
    print(f"Critical checks: {critical_passed}/{len(critical_checks)} passed")
    print(f"Optional checks: {optional_passed}/{len(optional_checks)} passed")
    
    if critical_passed == len(critical_checks):
        print("\n🎉 ALL CRITICAL CHECKS PASSED")
        print("System has sufficient data for recently integrated features")
        return 0
    elif critical_passed >= len(critical_checks) - 1:
        print("\n⚠️  MOSTLY COMPLETE")
        print("System can run with minor limitations")
        print("Recommendation: Complete the missing data before enabling features")
        return 0
    else:
        print("\n❌ INSUFFICIENT DATA")
        print("Action required: Run unified backfill to populate missing data")
        print("\nRun:")
        print("  python scripts/unified_backfill.py --stratified --limit 100 --days 30")
        return 1


if __name__ == "__main__":
    sys.exit(main())
