#!/usr/bin/env python3
"""
Test multiple non-arbitrage strategies to see which ones can generate signals.

Tests strategies that don't require arbitrage:
- Time Decay Strategy
- Order Flow Strategy (if orderbook data available)
- Mean Reversion Strategy
"""

import sys
from pathlib import Path
from decimal import Decimal
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.market_filter import MarketFilter
from polytrader.signals.polymarket.signal_engine import SignalEngine
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
from polytrader.core.models_polymarket import MarketStatus
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

setup_logging()
logger = get_logger(__name__)


def test_multiple_strategies():
    """Test multiple strategies to see which can generate signals."""
    print("=" * 80)
    print("Multi-Strategy Signal Generation Test")
    print("=" * 80)
    print()
    
    database = get_database()
    market_filter = MarketFilter(use_config_thresholds=True)
    signal_engine = SignalEngine(database=database, enable_caching=True)
    
    # Get markets
    markets = market_filter.filter_markets(
        status=MarketStatus.OPEN,
        limit=20,
    )
    print(f"📊 Markets available: {len(markets)}")
    print()
    
    if len(markets) == 0:
        print("⚠️  No markets found!")
        return
    
    # Get strategies from registry
    registry = get_default_registry()
    all_strategies = registry.get_all_strategies()
    
    # Filter to non-arbitrage strategies
    non_arbitrage_strategies = [
        s for s in all_strategies
        if 'arbitrage' not in s.name.lower()
        and s.name not in ['statistical_arbitrage_strategy', 'triangular_arbitrage_strategy']
    ]
    
    print(f"📋 Testing {len(non_arbitrage_strategies)} non-arbitrage strategies:")
    for s in non_arbitrage_strategies[:10]:  # Test first 10
        print(f"  - {s.name}")
    print()
    
    # Create context
    context = StrategyContext(
        account_equity=Decimal("10000"),
        available_capital=Decimal("10000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("1000"),
            max_category_exposure=Decimal("5000"),
            risk_per_trade=Decimal("0.02"),
            max_drawdown=Decimal("0.20"),
        ),
        market_conditions=None,
    )
    
    # Test each strategy
    results_summary = {}
    
    for strategy_meta in non_arbitrage_strategies[:5]:  # Test first 5
        try:
            strategy = registry.create_instance(strategy_meta.name)
            print(f"\n{'─' * 80}")
            print(f"Testing: {strategy.name}")
            print(f"{'─' * 80}")
            
            # Test with 10 markets
            test_markets = markets[:10]
            results = signal_engine.generate_signals_sync(
                markets=test_markets,
                strategies=[strategy],
                context=context,
            )
            
            # Count signals
            total_signals = sum(len(r.signals) for r in results if r.signals)
            markets_with_signals = sum(1 for r in results if r.signals)
            
            results_summary[strategy.name] = {
                'total_signals': total_signals,
                'markets_with_signals': markets_with_signals,
                'markets_tested': len(test_markets),
            }
            
            print(f"  Markets tested: {len(test_markets)}")
            print(f"  Markets with signals: {markets_with_signals}")
            print(f"  Total signals: {total_signals}")
            
            if total_signals > 0:
                print(f"  ✅ SUCCESS: Generated {total_signals} signals!")
            else:
                print(f"  ⚠️  No signals generated")
                
        except Exception as e:
            print(f"  ❌ ERROR: {str(e)}")
            results_summary[strategy_meta.name] = {
                'error': str(e),
            }
    
    # Summary
    print("\n" + "=" * 80)
    print("Summary")
    print("=" * 80)
    print()
    
    successful_strategies = [
        name for name, data in results_summary.items()
        if 'total_signals' in data and data['total_signals'] > 0
    ]
    
    if successful_strategies:
        print("✅ Strategies that generated signals:")
        for name in successful_strategies:
            data = results_summary[name]
            print(f"  - {name}: {data['total_signals']} signals from {data['markets_with_signals']} markets")
    else:
        print("⚠️  No strategies generated signals")
        print("\nPossible reasons:")
        print("  - Strategies need more data (OHLCV, orderbook, etc.)")
        print("  - Internal thresholds still too high")
        print("  - Market conditions not suitable")
    
    print("\n" + "=" * 80)


if __name__ == "__main__":
    test_multiple_strategies()
