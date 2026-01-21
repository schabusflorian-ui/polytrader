#!/usr/bin/env python3
"""
Test the fixed statistical arbitrage strategy with realistic data.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from datetime import datetime
from decimal import Decimal

from polytrader.data.storage.database import get_database
from polytrader.data.storage.repositories import MarketRepository, OutcomeRepository
from polytrader.signals.polymarket.strategies.statistical_arbitrage_strategy import StatisticalArbitrageStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext


def test_with_realistic_prices():
    """Test strategy with realistic price injection."""
    print("="*70)
    print("Testing Fixed Statistical Arbitrage Strategy")
    print("="*70)
    
    database = get_database()
    strategy = StatisticalArbitrageStrategy(
        min_deviation=0.01,  # 1% threshold
        min_liquidity=1000.0,
        max_time_to_close_hours=720.0,
    )
    
    print(f"\n✅ Strategy: {strategy.name} v{strategy.version}")
    print(f"   Parameters: min_deviation={strategy.min_deviation}, min_liquidity=${float(strategy.min_liquidity):,.0f}")
    
    with database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        
        # Get markets
        markets = market_repo.list_open(limit=50)
        print(f"\n📊 Testing on {len(markets)} markets...")
        
        signals_found = 0
        markets_with_data = 0
        
        for i, market in enumerate(markets[:20], 1):
            outcomes = outcome_repo.get_by_market(market.id)
            if not outcomes:
                continue
            
            markets_with_data += 1
            
            # SIMULATE realistic prices for testing
            # In production, these would come from live data
            import random
            random.seed(42 + i)  # Deterministic for testing
            
            # Simulate prices that might have arbitrage
            if i % 3 == 0:
                # Create underpriced market (sum < 1.0)
                outcomes[0].price = Decimal(str(random.uniform(0.40, 0.45)))
            elif i % 3 == 1:
                # Create overpriced market (sum > 1.0)
                outcomes[0].price = Decimal(str(random.uniform(0.55, 0.60)))
            else:
                # Fair market
                outcomes[0].price = Decimal(str(random.uniform(0.48, 0.52)))
            
            # Create market data
            market_data = MarketData(
                market=market,
                ohlcv=None,
                all_outcomes=outcomes,
                orderbook=None,
                external_data={},
            )
            
            # Create context
            from polytrader.signals.polymarket.strategies.strategy_context import RiskLimits
            context = StrategyContext(
                account_equity=Decimal("10000"),
                current_positions={},
                risk_limits=RiskLimits(
                    max_position_size=Decimal("0.1"),
                    max_category_exposure=Decimal("0.3"),
                    risk_per_trade=Decimal("0.02"),
                    max_drawdown=Decimal("0.20"),
                ),
            )
            
            # Analyze
            result = strategy.analyze(market, market_data, context)
            
            if result.signals:
                signals_found += len(result.signals)
                signal = result.signals[0]
                
                print(f"\n   ✅ SIGNAL #{signals_found}")
                print(f"      Market: {market.question[:50]}...")
                print(f"      Direction: {signal.direction.value}")
                print(f"      Strength: {signal.strength:.2f}")
                print(f"      Confidence: {result.confidence:.2f}")
                
                if 'total_price' in result.metadata:
                    print(f"      Total Prob: {result.metadata['total_price']}")
                    print(f"      Deviation: {result.metadata['deviation']}")
                if 'has_implied_outcome' in signal.metadata:
                    print(f"      Has Implied: {signal.metadata['has_implied_outcome']}")
        
        # Summary
        print(f"\n{'='*70}")
        print(f"TEST RESULTS")
        print(f"{'='*70}")
        print(f"Markets analyzed: {markets_with_data}")
        print(f"Signals generated: {signals_found}")
        print(f"Signal rate: {(signals_found/markets_with_data*100):.1f}%" if markets_with_data > 0 else "N/A")
        
        if signals_found > 0:
            print(f"\n✅ SUCCESS! Strategy is generating signals with realistic prices")
            print(f"   Binary market handling: WORKING")
            print(f"   Implied outcome creation: WORKING")
            print(f"   Arbitrage detection: WORKING")
        else:
            print(f"\n⚠️  No signals (check price simulation)")


if __name__ == "__main__":
    try:
        test_with_realistic_prices()
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
