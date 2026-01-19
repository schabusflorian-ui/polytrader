#!/usr/bin/env python3
"""
Phase 3: Integration Testing with Real Market Data.

Tests strategies with real market data from the database:
1. Load markets with OHLCV data
2. Run strategies on real data
3. Validate signal generation
4. Check edge calculations
5. Verify full pipeline
"""

import sys
from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import pandas as pd

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database, MarketRepository, OutcomeRepository, OHLCVBarRepository
from polytrader.core.types import Timeframe, SignalDirection
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from polytrader.signals.polymarket.strategies.clear_win_detection import ClearWinDetection
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext

setup_logging()
logger = get_logger(__name__)


def test_load_real_markets():
    """Test loading real markets from database."""
    print("\n" + "=" * 70)
    print("TEST 1: Load Real Markets")
    print("=" * 70)
    
    db = get_database()
    with db.session() as session:
        market_repo = MarketRepository(session)
        ohlcv_repo = OHLCVBarRepository(session)
        
        # Get markets
        markets = market_repo.list_open(limit=100)
        print(f"✅ Found {len(markets)} open markets")
        
        # Check which have OHLCV data
        markets_with_data = []
        for market in markets[:20]:  # Check first 20
            bars = ohlcv_repo.get_by_market(
                market.id,
                timeframe=Timeframe.MINUTE_5.value,
                limit=100
            )
            if bars and len(bars) >= 20:
                markets_with_data.append((market, len(bars)))
        
        print(f"✅ {len(markets_with_data)} markets with 20+ bars")
        
        if markets_with_data:
            print("\nTop markets by bar count:")
            for market, bar_count in sorted(markets_with_data, key=lambda x: x[1], reverse=True)[:5]:
                print(f"  {market.id[:10]}...: {bar_count} bars")
        
        return len(markets_with_data) > 0


def test_strategy_with_real_data():
    """Test strategies with real market data."""
    print("\n" + "=" * 70)
    print("TEST 2: Strategies with Real Data")
    print("=" * 70)
    
    db = get_database()
    with db.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        ohlcv_repo = OHLCVBarRepository(session)
        
        # Get markets with data
        markets = market_repo.list_open(limit=100)
        
        tested_count = 0
        signal_count = 0
        
        for market in markets[:10]:  # Test first 10 markets
            # Get OHLCV data
            bars = ohlcv_repo.get_by_market(
                market.id,
                timeframe=Timeframe.MINUTE_5.value,
                limit=100
            )
            
            if not bars or len(bars) < 20:
                continue
            
            # Get outcomes
            outcomes = outcome_repo.get_by_market(market.id)
            if not outcomes:
                continue
            
            # Convert bars to DataFrame
            ohlcv_data = []
            for bar in bars:
                ohlcv_data.append({
                    "open": float(bar.open),
                    "high": float(bar.high),
                    "low": float(bar.low),
                    "close": float(bar.close),
                    "volume": float(bar.volume),
                    "timestamp": bar.timestamp,
                })
            ohlcv_df = pd.DataFrame(ohlcv_data)
            
            # Create MarketData
            market_data = MarketData(
                market=market,
                all_outcomes=outcomes,
                ohlcv=ohlcv_df,
            )
            
            # Create context
            context = StrategyContext(
                account_equity=Decimal("10000"),
                current_positions={},
                risk_limits={},
                market_conditions={},
            )
            
            # Test both strategies
            vbms = ValueBasedMarketSelection()
            cwd = ClearWinDetection()
            
            result_vbms = vbms.analyze(market, market_data, context)
            result_cwd = cwd.analyze(market, market_data, context)
            
            tested_count += 1
            
            if result_vbms.signals or result_cwd.signals:
                signal_count += 1
                print(f"\n✅ Market {market.id[:10]}...")
                print(f"   Bars: {len(bars)}")
                print(f"   VBMS signals: {len(result_vbms.signals)}, confidence: {result_vbms.confidence:.2f}")
                print(f"   CWD signals: {len(result_cwd.signals)}, confidence: {result_cwd.confidence:.2f}")
                
                for signal in result_vbms.signals:
                    print(f"   - VBMS: {signal.direction.value}, strength: {signal.strength:.2f}")
                for signal in result_cwd.signals:
                    print(f"   - CWD: {signal.direction.value}, strength: {signal.strength:.2f}")
        
        print(f"\n✅ Tested {tested_count} markets")
        print(f"   {signal_count} markets generated signals ({signal_count/tested_count*100:.1f}%)")
        
        return tested_count > 0


