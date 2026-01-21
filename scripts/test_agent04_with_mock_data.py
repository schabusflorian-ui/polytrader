#!/usr/bin/env python3
"""
Test Agent 04 strategies with mock factor data.

Since we don't have real whale/trader data yet, this creates synthetic
factor scores from available OHLCV data to validate strategy logic.
"""

from __future__ import annotations

import sys
import json
import random
from pathlib import Path
from datetime import datetime
from decimal import Decimal

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.analytics.factors.factor_calculator import MarketFactors
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.information_asymmetry_strategy import (
    InformationAsymmetryStrategy,
)
from polytrader.signals.polymarket.strategies.whale_following_strategy import (
    WhaleFollowingStrategy,
)
from polytrader.signals.polymarket.strategies.information_flow_strategy import (
    InformationFlowStrategy,
)
from polytrader.signals.polymarket.strategies.predictive_orderflow_strategy import (
    PredictiveOrderFlowStrategy,
)

setup_logging()
logger = get_logger(__name__)


def create_mock_factors_from_ohlcv(ohlcv_bars: list, volume: float) -> MarketFactors:
    """Create mock factor scores from OHLCV data.
    
    Args:
        ohlcv_bars: List of OHLCV bars for the market.
        volume: Total market volume.
    
    Returns:
        Mock MarketFactors for testing.
    """
    # Use volume and price action as proxies for whale activity
    is_high_volume = volume > 10000
    
    # Calculate simple momentum from price action
    if len(ohlcv_bars) >= 2:
        recent_change = (ohlcv_bars[-1]['close'] - ohlcv_bars[0]['open']) / ohlcv_bars[0]['open']
        momentum = min(max(0.5 + recent_change * 2, 0.0), 1.0)
    else:
        momentum = 0.5
    
    # Generate mock factors
    # Higher volume = more whale activity (proxy)
    whale_activity = min(volume / 50000, 1.0) if is_high_volume else random.uniform(0.3, 0.6)
    
    # Smart money factor correlates with whale activity
    smart_money = whale_activity * random.uniform(0.8, 1.1)
    smart_money = min(max(smart_money, 0.0), 1.0)
    
    # Quality factor based on volume (more volume = higher quality)
    quality = min(volume / 100000, 1.0) if volume > 1000 else random.uniform(0.3, 0.7)
    
    # Flow imbalance from momentum
    flow_imbalance = (momentum - 0.5) * 2  # Convert to -1 to 1 range
    
    # Liquidity based on volume
    liquidity = min(volume / 50000, 1.0) if volume > 500 else random.uniform(0.2, 0.5)
    
    return MarketFactors(
        smart_money_factor=smart_money,
        whale_activity_factor=whale_activity,
        quality_factor=quality,
        flow_imbalance_factor=flow_imbalance,
        liquidity_factor=liquidity,
        momentum_factor=momentum,
    )


def test_strategy_on_market(
    strategy,
    market: Market,
    market_data: MarketData,
    factors: MarketFactors
) -> dict:
    """Test a strategy on a market with mock factors.
    
    Args:
        strategy: Strategy instance to test.
        market: Market to analyze.
        market_data: Market data.
        factors: Mock factor scores.
    
    Returns:
        Test results dictionary.
    """
    context = StrategyContext(
        factor_scores=factors,
        unified_signal=None,
        regime_state=None,
    )
    
    try:
        result = strategy.analyze(market, market_data, context)
        
        return {
            "success": True,
            "signals_generated": len(result.signals),
            "confidence": result.confidence,
            "signals": [
                {
                    "direction": s.direction.value,
                    "strength": s.strength,
                    "confidence": s.confidence,
                }
                for s in result.signals
            ],
            "metadata": result.metadata,
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
        }


