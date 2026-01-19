#!/usr/bin/env python3
"""
Test script for FactorRepository integration.

Tests:
1. Save market factors
2. Query market factors
3. Save daily factor returns
4. Query factor returns
5. Portfolio exposures
"""

import sys
from datetime import datetime, date, timedelta
from pathlib import Path
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.data.storage import get_database, FactorRepository, MarketRepository
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


def test_market_factors():
    """Test saving and retrieving market factors."""
    print("\n" + "="*60)
    print("TEST 1: Market Factor Scores")
    print("="*60)
    
    database = get_database()
    
    with database.session() as session:
        # Get a real market from the database
        from polytrader.data.storage.models import MarketModel
        markets = session.query(MarketModel).limit(5).all()
        
        if not markets:
            print("⚠️  No markets in database yet, using mock data")
            market_id = "test_market_123"
        else:
            market_id = markets[0].id
            print(f"✅ Using real market: {market_id}")
        
        factor_repo = FactorRepository(session)
        
        # Test 1: Save market factors
        print("\n📝 Saving market factors...")
        factors = {
            "liquidity_factor": 0.85,
            "volume_factor": 0.72,
            "momentum_factor": 0.43,
            "volatility_factor": 0.31,
            "composite_score": 0.67,
            "liquidity_percentile": 78.5,
            "volume_percentile": 65.2,
        }
        
        saved = factor_repo.save_market_factors(
            market_id=market_id,
            score_date=datetime.utcnow(),
            factors=factors,
            universe_size=100,
            calculation_version="1.0-test"
        )
        
        session.commit()
        
        print(f"✅ Saved factors for market {market_id}")
        print(f"   - Liquidity: {saved.liquidity_factor}")
        print(f"   - Momentum: {saved.momentum_factor}")
        print(f"   - Composite: {saved.composite_score}")
        
        # Test 2: Retrieve factors
        print("\n🔍 Retrieving market factors...")
        retrieved = factor_repo.get_market_factors(market_id)
        
        if retrieved:
            print(f"✅ Retrieved factors for market {market_id}")
            print(f"   - Score date: {retrieved.score_date}")
            print(f"   - Universe size: {retrieved.universe_size}")
        else:
            print("❌ Failed to retrieve factors")
            return False
        
        # Test 3: Query top composite scores
        print("\n📊 Querying top composite scores...")
        top_markets = factor_repo.get_top_composite_scores(limit=5)
        print(f"✅ Found {len(top_markets)} markets with composite scores")
        for i, market in enumerate(top_markets[:3], 1):
            print(f"   {i}. Market {market.market_id}: {market.composite_score:.3f}")
        
        return True


def test_daily_factor_returns():
    """Test saving and retrieving daily factor returns."""
    print("\n" + "="*60)
    print("TEST 2: Daily Factor Returns")
    print("="*60)
    
    database = get_database()
    
    with database.session() as session:
        factor_repo = FactorRepository(session)
        
        # Test: Save daily returns
        print("\n📝 Saving daily factor returns...")
        today = date.today()
        
        returns = {
            "mkt_rf": 0.012,  # Market excess return
            "liq": 0.008,     # Liquidity factor
            "mom": 0.015,     # Momentum factor
            "vol_factor": -0.003,  # Volume factor
            "politics": 0.005,
            "crypto": 0.018,
        }
        
        saved = factor_repo.save_daily_factor_returns(
            return_date=today,
            factor_returns=returns,
            universe_size=100,
            calculation_method="long_short_terciles"
        )
        
        session.commit()
        
        print(f"✅ Saved factor returns for {today}")
        print(f"   - Market RF: {saved.mkt_rf:.4f}")
        print(f"   - Momentum: {saved.mom:.4f}")
        print(f"   - Crypto: {saved.crypto:.4f}")
        
        # Test: Retrieve returns
        print("\n🔍 Retrieving factor returns...")
        start_date = today - timedelta(days=7)
        returns_list = factor_repo.get_factor_returns(
            start_date=start_date,
            end_date=today
        )
        
        print(f"✅ Retrieved {len(returns_list)} days of factor returns")
        for ret in returns_list[-3:]:
            print(f"   {ret.return_date}: MKT={ret.mkt_rf:.4f}, MOM={ret.mom:.4f}")
        
        return True


def test_portfolio_exposures():
    """Test portfolio factor exposures."""
    print("\n" + "="*60)
    print("TEST 3: Portfolio Factor Exposures")
    print("="*60)
    
    database = get_database()
    
    with database.session() as session:
        factor_repo = FactorRepository(session)
        
        # Test: Save portfolio exposure
        print("\n📝 Saving portfolio exposures...")
        
        exposures = {
            "avg_liquidity_score": 0.75,
            "avg_momentum_score": 0.42,
            "liquidity_tilt": 0.15,
            "momentum_tilt": -0.08,
            "politics_exposure": 0.35,
            "crypto_exposure": 0.45,
            "position_count": 25,
            "total_notional": 50000.0,
            "estimated_beta": 0.85,
            "estimated_alpha": 0.05,
        }
        
        saved = factor_repo.save_portfolio_factor_exposure(
            portfolio_id=None,
            strategy_name="test_momentum_strategy",
            snapshot_date=datetime.utcnow(),
            exposures=exposures
        )
        
        session.commit()
        
        print(f"✅ Saved portfolio exposures for test_momentum_strategy")
        print(f"   - Liquidity tilt: {saved.liquidity_tilt:.3f}")
        print(f"   - Momentum tilt: {saved.momentum_tilt:.3f}")
        print(f"   - Estimated beta: {saved.estimated_beta:.3f}")
        
        # Test: Retrieve exposure
        print("\n🔍 Retrieving portfolio exposures...")
        retrieved = factor_repo.get_portfolio_exposure(
            strategy_name="test_momentum_strategy"
        )
        
        if retrieved:
            print(f"✅ Retrieved exposures for test_momentum_strategy")
            print(f"   - Position count: {retrieved.position_count}")
            print(f"   - Total notional: ${retrieved.total_notional:,.0f}")
        else:
            print("❌ Failed to retrieve exposures")
            return False
        
        return True


def main():
    """Run all tests."""
    print("\n" + "="*60)
    print("FACTORREPOSITORY INTEGRATION TEST")
    print("="*60)
    print("Testing database integration with real PostgreSQL")
    print()
    
    results = []
    
    try:
        # Test 1: Market factors
        results.append(("Market Factors", test_market_factors()))
        
        # Test 2: Daily returns
        results.append(("Daily Returns", test_daily_factor_returns()))
        
        # Test 3: Portfolio exposures
        results.append(("Portfolio Exposures", test_portfolio_exposures()))
        
    except Exception as e:
        print(f"\n❌ Test failed with error: {e}")
        import traceback
        traceback.print_exc()
        return 1
    
    # Print summary
    print("\n" + "="*60)
    print("TEST SUMMARY")
    print("="*60)
    
    for test_name, passed in results:
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{status}: {test_name}")
    
    all_passed = all(result[1] for result in results)
    
    if all_passed:
        print("\n🎉 All tests passed! FactorRepository is working correctly.")
        return 0
    else:
        print("\n⚠️  Some tests failed. Check output above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
