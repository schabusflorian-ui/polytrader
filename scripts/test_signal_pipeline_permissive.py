#!/usr/bin/env python3
"""
Test Signal Pipeline with Permissive Thresholds

Temporarily lowers ALL thresholds to isolate threshold vs data/logic issues.

Usage:
    python scripts/test_signal_pipeline_permissive.py [--markets N]
"""

import sys
from pathlib import Path
from decimal import Decimal
from datetime import datetime

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import MarketRepository
from polytrader.data.storage.models import MarketModel, OHLCVBarModel
from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.signals.polymarket.signal_engine import SignalEngine
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
from polytrader.signals.polymarket.market_filter import MarketFilter
from sqlalchemy import func

setup_logging()
logger = get_logger(__name__)


def test_with_permissive_thresholds(market_limit: int = 50):
    """Test signal generation with permissive thresholds."""
    
    print("=" * 80)
    print("PERMISSIVE THRESHOLD TEST")
    print("=" * 80)
    print(f"Time: {datetime.utcnow().isoformat()}Z\n")
    
    print("📊 PERMISSIVE THRESHOLDS:")
    print("-" * 80)
    print("  min_edge_threshold: 0.01 (1% instead of 5%)")
    print("  min_confidence: 0.3 (30% instead of 50-70%)")
    print("  min_liquidity: $100 (instead of $10k)")
    print("  min_signal_strength: 0.2 (instead of 0.3-0.6)")
    print()
    
    # Get strategies
    registry = get_default_registry()
    
    # Non-arbitrage strategies
    strategy_names = [
        'orderflow_strategy',
        'mean_reversion_value_strategy',
        'time_decay_strategy',
        'value_based_market_selection',
    ]
    
    strategies = []
    for name in strategy_names:
        try:
            strategy = registry.create_instance(name)
            
            # Temporarily lower thresholds if they exist
            if hasattr(strategy, 'min_edge_threshold'):
                original_edge = strategy.min_edge_threshold
                strategy.min_edge_threshold = 0.01
                logger.info("threshold_lowered", strategy=name, threshold="min_edge_threshold", 
                           original=original_edge, new=0.01)
            
            if hasattr(strategy, 'min_confidence'):
                original_conf = strategy.min_confidence
                strategy.min_confidence = 0.3
                logger.info("threshold_lowered", strategy=name, threshold="min_confidence",
                           original=original_conf, new=0.3)
            
            if hasattr(strategy, 'min_liquidity'):
                original_liq = strategy.min_liquidity
                strategy.min_liquidity = Decimal("100")
                logger.info("threshold_lowered", strategy=name, threshold="min_liquidity",
                           original=float(original_liq), new=100)
            
            if hasattr(strategy, 'MIN_SIGNAL_STRENGTH'):
                original_strength = strategy.MIN_SIGNAL_STRENGTH
                strategy.MIN_SIGNAL_STRENGTH = 0.2
                logger.info("threshold_lowered", strategy=name, threshold="MIN_SIGNAL_STRENGTH",
                           original=original_strength, new=0.2)
            
            strategies.append(strategy)
            print(f"  ✅ {name} - thresholds lowered")
        except Exception as e:
            logger.warning("strategy_not_available", strategy=name, error=str(e))
            print(f"  ⚠️  {name} - not available: {e}")
    
    if not strategies:
        print("❌ No strategies available for testing")
        return
    
    print()
    
    # Get markets with permissive filter
    database = get_database()
    market_filter = MarketFilter(database=database)
    
    # Use very permissive market filter
    markets = market_filter.filter_markets(
        status=MarketStatus.OPEN,
        min_liquidity=Decimal("100"),  # Very low
        limit=market_limit,
    )
    
    print(f"📈 Testing {len(markets)} markets with {len(strategies)} strategies\n")
    
    # Create context
    context = StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("1000"),
        ),
        market_conditions=None,
        available_capital=Decimal("10000"),
    )
    
    # Create signal engine
    engine = SignalEngine(
        database=database,
        enable_caching=False,  # Disable cache for testing
    )
    
    # Generate signals
    print("Generating signals...\n")
    results = engine.generate_signals_sync(
        markets=markets,
        strategies=strategies,
        context=context,
    )
    
    # Analyze results
    print("=" * 80)
    print("RESULTS")
    print("=" * 80)
    
    total_signals = sum(len(r.signals) for r in results if r.signals)
    markets_with_signals = len([r for r in results if r.signals])
    
    print(f"Total Strategy Results: {len(results)}")
    print(f"Markets with Signals: {markets_with_signals}")
    print(f"Total Signals Generated: {total_signals}")
    
    if total_signals > 0:
        print("\n✅ SUCCESS: Signals generated with permissive thresholds!")
        print("   → Issue is likely threshold-related, not data/logic")
        
        # Show sample signals
        print("\nSample Signals:")
        count = 0
        for result in results:
            if result.signals and count < 5:
                for signal in result.signals[:2]:
                    print(f"  - {result.strategy_name}: {signal.direction.value} @ {signal.strength:.3f}")
                    print(f"    Market: {signal.market_id[:20]}...")
                count += 1
    else:
        print("\n❌ NO SIGNALS: Even with permissive thresholds")
        print("   → Issue is likely data availability or strategy logic")
        
        # Diagnose further
        print("\nDiagnostics:")
        print(f"  Markets tested: {len(markets)}")
        print(f"  Strategies tested: {len(strategies)}")
        print(f"  Results returned: {len(results)}")
        
        # Check for errors
        errors = [r for r in results if hasattr(r, 'error') and r.error]
        if errors:
            print(f"  Errors: {len(errors)}")
            for err in errors[:3]:
                print(f"    - {err.error}")
    
    print()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description='Test signal pipeline with permissive thresholds')
    parser.add_argument('--markets', type=int, default=50, help='Number of markets to test')
    args = parser.parse_args()
    
    try:
        test_with_permissive_thresholds(args.markets)
    except Exception as e:
        logger.error("test_failed", error=str(e), exc_info=True)
        print(f"\n❌ Test failed: {e}")
        sys.exit(1)
