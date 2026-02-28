#!/usr/bin/env python3
"""
Component Test: Market Filter

Tests:
1. Market filter threshold configuration
2. Markets before vs after filtering
3. Filter impact analysis
4. Liquidity tier distribution
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def test_filter_configuration():
    """Test market filter configuration."""
    print("\n" + "=" * 60)
    print("1. FILTER CONFIGURATION TEST")
    print("=" * 60)
    
    try:
        from polytrader.signals.polymarket.market_filter import MarketFilter
        from polytrader.core.threshold_config import load_strategy_thresholds
        
        # Load threshold config
        try:
            thresholds = load_strategy_thresholds()
            market_filter_config = thresholds.get("market_filter", {})
            print("Market Filter Thresholds (from config/strategy_thresholds.yaml):")
            for key, value in market_filter_config.items():
                print(f"  {key}: {value}")
        except Exception as e:
            print(f"⚠ Could not load threshold config: {e}")
            market_filter_config = {}
        
        # Show default values used
        db = get_database()
        mf = MarketFilter(db)
        
        print("\nMarket Filter Defaults:")
        print(f"  min_liquidity: ${1000}")
        print(f"  min_volume_24h: ${100}")
        print(f"  min_time_to_close_hours: 0.5")
        print(f"  max_time_to_close_hours: 720")
        
        return True
        
    except Exception as e:
        print(f"✗ Configuration test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_open_markets_basic():
    """Count open markets that pass basic filters."""
    print("\n" + "=" * 60)
    print("2. OPEN MARKETS BASIC FILTER TEST")
    print("=" * 60)
    
    try:
        db = get_database()
        with db.session() as session:
            from sqlalchemy import text
            
            # Total open markets
            total_open = session.query(MarketModel).filter(
                MarketModel.status == 'open'
            ).count()
            print(f"Total open markets: {total_open:,}")
            
            # Filter step by step
            print("\nFilter Impact Analysis:")
            
            # 1. Status = open (baseline)
            print(f"\n  1. Status = 'open': {total_open:,}")
            
            # 2. Has liquidity data
            with_liquidity = session.query(MarketModel).filter(
                MarketModel.status == 'open',
                MarketModel.liquidity.isnot(None),
                MarketModel.liquidity > 0
            ).count()
            print(f"  2. + Has liquidity > 0: {with_liquidity:,} ({with_liquidity/total_open*100:.1f}%)")
            
            # 3. Meets min liquidity ($1000)
            min_liquidity = 1000
            meets_liquidity = session.query(MarketModel).filter(
                MarketModel.status == 'open',
                MarketModel.liquidity >= min_liquidity
            ).count()
            print(f"  3. + Liquidity >= ${min_liquidity}: {meets_liquidity:,} ({meets_liquidity/total_open*100:.1f}%)")
            
            # 4. Has volume data
            with_volume = session.query(MarketModel).filter(
                MarketModel.status == 'open',
                MarketModel.liquidity >= min_liquidity,
                MarketModel.volume_24h.isnot(None),
                MarketModel.volume_24h > 0
            ).count()
            print(f"  4. + Has volume_24h > 0: {with_volume:,} ({with_volume/total_open*100:.1f}%)")
            
            # 5. Meets min volume ($100)
            min_volume = 100
            meets_volume = session.query(MarketModel).filter(
                MarketModel.status == 'open',
                MarketModel.liquidity >= min_liquidity,
                MarketModel.volume_24h >= min_volume
            ).count()
            print(f"  5. + Volume >= ${min_volume}: {meets_volume:,} ({meets_volume/total_open*100:.1f}%)")
            
            # 6. Has end_date (for time to close check)
            now = datetime.now(timezone.utc)
            min_end = now + timedelta(hours=0.5)  # Min 30 minutes to close
            max_end = now + timedelta(hours=720)  # Max 30 days to close
            
            has_end_date = session.query(MarketModel).filter(
                MarketModel.status == 'open',
                MarketModel.liquidity >= min_liquidity,
                MarketModel.volume_24h >= min_volume,
                MarketModel.end_date.isnot(None)
            ).count()
            print(f"  6. + Has end_date: {has_end_date:,} ({has_end_date/total_open*100:.1f}%)")
            
            # 7. End date in range
            in_time_range = session.query(MarketModel).filter(
                MarketModel.status == 'open',
                MarketModel.liquidity >= min_liquidity,
                MarketModel.volume_24h >= min_volume,
                MarketModel.end_date >= min_end,
                MarketModel.end_date <= max_end
            ).count()
            print(f"  7. + End date in valid range: {in_time_range:,} ({in_time_range/total_open*100:.1f}%)")
            
            # Final filterable count
            print(f"\n✓ Markets passing basic filters: {in_time_range:,}")
            
            if in_time_range == 0:
                # Check why - which filter eliminates everything?
                print("\n⚠ No markets pass all filters!")
                print("  Likely issues:")
                if meets_liquidity == 0:
                    print("  → No markets have enough liquidity")
                if meets_volume == 0:
                    print("  → No markets have enough volume")
                if has_end_date == 0:
                    print("  → No markets have end_date set")
                return False
            
            return True
            
    except Exception as e:
        print(f"✗ Basic filter test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_market_filter_direct():
    """Test MarketFilter.filter_markets() directly."""
    print("\n" + "=" * 60)
    print("3. DIRECT MARKET FILTER TEST")
    print("=" * 60)
    
    try:
        from polytrader.signals.polymarket.market_filter import MarketFilter
        from polytrader.core.models_polymarket import Market, MarketStatus
        from polytrader.data.storage.repositories import MarketRepository
        
        db = get_database()
        mf = MarketFilter(db)
        
        # Get some open markets from database
        with db.session() as session:
            market_repo = MarketRepository(session)
            db_markets = market_repo.list_open(limit=100)
            
            if not db_markets:
                print("✗ No open markets found in database")
                return False
            
            print(f"Loaded {len(db_markets)} open markets for testing")
            
            # Convert to Market domain objects
            markets = []
            for db_market in db_markets:
                market = Market(
                    id=db_market.id,
                    slug=db_market.slug or "",
                    question=db_market.question or "",
                    description=db_market.description or "",
                    category=db_market.category,
                    status=MarketStatus(db_market.status) if db_market.status else MarketStatus.OPEN,
                    start_date=db_market.start_date,
                    end_date=db_market.end_date,
                    resolution_date=db_market.resolution_date,
                    volume_total=db_market.volume_total,
                    volume_24h=db_market.volume_24h,
                    liquidity=db_market.liquidity,
                )
                markets.append(market)
        
        # Apply filter with default settings
        print("\nApplying MarketFilter.filter_markets() with defaults...")
        filtered = mf.filter_markets(markets)
        
        print(f"\n  Input markets: {len(markets)}")
        print(f"  After filtering: {len(filtered)}")
        print(f"  Filtered out: {len(markets) - len(filtered)} ({(1 - len(filtered)/len(markets))*100:.1f}%)")
        
        if len(filtered) > 0:
            print(f"\n✓ {len(filtered)} markets pass default filters")
            
            # Show sample filtered markets
            print("\nSample filtered markets:")
            for market in filtered[:3]:
                print(f"  - {market.question[:50]}...")
                print(f"    Liquidity: ${market.liquidity:,.2f}" if market.liquidity else "    Liquidity: N/A")
                print(f"    End date: {market.end_date}")
        else:
            print("\n✗ No markets passed the filter!")
            print("  → Check filter thresholds in config/strategy_thresholds.yaml")
            return False
        
        return True
        
    except Exception as e:
        print(f"✗ Direct filter test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_liquidity_tiers():
    """Test liquidity tier distribution."""
    print("\n" + "=" * 60)
    print("4. LIQUIDITY TIER DISTRIBUTION TEST")
    print("=" * 60)
    
    try:
        db = get_database()
        with db.session() as session:
            from sqlalchemy import text, case
            
            # Liquidity tier thresholds
            # HIGH: $50k+
            # MEDIUM: $5k-$50k
            # LOW: $500-$5k
            # FILTER: <$500
            
            total_open = session.query(MarketModel).filter(
                MarketModel.status == 'open'
            ).count()
            
            high_tier = session.query(MarketModel).filter(
                MarketModel.status == 'open',
                MarketModel.liquidity >= 50000
            ).count()
            
            medium_tier = session.query(MarketModel).filter(
                MarketModel.status == 'open',
                MarketModel.liquidity >= 5000,
                MarketModel.liquidity < 50000
            ).count()
            
            low_tier = session.query(MarketModel).filter(
                MarketModel.status == 'open',
                MarketModel.liquidity >= 500,
                MarketModel.liquidity < 5000
            ).count()
            
            filter_tier = session.query(MarketModel).filter(
                MarketModel.status == 'open',
                MarketModel.liquidity < 500
            ).count()
            
            no_liquidity = session.query(MarketModel).filter(
                MarketModel.status == 'open',
                MarketModel.liquidity.is_(None)
            ).count()
            
            print("Liquidity Tier Distribution (open markets):")
            print(f"  HIGH (≥$50k):     {high_tier:>6,} ({high_tier/total_open*100:.1f}%)")
            print(f"  MEDIUM ($5k-$50k): {medium_tier:>6,} ({medium_tier/total_open*100:.1f}%)")
            print(f"  LOW ($500-$5k):    {low_tier:>6,} ({low_tier/total_open*100:.1f}%)")
            print(f"  FILTER (<$500):    {filter_tier:>6,} ({filter_tier/total_open*100:.1f}%)")
            print(f"  No data:           {no_liquidity:>6,} ({no_liquidity/total_open*100:.1f}%)")
            print(f"  ---")
            print(f"  Total:             {total_open:>6,}")
            
            tradeable = high_tier + medium_tier + low_tier
            print(f"\n✓ Tradeable markets (HIGH+MEDIUM+LOW): {tradeable:,}")
            
            if tradeable == 0:
                print("\n✗ No tradeable markets!")
                return False
            
            return True
            
    except Exception as e:
        print(f"✗ Liquidity tier test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Run all market filter tests."""
    print("\n" + "=" * 60)
    print("MARKET FILTER COMPONENT TEST")
    print("=" * 60)
    
    results = {
        "Filter Configuration": test_filter_configuration(),
        "Basic Filters": test_open_markets_basic(),
        "Direct Filter": test_market_filter_direct(),
        "Liquidity Tiers": test_liquidity_tiers(),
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
        print("MARKET FILTER: ALL TESTS PASSED")
    else:
        print("MARKET FILTER: SOME TESTS FAILED")
        print("\nPotential Issues:")
        print("  - Filter thresholds may be too restrictive")
        print("  - Market data (liquidity, volume) may be missing or stale")
        print("  - Check config/strategy_thresholds.yaml")
    print("=" * 60)
    
    return all_passed


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
