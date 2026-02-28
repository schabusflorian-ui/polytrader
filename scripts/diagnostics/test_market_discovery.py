#!/usr/bin/env python3
"""
Component Test: Market Discovery

Tests:
1. Gamma API connectivity
2. Markets table has data
3. Markets have outcomes
4. Market status distribution (open vs closed)
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from datetime import datetime, timedelta, timezone
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def test_database_connection():
    """Test database connectivity."""
    print("\n" + "=" * 60)
    print("1. DATABASE CONNECTION TEST")
    print("=" * 60)
    
    try:
        from sqlalchemy import text
        db = get_database()
        with db.session() as session:
            # Simple query to test connection
            result = session.execute(text("SELECT 1")).scalar()
            print(f"✓ Database connection successful")
            return True
    except Exception as e:
        print(f"✗ Database connection FAILED: {e}")
        return False


def test_markets_table():
    """Test markets table has data."""
    print("\n" + "=" * 60)
    print("2. MARKETS TABLE TEST")
    print("=" * 60)
    
    try:
        db = get_database()
        with db.session() as session:
            # Count total markets
            total_markets = session.query(MarketModel).count()
            print(f"Total markets in database: {total_markets}")
            
            if total_markets == 0:
                print("✗ CRITICAL: No markets in database!")
                print("  → Run market discovery: python scripts/core/start/initialize_database.py")
                return False
            
            # Count by status
            status_counts = {}
            for status in ['open', 'closed', 'resolved', 'pending']:
                count = session.query(MarketModel).filter(
                    MarketModel.status == status
                ).count()
                status_counts[status] = count
            
            print(f"\nMarket Status Distribution:")
            for status, count in status_counts.items():
                print(f"  {status}: {count}")
            
            open_count = status_counts.get('open', 0)
            if open_count == 0:
                print("\n✗ WARNING: No OPEN markets found!")
                print("  → Trading requires open markets")
                return False
            
            print(f"\n✓ Found {open_count} open markets")
            return True
            
    except Exception as e:
        print(f"✗ Markets table test FAILED: {e}")
        return False


def test_outcomes():
    """Test markets have outcomes."""
    print("\n" + "=" * 60)
    print("3. OUTCOMES TEST")
    print("=" * 60)
    
    try:
        db = get_database()
        with db.session() as session:
            # Count total outcomes
            total_outcomes = session.query(OutcomeModel).count()
            print(f"Total outcomes in database: {total_outcomes}")
            
            if total_outcomes == 0:
                print("✗ CRITICAL: No outcomes in database!")
                return False
            
            # Check markets with outcomes
            markets_with_outcomes = session.query(MarketModel).join(
                OutcomeModel, MarketModel.id == OutcomeModel.market_id
            ).distinct().count()
            
            total_markets = session.query(MarketModel).count()
            
            print(f"Markets with outcomes: {markets_with_outcomes} / {total_markets}")
            
            if markets_with_outcomes == 0:
                print("✗ CRITICAL: No markets have outcomes!")
                return False
            
            # Sample an open market with outcomes
            sample_market = session.query(MarketModel).filter(
                MarketModel.status == 'open'
            ).first()
            
            if sample_market:
                outcomes = session.query(OutcomeModel).filter(
                    OutcomeModel.market_id == sample_market.id
                ).all()
                
                print(f"\nSample Open Market:")
                print(f"  ID: {sample_market.id}")
                print(f"  Question: {sample_market.question[:80]}..." if len(sample_market.question) > 80 else f"  Question: {sample_market.question}")
                print(f"  Category: {sample_market.category}")
                print(f"  Liquidity: ${sample_market.liquidity:,.2f}" if sample_market.liquidity else "  Liquidity: N/A")
                print(f"  Volume 24h: ${sample_market.volume_24h:,.2f}" if sample_market.volume_24h else "  Volume 24h: N/A")
                print(f"  End Date: {sample_market.end_date}")
                print(f"  Outcomes ({len(outcomes)}):")
                for outcome in outcomes[:5]:  # Show first 5
                    print(f"    - {outcome.name}: ${outcome.price:.4f}" if outcome.price else f"    - {outcome.name}: N/A")
            
            print(f"\n✓ Outcomes are properly linked to markets")
            return True
            
    except Exception as e:
        print(f"✗ Outcomes test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_gamma_api():
    """Test Gamma API connectivity."""
    print("\n" + "=" * 60)
    print("4. GAMMA API CONNECTIVITY TEST")
    print("=" * 60)
    
    try:
        from polytrader.data.polymarket.gamma_client import GammaClient
        
        client = GammaClient()
        
        # Fetch a small number of markets (use correct parameters)
        markets = client.get_markets(limit=5)
        
        if markets:
            print(f"✓ Gamma API responding - fetched {len(markets)} markets")
            print(f"\nSample market from API:")
            sample = markets[0]
            print(f"  ID: {sample.get('id', 'N/A')}")
            question = sample.get('question', 'N/A')
            print(f"  Question: {question[:60]}..." if len(question) > 60 else f"  Question: {question}")
            return True
        else:
            print("✗ Gamma API returned no markets")
            return False
            
    except Exception as e:
        print(f"✗ Gamma API test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_market_freshness():
    """Test market data freshness."""
    print("\n" + "=" * 60)
    print("5. MARKET DATA FRESHNESS TEST")
    print("=" * 60)
    
    try:
        db = get_database()
        with db.session() as session:
            # Check when markets were last updated
            from sqlalchemy import func
            
            latest_update = session.query(
                func.max(MarketModel.updated_at)
            ).scalar()
            
            if latest_update:
                age = datetime.now(timezone.utc) - latest_update
                print(f"Latest market update: {latest_update}")
                print(f"Age: {age}")
                
                if age > timedelta(hours=1):
                    print(f"\n⚠ WARNING: Market data is {age.total_seconds() / 3600:.1f} hours old")
                    print("  → Consider running market discovery")
                else:
                    print(f"\n✓ Market data is fresh (< 1 hour old)")
            else:
                print("✗ No updated_at timestamps found")
            
            # Check recently discovered markets
            recent_threshold = datetime.now(timezone.utc) - timedelta(hours=24)
            recent_markets = session.query(MarketModel).filter(
                MarketModel.created_at >= recent_threshold
            ).count()
            
            print(f"\nMarkets discovered in last 24h: {recent_markets}")
            
            return True
            
    except Exception as e:
        print(f"✗ Freshness test FAILED: {e}")
        return False


def main():
    """Run all market discovery tests."""
    print("\n" + "=" * 60)
    print("MARKET DISCOVERY COMPONENT TEST")
    print("=" * 60)
    
    results = {
        "database_connection": test_database_connection(),
        "markets_table": test_markets_table(),
        "outcomes": test_outcomes(),
        "gamma_api": test_gamma_api(),
        "freshness": test_market_freshness(),
    }
    
    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    
    all_passed = True
    for test_name, passed in results.items():
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"  {test_name}: {status}")
        if not passed:
            all_passed = False
    
    print("\n" + "=" * 60)
    if all_passed:
        print("MARKET DISCOVERY: ALL TESTS PASSED")
    else:
        print("MARKET DISCOVERY: SOME TESTS FAILED")
        print("\nRecommended Actions:")
        if not results["database_connection"]:
            print("  1. Check database configuration in .env")
        if not results["markets_table"]:
            print("  2. Run: python scripts/core/start/initialize_database.py")
        if not results["gamma_api"]:
            print("  3. Check network connectivity to Polymarket API")
    print("=" * 60)
    
    return all_passed


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