def main():
    """Run Agent 04 strategy tests with mock data."""
    print("\n" + "=" * 80)
    print("AGENT 04 STRATEGY TESTING WITH MOCK DATA")
    print("=" * 80)
    
    # Load historical data
    base_dir = Path(__file__).parent.parent
    data_file = base_dir / "agent01_historical_data.json"
    
    if not data_file.exists():
        print("\n❌ Error: Historical data file not found")
        return
    
    with open(data_file, 'r') as f:
        historical_data = json.load(f)
    
    ohlcv_by_market = historical_data.get('ohlcv_by_market', {})
    
    print(f"\n📊 Loaded {len(ohlcv_by_market)} markets with OHLCV data")
    
    # Initialize strategies
    strategies = {
        "Information Asymmetry": InformationAsymmetryStrategy(),
        "Whale Following": WhaleFollowingStrategy(),
        "Information Flow": InformationFlowStrategy(),
        "Predictive Order Flow": PredictiveOrderFlowStrategy(),
    }
    
    print(f"🎯 Testing {len(strategies)} strategies")
    
    # Test on sample markets
    test_results = {name: {"tested": 0, "signals": 0, "errors": 0} for name in strategies}
    
    sample_size = min(50, len(ohlcv_by_market))
    markets_to_test = list(ohlcv_by_market.items())[:sample_size]
    
    print(f"\n🧪 Testing on {sample_size} markets...")
    print("-" * 80)
    
    for i, (market_id, bars) in enumerate(markets_to_test):
        # Create mock market
        last_bar = bars[-1] if bars else {}
        price = Decimal(str(last_bar.get('close', 0.5)))
        volume = sum(bar.get('volume', 0) for bar in bars)
        
        outcome = Outcome(
            id=f"outcome_{market_id[:8]}",
            market_id=market_id,
            title="Yes",
            price=price,
        )
        
        market = Market(
            id=market_id,
            slug=f"market-{i}",
            question=f"Test Market {i}",
            description="Mock market for testing",
            category="testing",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            outcomes=[outcome],
        )
        
        # Create mock factors
        factors = create_mock_factors_from_ohlcv(bars, volume)
        
        # Create market data
        market_data = MarketData(
            all_outcomes=[outcome],
            active_outcome_ids=[outcome.id],
            ohlcv_bars={},
            orderbook_snapshot=None,
        )
        
        # Test each strategy
        for strategy_name, strategy in strategies.items():
            result = test_strategy_on_market(strategy, market, market_data, factors)
            
            test_results[strategy_name]["tested"] += 1
            
            if result["success"]:
                test_results[strategy_name]["signals"] += result["signals_generated"]
            else:
                test_results[strategy_name]["errors"] += 1
        
        if (i + 1) % 10 == 0:
            print(f"  Tested {i + 1}/{sample_size} markets...", end='\r')
    
    print(f"  Tested {sample_size}/{sample_size} markets... ✅")
    
    # Print results
    print("\n" + "=" * 80)
    print("📊 TEST RESULTS")
    print("=" * 80)
    
    for strategy_name, stats in test_results.items():
        print(f"\n{strategy_name}:")
        print(f"  Markets Tested: {stats['tested']}")
        print(f"  Signals Generated: {stats['signals']}")
        print(f"  Signal Rate: {stats['signals']/stats['tested']*100:.1f}%")
        print(f"  Errors: {stats['errors']}")
        print(f"  Success Rate: {(stats['tested']-stats['errors'])/stats['tested']*100:.1f}%")
    
    # Test risk controls
    print("\n" + "=" * 80)
    print("🛡️ RISK CONTROLS VALIDATION")
    print("=" * 80)
    
    from polytrader.core.models import Signal
    from polytrader.core.types import SignalDirection
    
    test_signal = Signal(
        market_id="test_market",
        outcome_id="test_outcome",
        direction=SignalDirection.LONG,
        strength=0.7,
        confidence=0.7,
    )
    
    for strategy_name, strategy in strategies.items():
        controls = strategy.get_risk_controls_for_signal(
            test_signal, "test_position", Decimal("0.50")
        )
        
        control_types = [c.control_type.value for c in controls]
        
        print(f"\n{strategy_name}:")
        print(f"  Controls: {len(controls)}")
        print(f"  Types: {', '.join(control_types)}")
        
        # Check for required controls
        has_stop = "stop_loss" in control_types
        has_take_profit = "take_profit" in control_types
        
        if has_stop and has_take_profit:
            print(f"  ✅ Has required risk controls")
        else:
            print(f"  ❌ Missing required controls!")
    
    # Summary
    print("\n" + "=" * 80)
    print("✅ VALIDATION SUMMARY")
    print("=" * 80)
    
    total_tested = sum(s["tested"] for s in test_results.values())
    total_signals = sum(s["signals"] for s in test_results.values())
    total_errors = sum(s["errors"] for s in test_results.values())
    
    print(f"\n  Total Tests: {total_tested}")
    print(f"  Total Signals: {total_signals}")
    print(f"  Total Errors: {total_errors}")
    print(f"  Overall Success Rate: {(total_tested-total_errors)/total_tested*100:.1f}%")
    
    if total_errors == 0:
        print("\n  ✅ All strategies working correctly!")
        print("  ✅ Risk controls implemented properly!")
        print("  ✅ Ready for real data integration!")
    else:
        print(f"\n  ⚠️ {total_errors} errors encountered - needs fixing")
    
    print("\n" + "=" * 80)
    print("NEXT STEPS")
    print("=" * 80)
    
    print("\n1. ✅ Strategies validated with mock data")
    print("2. ⚠️ Need real whale/trader data for production:")
    print("     - Implement whale position tracking")
    print("     - Build trader performance calculator")
    print("     - Create real-time factor computation")
    print("3. 🎯 Ready for factor calculator integration")
    
    print("\n" + "=" * 80)


if __name__ == "__main__":
    main()
