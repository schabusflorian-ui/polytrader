#!/usr/bin/env python3
"""
Diagnose internal strategy checks that prevent signal generation.

Tests ValueBasedMarketSelection with detailed logging of each check point.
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
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
from polytrader.core.models_polymarket import MarketStatus

setup_logging()
logger = get_logger(__name__)


def diagnose_strategy_checks():
    """Diagnose why strategies aren't generating signals."""
    print("=" * 80)
    print("Strategy Internal Checks Diagnostic")
    print("=" * 80)
    print()
    
    database = get_database()
    
    # Initialize with config thresholds
    market_filter = MarketFilter(use_config_thresholds=True)
    signal_engine = SignalEngine(database=database, enable_caching=True)
    strategy = ValueBasedMarketSelection(use_config_thresholds=True)
    
    print("📋 Strategy Configuration:")
    print(f"  min_edge_threshold: {strategy.min_edge_threshold}")
    print(f"  min_confidence: {strategy.min_confidence}")
    print(f"  min_liquidity: {strategy.min_liquidity}")
    print(f"  margin_of_safety: {strategy.margin_of_safety}")
    print()
    
    # Get markets
    print("🔍 Getting markets...")
    markets = market_filter.filter_markets(
        status=MarketStatus.OPEN,
        limit=10,  # Test with 10 markets
    )
    print(f"  ✅ Found {len(markets)} markets")
    print()
    
    if len(markets) == 0:
        print("⚠️  No markets found!")
        return
    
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
    
    # Test each market individually with detailed logging
    print("=" * 80)
    print("Testing Individual Markets")
    print("=" * 80)
    print()
    
    check_results = {
        "no_outcomes": 0,
        "invalid_price": 0,
        "insufficient_liquidity": 0,
        "low_confidence": 0,
        "no_edge": 0,
        "success": 0,
    }
    
    for i, market in enumerate(markets[:10], 1):
        print(f"\n{'─' * 80}")
        print(f"Market {i}: {market.question[:60]}...")
        print(f"  ID: {market.id[:16]}...")
        print(f"  Liquidity: ${float(market.liquidity) if market.liquidity else 0:,.2f}")
        print()
        
        # Load market data
        market_data = signal_engine._load_market_data(market)
        
        # Check 1: Outcomes
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            print("  ❌ FAILED: No outcomes")
            check_results["no_outcomes"] += 1
            continue
        print(f"  ✅ Outcomes: {len(market_data.all_outcomes)}")
        
        # Check 2: Price
        primary_outcome = market_data.all_outcomes[0]
        current_price = float(primary_outcome.price)
        print(f"  Price: {current_price:.4f}")
        if current_price <= 0 or current_price >= 1:
            print("  ❌ FAILED: Invalid price")
            check_results["invalid_price"] += 1
            continue
        print("  ✅ Price valid")
        
        # Check 3: Liquidity
        if market.liquidity and market.liquidity < strategy.min_liquidity:
            print(f"  ❌ FAILED: Liquidity ${float(market.liquidity):,.2f} < ${float(strategy.min_liquidity):,.2f}")
            check_results["insufficient_liquidity"] += 1
            continue
        print(f"  ✅ Liquidity: ${float(market.liquidity):,.2f} >= ${float(strategy.min_liquidity):,.2f}")
        
        # Check 4: Estimate probability
        try:
            estimated_prob, prob_confidence = strategy._estimate_true_probability(
                market_data,
                current_price,
            )
            print(f"  Estimated Prob: {estimated_prob:.4f}")
            print(f"  Confidence: {prob_confidence:.4f} (min: {strategy.min_confidence:.4f})")
            
            if prob_confidence < strategy.min_confidence:
                print(f"  ❌ FAILED: Confidence {prob_confidence:.4f} < {strategy.min_confidence:.4f}")
                check_results["low_confidence"] += 1
                continue
            print("  ✅ Confidence sufficient")
            
            # Check 5: Edge calculation
            from polytrader.core.types import SignalDirection
            edge_calc = strategy.edge_calculator.calculate_edge(
                strategy_probability=estimated_prob,
                market_price=Decimal(str(current_price)),
                direction=SignalDirection.LONG,  # Value strategy looks for undervalued
                min_edge_threshold=strategy.min_edge_threshold,
            )
            
            print(f"  Edge: {edge_calc.edge:.4f} ({edge_calc.edge_percentage:.2%})")
            print(f"  Expected Value: {edge_calc.expected_value:.4f}")
            print(f"  Is Value Bet: {edge_calc.is_value_bet} (min edge: {strategy.min_edge_threshold:.2%})")
            
            if not edge_calc.is_value_bet:
                print(f"  ❌ FAILED: No edge")
                print(f"     Edge: {edge_calc.edge_percentage:.2%}, Required: {strategy.min_edge_threshold:.2%}")
                print(f"     Expected Value: {edge_calc.expected_value:.4f}")
                check_results["no_edge"] += 1
                continue
            print("  ✅ Edge sufficient")
            
            # Check 6: Margin of safety
            target_price = estimated_prob * (1 - strategy.margin_of_safety)
            print(f"  Target Price (with margin): {target_price:.4f}")
            print(f"  Current Price: {current_price:.4f}")
            
            if current_price >= target_price:
                print(f"  ❌ FAILED: Price {current_price:.4f} >= target {target_price:.4f}")
                check_results["no_edge"] += 1
                continue
            print("  ✅ Price below target (value opportunity)")
            
            # If we get here, signal should be generated
            print("  ✅✅✅ ALL CHECKS PASSED - Signal should be generated!")
            check_results["success"] += 1
            
        except Exception as e:
            print(f"  ❌ ERROR: {str(e)}")
            import traceback
            traceback.print_exc()
    
    # Summary
    print("\n" + "=" * 80)
    print("Summary")
    print("=" * 80)
    print(f"  Markets tested: {len(markets[:10])}")
    print(f"  No outcomes: {check_results['no_outcomes']}")
    print(f"  Invalid price: {check_results['invalid_price']}")
    print(f"  Insufficient liquidity: {check_results['insufficient_liquidity']}")
    print(f"  Low confidence: {check_results['low_confidence']}")
    print(f"  No edge: {check_results['no_edge']}")
    print(f"  ✅ Success (all checks passed): {check_results['success']}")
    print()
    
    if check_results['success'] > 0:
        print("✅ Some markets pass all checks - signals should be generated!")
    else:
        print("⚠️  No markets pass all checks. Main blockers:")
        if check_results['low_confidence'] > 0:
            print(f"   - Low confidence: {check_results['low_confidence']} markets")
            print("     → Consider lowering min_confidence threshold")
        if check_results['no_edge'] > 0:
            print(f"   - No edge: {check_results['no_edge']} markets")
            print("     → Consider lowering min_edge_threshold or margin_of_safety")
        if check_results['insufficient_liquidity'] > 0:
            print(f"   - Insufficient liquidity: {check_results['insufficient_liquidity']} markets")
            print("     → Already fixed (using $1k threshold)")
    
    print("=" * 80)


if __name__ == "__main__":
    diagnose_strategy_checks()
