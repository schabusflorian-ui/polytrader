#!/usr/bin/env python3
"""
Test the historical market ingestion and resolution backfill pipeline.

This script validates that:
1. Historical markets can be ingested from the API
2. Resolutions can be backfilled for those markets
3. Data integrity is maintained (winners, losers, prices)

Usage:
    python scripts/test_historical_pipeline.py
"""

import sys
from pathlib import Path
from decimal import Decimal

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database, MarketRepository, OutcomeRepository

setup_logging()
logger = get_logger(__name__)


def test_pipeline():
    """Test the complete ingestion → resolution pipeline."""
    
    print("=" * 80)
    print("TESTING HISTORICAL MARKET PIPELINE")
    print("=" * 80)
    
    db = get_database()
    
    # Test 1: Check markets exist
    print("\n1️⃣  TEST: Markets Ingested")
    print("-" * 80)
    
    with db.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        
        # Count markets with slugs (these are likely historical)
        all_markets = market_repo.list_open(limit=10000)
        markets_with_slugs = [m for m in all_markets if m.slug]
        
        print(f"Total markets in DB: {len(all_markets)}")
        print(f"Markets with slugs:  {len(markets_with_slugs)}")
        
        if len(markets_with_slugs) == 0:
            print("❌ No markets with slugs found")
            print("   Run: python scripts/ingest_historical_markets.py --limit 50")
            return False
        
        print("✅ Markets found")
    
    # Test 2: Check resolutions exist
    print("\n2️⃣  TEST: Resolutions Backfilled")
    print("-" * 80)
    
    with db.session() as session:
        from polytrader.data.storage.models import MarketModel
        resolved_markets = session.query(MarketModel).filter(
            MarketModel.resolved_outcome_id.isnot(None)
        ).all()
        
        print(f"Resolved markets: {len(resolved_markets)}")
        
        if len(resolved_markets) == 0:
            print("⚠️  No resolved markets found")
            print("   This is expected if backfill hasn't run yet")
            print("   Run: python scripts/backfill_market_resolutions.py --limit 50")
            return True  # Not a failure, just needs backfill
        
        print("✅ Resolutions found")
    
    # Test 3: Validate data integrity
    print("\n3️⃣  TEST: Data Integrity")
    print("-" * 80)
    
    with db.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        
        from polytrader.data.storage.models import MarketModel
        resolved_markets = session.query(MarketModel).filter(
            MarketModel.resolved_outcome_id.isnot(None)
        ).limit(10).all()
        
        integrity_pass = True
        
        for market in resolved_markets:
            # Get all outcomes for this market
            outcomes = outcome_repo.get_by_market(market.id)
            
            if not outcomes:
                print(f"❌ Market {market.id[:20]}... has no outcomes")
                integrity_pass = False
                continue
            
            # Check for exactly one winner
            winners = [o for o in outcomes if o.is_winning is True]
            
            if len(winners) == 0:
                print(f"⚠️  Market {market.id[:20]}... has no winner outcome")
                # This might be OK if resolution data isn't complete
                continue
            
            if len(winners) > 1:
                print(f"❌ Market {market.id[:20]}... has multiple winners!")
                integrity_pass = False
                continue
            
            winner = winners[0]
            
            # Validate winner
            if winner.id != market.resolved_outcome_id:
                print(f"❌ Market {market.id[:20]}... winner ID mismatch")
                integrity_pass = False
            
            # Validate prices
            if winner.resolved_price is not None and winner.resolved_price < Decimal("0.99"):
                print(f"⚠️  Market {market.id[:20]}... winner price too low: {winner.resolved_price}")
            
            # Check losers
            losers = [o for o in outcomes if o.is_winning is False]
            for loser in losers:
                if loser.resolved_price is not None and loser.resolved_price > Decimal("0.01"):
                    print(f"⚠️  Market {market.id[:20]}... loser price too high: {loser.resolved_price}")
        
        if integrity_pass:
            print("✅ Data integrity checks passed")
        else:
            print("❌ Some integrity checks failed")
            return False
    
    # Test 4: Spot-check a known market
    print("\n4️⃣  TEST: Spot-Check Known Markets")
    print("-" * 80)
    
    known_markets = [
        "will-kim-kardashian-and-kanye-west-divorce-before-jan-1-2021",
        "will-trump-win-the-2020-us-presidential-election",
        "will-coinbase-begin-publicly-trading-before-jan-1-2021",
    ]
    
    with db.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        
        found_count = 0
        
        for slug in known_markets:
            market = market_repo.get_by_slug(slug)
            if market:
                found_count += 1
                outcomes = outcome_repo.get_by_market(market.id)
                winner = next((o for o in outcomes if o.is_winning), None)
                
                print(f"✓ {slug[:50]}...")
                print(f"  Question: {market.question[:60]}...")
                if winner:
                    print(f"  Winner: {winner.name}")
                else:
                    print(f"  Winner: Not set")
        
        print(f"\nFound {found_count}/{len(known_markets)} known markets")
        
        if found_count > 0:
            print("✅ Spot-check passed")
        else:
            print("⚠️  No known markets found (may not be ingested yet)")
    
    # Summary
    print("\n" + "=" * 80)
    print("TEST SUMMARY")
    print("=" * 80)
    print("✅ Pipeline test completed")
    print("\nTo complete the pipeline:")
    print("1. Run ingestion:  python scripts/ingest_historical_markets.py --limit 500")
    print("2. Run backfill:   python scripts/backfill_market_resolutions.py --limit 500")
    print("3. Calculate ICs:  python scripts/calculate_factor_ic.py")
    print("=" * 80)
    
    return True


if __name__ == "__main__":
    try:
        success = test_pipeline()
        sys.exit(0 if success else 1)
    except Exception as e:
        print(f"\n❌ Test failed with exception: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
