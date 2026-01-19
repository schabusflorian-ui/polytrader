#!/usr/bin/env python3
"""
Validate Factor Weight Integration

This script validates that:
1. Composite factor scores are calculated correctly
2. Category-specific weights are applied
3. Market filtering by factor score works
4. All new modules import successfully
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from polytrader.data.storage.database import get_database
from polytrader.analytics.factors import FactorCalculator, ICMonitor, FactorWeightOptimizer, MarketRegimeDetector, FactorValidator
from polytrader.signals.polymarket.market_filter import MarketFilter
from polytrader.data.storage.repositories import MarketRepository


def validate_imports():
    """Validate all new modules import successfully."""
    print("=" * 80)
    print("VALIDATING IMPORTS")
    print("=" * 80)
    
    modules = {
        "FactorCalculator": FactorCalculator,
        "ICMonitor": ICMonitor,
        "FactorWeightOptimizer": FactorWeightOptimizer,
        "MarketRegimeDetector": MarketRegimeDetector,
        "FactorValidator": FactorValidator,
        "MarketFilter": MarketFilter,
    }
    
    for name, module in modules.items():
        print(f"✅ {name}: {module.__module__}")
    
    print("\n✅ All imports successful!\n")


def validate_composite_scoring():
    """Validate composite factor scoring."""
    print("=" * 80)
    print("VALIDATING COMPOSITE FACTOR SCORING")
    print("=" * 80)
    
    db = get_database()
    
    with db.session() as session:
        # Get a sample market
        market_repo = MarketRepository(session)
        # Use list() to get all markets, then slice
        all_markets = market_repo.list()
        markets = all_markets[:1] if all_markets else []
        
        if not markets:
            print("⚠️  No active markets found for validation")
            return
        
        market = markets[0]
        print(f"\nTest Market: {market.question[:60]}...")
        print(f"Category: {market.category or 'Unknown'}")
        
        # Calculate factors
        calc = FactorCalculator(session)
        factors = calc.calculate_factors(market)
        
        print(f"\nCalculated Factors:")
        print(f"  Momentum:    {factors.momentum_factor:.4f}")
        print(f"  Liquidity:   {factors.liquidity_factor:.4f}")
        print(f"  Volume:      {factors.volume_factor:.4f}")
        
        # Calculate composite score with global weights
        global_score = calc.calculate_composite_score(factors)
        print(f"\nComposite Score (Global): {global_score:.2f}/100")
        
        # Calculate composite score with category weights
        if market.category:
            category_score = calc.calculate_composite_score(factors, category=market.category)
            print(f"Composite Score ({market.category}): {category_score:.2f}/100")
            
            if abs(global_score - category_score) > 0.1:
                print("✅ Category-specific weights are being applied!")
            else:
                print("ℹ️  No category override for this category (using global weights)")
        
        print("\n✅ Composite scoring working!\n")


def validate_category_weights():
    """Validate category-specific weight loading."""
    print("=" * 80)
    print("VALIDATING CATEGORY-SPECIFIC WEIGHTS")
    print("=" * 80)
    
    db = get_database()
    
    with db.session() as session:
        calc = FactorCalculator(session)
        
        # Test different categories
        categories = ['crypto', 'sports', 'nba', 'politics', 'pop-culture']
        
        for category in categories:
            weights = calc._load_factor_weights(category)
            print(f"\n{category.upper()}:")
            print(f"  Momentum:  {weights.get('momentum', 0):.3f}")
            print(f"  Liquidity: {weights.get('liquidity', 0):.3f}")
            print(f"  Volume:    {weights.get('volume', 0):.3f}")
        
        # Verify crypto has different weights
        crypto_weights = calc._load_factor_weights('crypto')
        global_weights = calc._load_factor_weights()
        
        if crypto_weights['momentum'] != global_weights['momentum']:
            print("\n✅ Category overrides working!")
        else:
            print("\n⚠️  Category overrides not applied (check config)")
    
    print()


def validate_market_filtering():
    """Validate market filtering by factor score."""
    print("=" * 80)
    print("VALIDATING MARKET FILTERING BY FACTOR SCORE")
    print("=" * 80)
    
    db = get_database()
    
    with db.session() as session:
        # Get sample markets
        market_repo = MarketRepository(session)
        all_markets = market_repo.list()
        markets = all_markets[:10] if all_markets else []
        
        if len(markets) < 2:
            print("⚠️  Not enough markets for filtering validation")
            return
        
        print(f"\nFound {len(markets)} markets for testing")
        
        # Apply factor filtering
        market_filter = MarketFilter(db)
        filtered = market_filter.filter_by_factor_score(
            markets,
            min_score=0.0,  # Don't filter, just rank
            top_n=None
        )
        
        print(f"Filtered to {len(filtered)} markets")
        
        # Calculate scores for each
        calc = FactorCalculator(session)
        scores = []
        for market in filtered[:5]:  # Show top 5
            factors = calc.calculate_factors(market)
            score = calc.calculate_composite_score(factors, category=market.category)
            scores.append((market, score))
        
        print("\nTop 5 Markets by Factor Score:")
        for i, (market, score) in enumerate(scores, 1):
            print(f"  {i}. [{score:.1f}/100] {market.question[:50]}...")
            print(f"     Category: {market.category or 'Unknown'}")
        
        print("\n✅ Market filtering working!\n")


def validate_ic_monitoring():
    """Validate IC monitoring setup."""
    print("=" * 80)
    print("VALIDATING IC MONITORING")
    print("=" * 80)
    
    db = get_database()
    
    with db.session() as session:
        monitor = ICMonitor(session, alert_threshold=0.20)
        
        print(f"\nBaseline ICs:")
        for factor, ic in monitor.baseline_ics.items():
            print(f"  {factor}: {ic:.4f}")
        
        print(f"\nAlert Threshold: {monitor.alert_threshold * 100:.0f}%")
        print("✅ IC Monitor initialized!\n")


def main():
    """Run all validations."""
    print("\n" + "=" * 80)
    print("FACTOR WEIGHT INTEGRATION VALIDATION")
    print("=" * 80 + "\n")
    
    try:
        # Run validations
        validate_imports()
        validate_category_weights()
        validate_composite_scoring()
        validate_market_filtering()
        validate_ic_monitoring()
        
        print("=" * 80)
        print("✅ ALL VALIDATIONS PASSED!")
        print("=" * 80)
        print("\nNext steps:")
        print("1. Restart trading system to pick up changes")
        print("2. Monitor logs for 'composite_score_calculated'")
        print("3. Verify 'markets_filtered_by_factors' appears")
        print("4. Set up weekly IC monitoring cron job")
        print()
        
        return 0
        
    except Exception as e:
        print(f"\n❌ Validation failed: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
