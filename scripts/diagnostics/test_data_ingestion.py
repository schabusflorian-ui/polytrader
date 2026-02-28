#!/usr/bin/env python3
"""
Component Test: Data Ingestion

Tests:
1. OHLCV bars table - check for recent data
2. Orderbook snapshots - check for recent data
3. Data freshness for open markets
4. Data coverage statistics
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from datetime import datetime, timedelta, timezone
from sqlalchemy import text, func
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def test_ohlcv_data():
    """Test OHLCV bars table for recent data."""
    print("\n" + "=" * 60)
    print("1. OHLCV BARS TEST")
    print("=" * 60)
    
    try:
        db = get_database()
        with db.session() as session:
            # Check if ohlcv_bars table exists and has data
            result = session.execute(text("""
                SELECT COUNT(*) as total,
                       MAX(timestamp) as latest,
                       MIN(timestamp) as earliest
                FROM ohlcv_bars
            """)).fetchone()
            
            total_bars = result[0]
            latest_bar = result[1]
            earliest_bar = result[2]
            
            print(f"Total OHLCV bars: {total_bars:,}")
            
            if total_bars == 0:
                print("\n✗ CRITICAL: No OHLCV data in database!")
                print("  → Strategies need OHLCV data to generate signals")
                print("  → Run: python scripts/core/start/start_realtime_collection.py --all")
                return False, {"total": 0, "latest": None}
            
            print(f"Earliest bar: {earliest_bar}")
            print(f"Latest bar: {latest_bar}")
            
            # Calculate age of latest data
            if latest_bar:
                age = datetime.now(timezone.utc) - latest_bar
                age_hours = age.total_seconds() / 3600
                print(f"Data age: {age_hours:.1f} hours")
                
                if age_hours > 1:
                    print(f"\n⚠ WARNING: OHLCV data is {age_hours:.1f} hours old!")
                    print("  → Real-time collection may not be running")
                    print("  → Run: python scripts/core/start/start_realtime_collection.py --all")
                else:
                    print(f"\n✓ OHLCV data is fresh (< 1 hour old)")
            
            # Check bars in different time windows
            print("\nOHLCV bars by time window:")
            for hours, label in [(1, "Last 1 hour"), (24, "Last 24 hours"), (168, "Last 7 days")]:
                since = datetime.now(timezone.utc) - timedelta(hours=hours)
                count = session.execute(text("""
                    SELECT COUNT(*) FROM ohlcv_bars WHERE timestamp >= :since
                """), {"since": since}).scalar()
                print(f"  {label}: {count:,} bars")
            
            # Check by timeframe
            print("\nOHLCV bars by timeframe:")
            timeframe_counts = session.execute(text("""
                SELECT timeframe, COUNT(*) as count
                FROM ohlcv_bars
                GROUP BY timeframe
                ORDER BY count DESC
            """)).fetchall()
            
            for tf, count in timeframe_counts:
                print(f"  {tf}: {count:,} bars")
            
            return total_bars > 0, {"total": total_bars, "latest": latest_bar}
            
    except Exception as e:
        print(f"✗ OHLCV test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False, {"total": 0, "latest": None, "error": str(e)}


def test_orderbook_data():
    """Test orderbook snapshots table for recent data."""
    print("\n" + "=" * 60)
    print("2. ORDERBOOK SNAPSHOTS TEST")
    print("=" * 60)
    
    try:
        db = get_database()
        with db.session() as session:
            # Check if orderbook_snapshots table exists and has data
            result = session.execute(text("""
                SELECT COUNT(*) as total,
                       MAX(timestamp) as latest,
                       MIN(timestamp) as earliest
                FROM orderbook_snapshots
            """)).fetchone()
            
            total_snapshots = result[0]
            latest_snapshot = result[1]
            earliest_snapshot = result[2]
            
            print(f"Total orderbook snapshots: {total_snapshots:,}")
            
            if total_snapshots == 0:
                print("\n⚠ WARNING: No orderbook data in database")
                print("  → Some strategies require orderbook data")
                print("  → Run: python scripts/core/start/start_orderbook_collection.py --mode snapshot")
                return False, {"total": 0, "latest": None}
            
            print(f"Earliest snapshot: {earliest_snapshot}")
            print(f"Latest snapshot: {latest_snapshot}")
            
            # Calculate age of latest data
            if latest_snapshot:
                age = datetime.now(timezone.utc) - latest_snapshot
                age_hours = age.total_seconds() / 3600
                print(f"Data age: {age_hours:.1f} hours")
                
                if age_hours > 1:
                    print(f"\n⚠ WARNING: Orderbook data is {age_hours:.1f} hours old!")
                else:
                    print(f"\n✓ Orderbook data is fresh (< 1 hour old)")
            
            # Check snapshots in different time windows
            print("\nOrderbook snapshots by time window:")
            for hours, label in [(1, "Last 1 hour"), (24, "Last 24 hours"), (168, "Last 7 days")]:
                since = datetime.now(timezone.utc) - timedelta(hours=hours)
                count = session.execute(text("""
                    SELECT COUNT(*) FROM orderbook_snapshots WHERE timestamp >= :since
                """), {"since": since}).scalar()
                print(f"  {label}: {count:,} snapshots")
            
            return total_snapshots > 0, {"total": total_snapshots, "latest": latest_snapshot}
            
    except Exception as e:
        print(f"✗ Orderbook test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False, {"total": 0, "latest": None, "error": str(e)}


def test_data_coverage():
    """Test data coverage for open markets."""
    print("\n" + "=" * 60)
    print("3. DATA COVERAGE FOR OPEN MARKETS")
    print("=" * 60)
    
    try:
        db = get_database()
        with db.session() as session:
            # Get count of open markets
            open_markets_count = session.query(MarketModel).filter(
                MarketModel.status == 'open'
            ).count()
            
            print(f"Total open markets: {open_markets_count:,}")
            
            # Count open markets with OHLCV data (last 7 days)
            since = datetime.now(timezone.utc) - timedelta(days=7)
            markets_with_ohlcv = session.execute(text("""
                SELECT COUNT(DISTINCT market_id) 
                FROM ohlcv_bars 
                WHERE timestamp >= :since
            """), {"since": since}).scalar()
            
            print(f"Markets with OHLCV (7d): {markets_with_ohlcv:,}")
            
            # Count open markets with orderbook data (last 7 days)
            markets_with_orderbook = session.execute(text("""
                SELECT COUNT(DISTINCT market_id) 
                FROM orderbook_snapshots 
                WHERE timestamp >= :since
            """), {"since": since}).scalar()
            
            print(f"Markets with orderbook (7d): {markets_with_orderbook:,}")
            
            # Calculate coverage percentages
            ohlcv_coverage = (markets_with_ohlcv / open_markets_count * 100) if open_markets_count > 0 else 0
            orderbook_coverage = (markets_with_orderbook / open_markets_count * 100) if open_markets_count > 0 else 0
            
            print(f"\nCoverage:")
            print(f"  OHLCV: {ohlcv_coverage:.1f}%")
            print(f"  Orderbook: {orderbook_coverage:.1f}%")
            
            if ohlcv_coverage < 10:
                print(f"\n✗ CRITICAL: Very low OHLCV coverage ({ohlcv_coverage:.1f}%)")
                print("  → Most markets don't have price history")
                print("  → Signal generation will fail for these markets")
            elif ohlcv_coverage < 50:
                print(f"\n⚠ WARNING: Low OHLCV coverage ({ohlcv_coverage:.1f}%)")
            else:
                print(f"\n✓ Good OHLCV coverage ({ohlcv_coverage:.1f}%)")
            
            return ohlcv_coverage >= 10, {
                "open_markets": open_markets_count,
                "markets_with_ohlcv": markets_with_ohlcv,
                "markets_with_orderbook": markets_with_orderbook,
                "ohlcv_coverage": ohlcv_coverage,
                "orderbook_coverage": orderbook_coverage,
            }
            
    except Exception as e:
        print(f"✗ Coverage test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False, {"error": str(e)}


def test_sample_market_data():
    """Test data availability for a sample open market."""
    print("\n" + "=" * 60)
    print("4. SAMPLE MARKET DATA TEST")
    print("=" * 60)
    
    try:
        db = get_database()
        with db.session() as session:
            # Find an open market with good liquidity
            sample_market = session.query(MarketModel).filter(
                MarketModel.status == 'open',
                MarketModel.liquidity > 1000  # At least $1000 liquidity
            ).order_by(MarketModel.volume_24h.desc()).first()
            
            if not sample_market:
                print("⚠ No suitable open market found for testing")
                return True, {}
            
            print(f"Sample Market:")
            print(f"  ID: {sample_market.id}")
            question = sample_market.question
            print(f"  Question: {question[:70]}..." if len(question) > 70 else f"  Question: {question}")
            print(f"  Liquidity: ${sample_market.liquidity:,.2f}" if sample_market.liquidity else "  Liquidity: N/A")
            print(f"  Volume 24h: ${sample_market.volume_24h:,.2f}" if sample_market.volume_24h else "  Volume 24h: N/A")
            
            # Check OHLCV bars for this market
            since = datetime.now(timezone.utc) - timedelta(days=7)
            ohlcv_count = session.execute(text("""
                SELECT COUNT(*) FROM ohlcv_bars 
                WHERE market_id = :market_id AND timestamp >= :since
            """), {"market_id": sample_market.id, "since": since}).scalar()
            
            print(f"\n  OHLCV bars (7d): {ohlcv_count}")
            
            # Get latest OHLCV bar
            latest_ohlcv = session.execute(text("""
                SELECT timestamp, open, high, low, close, volume, timeframe
                FROM ohlcv_bars 
                WHERE market_id = :market_id
                ORDER BY timestamp DESC
                LIMIT 1
            """), {"market_id": sample_market.id}).fetchone()
            
            if latest_ohlcv:
                print(f"  Latest OHLCV: {latest_ohlcv[0]} ({latest_ohlcv[6]})")
                print(f"    OHLC: {latest_ohlcv[1]:.4f}/{latest_ohlcv[2]:.4f}/{latest_ohlcv[3]:.4f}/{latest_ohlcv[4]:.4f}")
            else:
                print("  Latest OHLCV: NONE - no price history!")
            
            # Check orderbook snapshots for this market
            orderbook_count = session.execute(text("""
                SELECT COUNT(*) FROM orderbook_snapshots 
                WHERE market_id = :market_id AND timestamp >= :since
            """), {"market_id": sample_market.id, "since": since}).scalar()
            
            print(f"\n  Orderbook snapshots (7d): {orderbook_count}")
            
            # Get latest orderbook snapshot
            latest_orderbook = session.execute(text("""
                SELECT timestamp, best_bid_price, best_ask_price, spread, midpoint
                FROM orderbook_snapshots 
                WHERE market_id = :market_id
                ORDER BY timestamp DESC
                LIMIT 1
            """), {"market_id": sample_market.id}).fetchone()
            
            if latest_orderbook:
                print(f"  Latest orderbook: {latest_orderbook[0]}")
                print(f"    Bid/Ask: {latest_orderbook[1]:.4f}/{latest_orderbook[2]:.4f}")
                print(f"    Spread: {latest_orderbook[3]:.4f}, Midpoint: {latest_orderbook[4]:.4f}")
            else:
                print("  Latest orderbook: NONE")
            
            has_data = ohlcv_count > 0
            if not has_data:
                print("\n✗ Sample market has no OHLCV data!")
                print("  → This market cannot generate signals")
            else:
                print("\n✓ Sample market has data")
            
            return has_data, {
                "market_id": sample_market.id,
                "ohlcv_count": ohlcv_count,
                "orderbook_count": orderbook_count,
            }
            
    except Exception as e:
        print(f"✗ Sample market test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False, {"error": str(e)}


def test_data_freshness_view():
    """Test the data_freshness database view if it exists."""
    print("\n" + "=" * 60)
    print("5. DATA FRESHNESS VIEW")
    print("=" * 60)
    
    try:
        db = get_database()
        with db.session() as session:
            # Try to query the data_freshness view
            try:
                result = session.execute(text("""
                    SELECT * FROM data_freshness
                """)).fetchall()
                
                print("Data freshness metrics:")
                for row in result:
                    print(f"  {row}")
                
                return True, {"view_exists": True}
                
            except Exception as view_error:
                if "does not exist" in str(view_error).lower():
                    print("⚠ data_freshness view does not exist")
                    print("  → This is optional, data tests still valid")
                    return True, {"view_exists": False}
                raise
            
    except Exception as e:
        print(f"✗ Data freshness view test FAILED: {e}")
        return True, {"view_exists": False, "error": str(e)}


def main():
    """Run all data ingestion tests."""
    print("\n" + "=" * 60)
    print("DATA INGESTION COMPONENT TEST")
    print("=" * 60)
    
    ohlcv_ok, ohlcv_stats = test_ohlcv_data()
    orderbook_ok, orderbook_stats = test_orderbook_data()
    coverage_ok, coverage_stats = test_data_coverage()
    sample_ok, sample_stats = test_sample_market_data()
    freshness_ok, freshness_stats = test_data_freshness_view()
    
    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    
    results = {
        "OHLCV Data": ohlcv_ok,
        "Orderbook Data": orderbook_ok,
        "Data Coverage": coverage_ok,
        "Sample Market Data": sample_ok,
    }
    
    all_critical_passed = ohlcv_ok  # OHLCV is most critical
    
    for test_name, passed in results.items():
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"  {test_name}: {status}")
    
    print("\n" + "=" * 60)
    if all_critical_passed:
        print("DATA INGESTION: OHLCV DATA EXISTS")
        if not ohlcv_stats.get("latest") or (datetime.now(timezone.utc) - ohlcv_stats.get("latest", datetime.now(timezone.utc))).total_seconds() > 3600:
            print("\n⚠ BUT: Data may be stale - check collection scripts")
    else:
        print("DATA INGESTION: CRITICAL ISSUES FOUND")
        print("\n" + "=" * 60)
        print("RECOMMENDED ACTIONS:")
        print("=" * 60)
        if not ohlcv_ok:
            print("\n1. Start real-time OHLCV collection:")
            print("   python scripts/core/start/start_realtime_collection.py --all --ohlcv-interval 5")
            print("\n2. Or run a historical backfill:")
            print("   python scripts/backfill_ohlcv.py --days 7")
        if not orderbook_ok:
            print("\n3. Start orderbook collection (optional but recommended):")
            print("   python scripts/core/start/start_orderbook_collection.py --mode snapshot --interval 300")
    print("=" * 60)
    
    return all_critical_passed


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
