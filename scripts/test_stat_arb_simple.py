#!/usr/bin/env python3
"""
Simple test for Statistical Arbitrage strategy without full backtest infrastructure.

This script directly tests the strategy logic to validate it works correctly.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from datetime import datetime
from decimal import Decimal

from polytrader.data.storage.database import get_database
from polytrader.data.storage.repositories import MarketRepository, OutcomeRepository, OHLCVBarRepository
from polytrader.signals.polymarket.strategies.statistical_arbitrage_strategy import StatisticalArbitrageStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext


def test_strategy():
    """Test statistical arbitrage strategy on real data."""
    print("=" * 70)
    print("Statistical Arbitrage Strategy - Simple Test")
    print("=" * 70)
    
    # Initialize
    database = get_database()
    strategy = StatisticalArbitrageStrategy(
        min_deviation=0.01,  # Lower threshold for testing
        min_liquidity=1000.0,  # Lower threshold
        max_time_to_close_hours=720.0,  # 30 days
    )
    
    print(f"\n✅ Strategy initialized: {strategy.name} v{strategy.version}")
    
    # Get some markets with outcomes
    print("\n📊 Loading markets...")
    with database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        ohlcv_repo = OHLCVBarRepository(session)
        
        # Get open markets
        markets = market_repo.list_open(limit=100)
        print(f"   Found {len(markets)} markets")
        
        # Test strategy on markets
        signals_generated = 0
        markets_analyzed = 0
        errors = 0
        
        print("\n🔍 Testing strategy on markets...")
        for market in markets[:50]:  # Test first 50
            try:
                # Get outcomes for market
                outcomes = outcome_repo.get_by_market(market.id)
                if len(outcomes) < 2:
                    continue
                
                # Get OHLCV data for first outcome
                ohlcv_data = ohlcv_repo.get_by_outcome(
                    outcome_id=outcomes[0].id,
                    limit=100
                )
                
                # Create market data
                market_data = MarketData(
                    ohlcv=None,  # Not needed for stat arb
                    all_outcomes=outcomes,
                    orderbook=None,
                    external_data={},
                )
                
                # Create context
                context = StrategyContext(
                    account_balance=Decimal("10000"),
                    current_positions={},
                    risk_limits={},
                    timestamp=datetime.utcnow(),
                )
                
                # Analyze
                result = strategy.analyze(market, market_data, context)
                markets_analyzed += 1
                
                if result.signals:
                    signals_generated += len(result.signals)
                    signal = result.signals[0]
                    
                    # Calculate probability sum
                    total_prob = sum(float(o.price) for o in outcomes)
                    deviation = abs(total_prob - 1.0)
                    
                    print(f"\n   ✅ SIGNAL FOUND!")
                    print(f"      Market: {market.question[:60]}...")
                    print(f"      Outcomes: {len(outcomes)}")
                    print(f"      Total Probability: {total_prob:.4f}")
                    print(f"      Deviation: {deviation:.4f}")
                    print(f"      Direction: {signal.direction.value}")
                    print(f"      Strength: {signal.strength:.2f}")
                    print(f"      Confidence: {result.confidence:.2f}")
                
            except Exception as e:
                errors += 1
                if errors <= 3:  # Only show first few errors
                    print(f"   ⚠️  Error on market {market.id}: {e}")
        
        # Summary
        print("\n" + "=" * 70)
        print("TEST SUMMARY")
        print("=" * 70)
        print(f"Markets analyzed: {markets_analyzed}")
        print(f"Signals generated: {signals_generated}")
        print(f"Errors encountered: {errors}")
        print(f"Signal rate: {(signals_generated / markets_analyzed * 100):.1f}%" if markets_analyzed > 0 else "N/A")
        
        if signals_generated > 0:
            print(f"\n✅ SUCCESS! Strategy is generating signals.")
            print(f"   {signals_generated} arbitrage opportunities detected")
        elif markets_analyzed > 0:
            print(f"\n⚠️  No signals generated (this may be normal)")
            print(f"   Try lowering min_deviation threshold")
            print(f"   Current: {strategy.min_deviation}")
        else:
            print(f"\n❌ No markets could be analyzed")
            print(f"   Check data availability")
        
        print()


if __name__ == "__main__":
    try:
        test_strategy()
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
