#!/usr/bin/env python3
"""
Enhanced diagnostic script for Agent 3 (Arbitrage Specialist).

Shows exactly where markets are being rejected and why signals aren't generated.
Tests Statistical Arbitrage strategy with verbose logging at each decision point.
"""

import sys
from pathlib import Path
from decimal import Decimal
from datetime import datetime, timedelta

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage.database import get_database
from polytrader.data.storage.repositories import MarketRepository, OutcomeRepository, OHLCVBarRepository
from polytrader.signals.polymarket.strategies.statistical_arbitrage_strategy import StatisticalArbitrageStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
from polytrader.signals.polymarket.strategies.helpers_binary import (
    get_all_outcomes_with_implied,
    calculate_arbitrage_opportunity_binary,
    validate_binary_market_prices,
)

setup_logging()
logger = get_logger(__name__)


def diagnose_agent_03():
    """Diagnose Agent 3 strategy with detailed logging."""
    print("=" * 80)
    print("Agent 03 (Arbitrage Specialist) - Enhanced Diagnostic")
    print("=" * 80)
    print()
    
    database = get_database()
    
    # Initialize strategy with permissive thresholds for testing
    strategy = StatisticalArbitrageStrategy(
        min_deviation=Decimal("0.005"),  # 0.5% (very permissive)
        min_liquidity=Decimal("500"),    # $500 (very permissive)
        max_time_to_close_hours=720.0,   # 30 days
    )
    
    print("📋 Strategy Configuration:")
    print(f"  Strategy: {strategy.name} v{strategy.version}")
    print(f"  min_deviation: {strategy.min_deviation} ({float(strategy.min_deviation)*100:.2f}%)")
    print(f"  min_liquidity: ${float(strategy.min_liquidity):,.2f}")
    print(f"  max_time_to_close_hours: {strategy.max_time_to_close_hours}")
    print()
    
    # Get markets
    print("🔍 Loading markets...")
    with database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        ohlcv_repo = OHLCVBarRepository(session)
        
        markets = market_repo.list_open(limit=50)
        print(f"  ✅ Found {len(markets)} open markets")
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
        
        # Track rejection reasons
        rejection_reasons = {
            "no_outcomes": 0,
            "single_outcome_no_implied": 0,
            "invalid_prices": 0,
            "insufficient_liquidity": 0,
            "fair_market": 0,
            "deviation_too_small": 0,
            "time_to_close_too_short": 0,
            "time_to_close_too_long": 0,
            "success": 0,
            "errors": 0,
        }
        
        signals_found = []
        
        # Test each market
        print("=" * 80)
        print("Testing Individual Markets")
        print("=" * 80)
        print()
        
        for i, market in enumerate(markets[:20], 1):  # Test first 20
            print(f"\n{'─' * 80}")
            print(f"Market {i}: {market.question[:70]}...")
            print(f"  ID: {market.id[:20]}...")
            print(f"  Type: {market.market_type}")
            print(f"  Liquidity: ${float(market.liquidity) if market.liquidity else 0:,.2f}")
            
            # Calculate time to close
            if market.end_date:
                time_to_close = (market.end_date - datetime.utcnow()).total_seconds() / 3600
                print(f"  Time to Close: {time_to_close:.1f} hours")
            else:
                time_to_close = None
                print(f"  Time to Close: Unknown")
            
            try:
                # Check 1: Get outcomes
                outcomes = outcome_repo.get_by_market(market.id)
                print(f"  Outcomes (stored): {len(outcomes)}")
                
                if len(outcomes) == 0:
                    print("  ❌ FAILED: No outcomes in database")
                    rejection_reasons["no_outcomes"] += 1
                    continue
                
                # Check 2: Handle binary markets (add implied outcomes)
                if market.market_type == "binary" and len(outcomes) == 1:
                    all_outcomes = get_all_outcomes_with_implied(outcomes, "binary")
                    print(f"  Outcomes (with implied): {len(all_outcomes)}")
                    
                    if len(all_outcomes) < 2:
                        print("  ❌ FAILED: Could not create implied outcome")
                        rejection_reasons["single_outcome_no_implied"] += 1
                        continue
                else:
                    all_outcomes = outcomes
                    print(f"  Outcomes (categorical): {len(all_outcomes)}")
                
                # Check 3: Validate prices
                if not validate_binary_market_prices(all_outcomes):
                    print("  ❌ FAILED: Invalid prices (outside 0.0-1.0 range)")
                    rejection_reasons["invalid_prices"] += 1
                    continue
                
                # Show outcome details
                total_prob = sum(float(o.price) for o in all_outcomes)
                deviation = abs(total_prob - 1.0)
                
                print(f"  Price Details:")
                for j, outcome in enumerate(all_outcomes[:3], 1):  # Show first 3
                    is_implied = getattr(outcome, 'is_implied', False)
                    implied_marker = " (implied)" if is_implied else ""
                    print(f"    {j}. {outcome.name}: {float(outcome.price):.4f}{implied_marker}")
                
                if len(all_outcomes) > 3:
                    print(f"    ... and {len(all_outcomes) - 3} more")
                
                print(f"  Total Probability: {total_prob:.4f}")
                print(f"  Deviation from 1.0: {deviation:.4f} ({deviation*100:.2f}%)")
                
                # Check 4: Liquidity
                if market.liquidity and market.liquidity < strategy.min_liquidity:
                    print(f"  ❌ FAILED: Liquidity ${float(market.liquidity):,.2f} < ${float(strategy.min_liquidity):,.2f}")
                    rejection_reasons["insufficient_liquidity"] += 1
                    continue
                print(f"  ✅ Liquidity: ${float(market.liquidity):,.2f} >= ${float(strategy.min_liquidity):,.2f}")
                
                # Check 5: Time to close
                if time_to_close is not None:
                    if time_to_close < 1.0:
                        print(f"  ❌ FAILED: Time to close too short ({time_to_close:.1f} hours)")
                        rejection_reasons["time_to_close_too_short"] += 1
                        continue
                    if time_to_close > strategy.max_time_to_close_hours:
                        print(f"  ❌ FAILED: Time to close too long ({time_to_close:.1f} hours > {strategy.max_time_to_close_hours:.1f})")
                        rejection_reasons["time_to_close_too_long"] += 1
                        continue
                    print(f"  ✅ Time to close: {time_to_close:.1f} hours (within range)")
                
                # Check 6: Arbitrage opportunity
                if deviation < float(strategy.min_deviation):
                    print(f"  ❌ FAILED: Deviation {deviation:.4f} < threshold {strategy.min_deviation}")
                    if deviation < 0.001:
                        print(f"     → Fair market (no arbitrage)")
                        rejection_reasons["fair_market"] += 1
                    else:
                        print(f"     → Deviation too small")
                        rejection_reasons["deviation_too_small"] += 1
                    continue
                
                print(f"  ✅ Deviation sufficient: {deviation:.4f} >= {strategy.min_deviation}")
                
                # Check 7: Calculate arbitrage opportunity
                arb_opp = calculate_arbitrage_opportunity_binary(
                    all_outcomes,
                    threshold=strategy.min_deviation
                )
                
                if not arb_opp:
                    print(f"  ❌ FAILED: No arbitrage opportunity detected")
                    rejection_reasons["fair_market"] += 1
                    continue
                
                print(f"  ✅ Arbitrage Opportunity Detected!")
                print(f"     Direction: {arb_opp.get('direction', 'UNKNOWN')}")
                print(f"     Deviation: {arb_opp.get('deviation', 0):.4f}")
                
                # Check 8: Run strategy analysis
                market_data = MarketData(
                    market=market,
                    ohlcv=None,
                    all_outcomes=all_outcomes,
                    orderbook=None,
                    external_data={},
                )
                
                result = strategy.analyze(market, market_data, context)
                
                if result.signals:
                    print(f"  ✅✅✅ SIGNAL GENERATED!")
                    signal = result.signals[0]
                    print(f"     Direction: {signal.direction.value}")
                    print(f"     Strength: {signal.strength:.2f}")
                    print(f"     Confidence: {result.confidence:.2f}")
                    
                    signals_found.append({
                        "market": market.question[:60],
                        "deviation": deviation,
                        "direction": signal.direction.value,
                        "confidence": result.confidence,
                    })
                    rejection_reasons["success"] += 1
                else:
                    print(f"  ⚠️  Strategy analysis completed but no signal generated")
                    print(f"     Confidence: {result.confidence:.2f}")
                    rejection_reasons["fair_market"] += 1
                    
            except Exception as e:
                print(f"  ❌ ERROR: {str(e)}")
                rejection_reasons["errors"] += 1
                if rejection_reasons["errors"] <= 2:  # Only show first few errors
                    import traceback
                    traceback.print_exc()
        
        # Summary
        print("\n" + "=" * 80)
        print("DIAGNOSTIC SUMMARY")
        print("=" * 80)
        print()
        
        total_tested = sum(rejection_reasons.values())
        print(f"Markets Tested: {total_tested}")
        print()
        
        print("Rejection Reasons:")
        for reason, count in sorted(rejection_reasons.items(), key=lambda x: x[1], reverse=True):
            if count > 0:
                pct = (count / total_tested * 100) if total_tested > 0 else 0
                status = "✅" if reason == "success" else "❌" if reason == "errors" else "⚠️"
                print(f"  {status} {reason.replace('_', ' ').title()}: {count} ({pct:.1f}%)")
        
        print()
        print(f"Signals Generated: {len(signals_found)}")
        
        if signals_found:
            print("\nSignals Found:")
            for i, signal in enumerate(signals_found, 1):
                print(f"  {i}. {signal['market']}")
                print(f"     Deviation: {signal['deviation']:.4f} ({signal['deviation']*100:.2f}%)")
                print(f"     Direction: {signal['direction']}")
                print(f"     Confidence: {signal['confidence']:.2f}")
        
        print()
        print("=" * 80)
        print("RECOMMENDATIONS")
        print("=" * 80)
        print()
        
        if rejection_reasons["no_outcomes"] > 0:
            print("⚠️  Markets with no outcomes:")
            print("   → Check data pipeline - outcomes may not be loaded")
        
        if rejection_reasons["single_outcome_no_implied"] > 0:
            print("⚠️  Binary markets where implied outcome creation failed:")
            print("   → Check helpers_binary.py - may need to handle edge cases")
        
        if rejection_reasons["invalid_prices"] > 0:
            print("⚠️  Markets with invalid prices:")
            print("   → Prices may be stale (0.00) - check data freshness")
        
        if rejection_reasons["fair_market"] > total_tested * 0.8:
            print("✅ Most markets are fairly priced (expected):")
            print("   → This is normal - arbitrage opportunities are rare")
            print("   → Agent 3 is working correctly by not generating false positives")
        
        if rejection_reasons["success"] > 0:
            print(f"✅ Agent 3 is generating signals!")
            print(f"   → {rejection_reasons['success']} opportunities found")
            print(f"   → Strategy is operational")
        elif total_tested > 0:
            print("⚠️  No signals generated:")
            print("   → This may be normal if markets are efficiently priced")
            print("   → Try lowering thresholds further for testing:")
            print("      min_deviation=0.001 (0.1%)")
            print("      min_liquidity=100 ($100)")
        
        print()


if __name__ == "__main__":
    try:
        diagnose_agent_03()
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