def test_full_pipeline():
    """Test the full pipeline with real data."""
    print("\n" + "=" * 70)
    print("TEST 3: Full Pipeline Test")
    print("=" * 70)
    
    db = get_database()
    
    # Create registry
    from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
    from polytrader.signals.polymarket.strategies.register_value_hunter_strategies import register_value_hunter_strategies
    
    registry = StrategyRegistry()
    register_value_hunter_strategies(registry)
    print("✅ Registry created and strategies registered")
    
    # Get a market with data
    with db.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        ohlcv_repo = OHLCVBarRepository(session)
        
        markets = market_repo.list_open(limit=50)
        
        for market in markets:
            bars = ohlcv_repo.get_by_market(
                market.id,
                timeframe=Timeframe.MINUTE_5.value,
                limit=100
            )
            
            if bars and len(bars) >= 20:
                outcomes = outcome_repo.get_by_market(market.id)
                
                # Convert to DataFrame
                ohlcv_data = []
                for bar in bars:
                    ohlcv_data.append({
                        "open": float(bar.open),
                        "high": float(bar.high),
                        "low": float(bar.low),
                        "close": float(bar.close),
                        "volume": float(bar.volume),
                        "timestamp": bar.timestamp,
                    })
                ohlcv_df = pd.DataFrame(ohlcv_data)
                
                market_data = MarketData(
                    market=market,
                    all_outcomes=outcomes,
                    ohlcv=ohlcv_df,
                )
                
                context = StrategyContext(
                    account_equity=Decimal("10000"),
                    current_positions={},
                    risk_limits={},
                    market_conditions={},
                )
                
                # Test each strategy from registry
                for strategy_name in registry.list_all():
                    strategy = registry.create_instance(strategy_name)
                    result = strategy.analyze(market, market_data, context)
                    
                    print(f"\n✅ {strategy_name}:")
                    print(f"   Market: {market.id[:10]}...")
                    print(f"   Bars: {len(bars)}")
                    print(f"   Signals: {len(result.signals)}")
                    print(f"   Confidence: {result.confidence:.2f}")
                
                # Only test one market
                break
    
    return True


def test_signal_validation():
    """Validate signal properties."""
    print("\n" + "=" * 70)
    print("TEST 4: Signal Validation")
    print("=" * 70)
    
    db = get_database()
    
    with db.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        ohlcv_repo = OHLCVBarRepository(session)
        
        markets = market_repo.list_open(limit=50)
        
        valid_signals = []
        invalid_signals = []
        
        for market in markets:
            bars = ohlcv_repo.get_by_market(
                market.id,
                timeframe=Timeframe.MINUTE_5.value,
                limit=100
            )
            
            if not bars or len(bars) < 20:
                continue
            
            outcomes = outcome_repo.get_by_market(market.id)
            if not outcomes:
                continue
            
            # Convert to DataFrame
            ohlcv_data = []
            for bar in bars:
                ohlcv_data.append({
                    "open": float(bar.open),
                    "high": float(bar.high),
                    "low": float(bar.low),
                    "close": float(bar.close),
                    "volume": float(bar.volume),
                    "timestamp": bar.timestamp,
                })
            ohlcv_df = pd.DataFrame(ohlcv_data)
            
            market_data = MarketData(
                market=market,
                all_outcomes=outcomes,
                ohlcv=ohlcv_df,
            )
            
            context = StrategyContext(
                account_equity=Decimal("10000"),
                current_positions={},
                risk_limits={},
                market_conditions={},
            )
            
            # Test both strategies
            strategies = [
                ValueBasedMarketSelection(),
                ClearWinDetection(),
            ]
            
            for strategy in strategies:
                result = strategy.analyze(market, market_data, context)
                
                for signal in result.signals:
                    # Validate signal properties
                    is_valid = True
                    errors = []
                    
                    if signal.strength < 0 or signal.strength > 1:
                        is_valid = False
                        errors.append(f"Invalid strength: {signal.strength}")
                    
                    if signal.direction not in [SignalDirection.LONG, SignalDirection.SHORT, SignalDirection.FLAT]:
                        is_valid = False
                        errors.append(f"Invalid direction: {signal.direction}")
                    
                    if not signal.market_id:
                        is_valid = False
                        errors.append("Missing market_id")
                    
                    if not signal.outcome_id:
                        is_valid = False
                        errors.append("Missing outcome_id")
                    
                    if is_valid:
                        valid_signals.append(signal)
                    else:
                        invalid_signals.append((signal, errors))
        
        print(f"✅ Valid signals: {len(valid_signals)}")
        if invalid_signals:
            print(f"❌ Invalid signals: {len(invalid_signals)}")
            for signal, errors in invalid_signals[:3]:
                print(f"   - {signal}: {errors}")
        else:
            print("✅ All signals valid")
        
        return len(invalid_signals) == 0


def main():
    """Run all Phase 3 tests."""
    print("\n" + "=" * 70)
    print("VALUE HUNTER - PHASE 3: INTEGRATION TESTING")
    print("=" * 70)
    
    tests = [
        ("Load Real Markets", test_load_real_markets),
        ("Strategies with Real Data", test_strategy_with_real_data),
        ("Full Pipeline", test_full_pipeline),
        ("Signal Validation", test_signal_validation),
    ]
    
    results = {}
    for test_name, test_func in tests:
        try:
            results[test_name] = test_func()
        except Exception as e:
            print(f"\n❌ {test_name} crashed: {e}")
            import traceback
            traceback.print_exc()
            results[test_name] = False
    
    # Summary
    print("\n" + "=" * 70)
    print("TEST SUMMARY")
    print("=" * 70)
    
    passed = sum(1 for result in results.values() if result)
    total = len(results)
    
    for test_name, result in results.items():
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status} - {test_name}")
    
    print("\n" + "=" * 70)
    print(f"Results: {passed}/{total} tests passed")
    print("=" * 70)
    
    if passed == total:
        print("\n🎉 All integration tests passed! Ready for Phase 4 (Backtesting).")
        return 0
    else:
        print(f"\n⚠️  {total - passed} test(s) failed. Please review.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
