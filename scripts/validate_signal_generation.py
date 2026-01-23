#!/usr/bin/env python3
"""
Quick validation test for signal generation with new thresholds.

Tests that signals are generated with the adjusted thresholds.
"""

import sys
import asyncio
from pathlib import Path
from decimal import Decimal
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.market_filter import MarketFilter
from polytrader.signals.polymarket.signal_engine import SignalEngine
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.core.models_polymarket import MarketStatus

setup_logging()
logger = get_logger(__name__)


async def validate_signal_generation():
    """Validate signal generation with new thresholds."""
    print("=" * 80)
    print("Signal Generation Validation Test")
    print("=" * 80)
    print()
    
    database = get_database()
    
    # Initialize components with config thresholds
    market_filter = MarketFilter(use_config_thresholds=True)
    signal_engine = SignalEngine(database=database, enable_caching=True)
    strategy = ValueBasedMarketSelection(use_config_thresholds=True)
    
    print("📋 Configuration:")
    print(f"  Market Filter min_liquidity: {market_filter.threshold_config.get_market_filter('min_liquidity') if market_filter.threshold_config else 'N/A'}")
    print(f"  Strategy min_edge_threshold: {strategy.min_edge_threshold}")
    print(f"  Strategy min_confidence: {strategy.min_confidence}")
    print(f"  Strategy min_liquidity: {strategy.min_liquidity}")
    print()
    
    # Get markets with new thresholds
    print("🔍 Filtering markets with new thresholds...")
    markets = market_filter.filter_markets(
        status=MarketStatus.OPEN,
        limit=50,  # Test with 50 markets
    )
    
    print(f"  ✅ Found {len(markets)} markets passing filters")
    print()
    
    if len(markets) == 0:
        print("⚠️  No markets found! Check market filter thresholds.")
        return
    
    # Create context
    from polytrader.signals.polymarket.strategies.strategy_context import RiskLimits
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
    
    # Test signal generation
    print("🚀 Testing signal generation...")
    print(f"  Analyzing {len(markets)} markets with {strategy.name} strategy...")
    print()
    
    results = signal_engine.generate_signals_sync(
        markets=markets[:20],  # Test with first 20 markets
        strategies=[strategy],
        context=context,
    )
    
    # Analyze results
    total_signals = 0
    markets_with_signals = 0
    
    for result in results:
        if result.signals:
            total_signals += len(result.signals)
            markets_with_signals += 1
    
    print("=" * 80)
    print("📊 Results:")
    print("=" * 80)
    print(f"  Markets analyzed: {len(results)}")
    print(f"  Markets with signals: {markets_with_signals}")
    print(f"  Total signals generated: {total_signals}")
    print()
    
    if total_signals > 0:
        print("✅ SUCCESS: Signals are being generated!")
        print()
        print("Sample signals:")
        for result in results[:5]:
            if result.signals:
                signal = result.signals[0]
                print(f"  - Market: {signal.market_id[:16]}...")
                print(f"    Direction: {signal.direction.value}")
                print(f"    Strength: {signal.strength:.2f}")
                print(f"    Confidence: {result.confidence:.2f}")
                print()
    else:
        print("⚠️  No signals generated yet.")
        print("   This could be:")
        print("   - Markets still don't meet strategy criteria")
        print("   - Need more time for data to accumulate")
        print("   - Strategy logic needs adjustment")
        print()
        print("   Check logs for detailed filtering information.")
    
    print("=" * 80)


if __name__ == "__main__":
    asyncio.run(validate_signal_generation())
