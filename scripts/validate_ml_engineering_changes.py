#!/usr/bin/env python3
"""
Validate ML Engineering Changes

Tests the new features added for improved backtesting performance:
1. Batch prefetching in DataProvider
2. Gap detection
3. Indicator calculator
4. New indexes performance
"""

import sys
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal

# Add project root to path
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from polytrader.core.logging import get_logger
from polytrader.core.types import Timeframe
from polytrader.data.storage import get_database

logger = get_logger(__name__)


def test_new_indexes():
    """Test that new indexes exist and improve query performance."""
    print("\n" + "="*70)
    print("TEST 1: Verifying New Indexes")
    print("="*70)
    
    db = get_database()
    
    indexes_to_check = [
        'idx_outcomes_clob_token_id',
        'idx_markets_resolved_outcome_id',
        'idx_markets_resolution_date',
        'idx_markets_status_resolution_date',
        'idx_outcomes_market_id_clob',
    ]
    
    with db.session() as session:
        from sqlalchemy import text
        
        # Check indexes exist
        result = session.execute(text("""
            SELECT indexname FROM pg_indexes 
            WHERE indexname = ANY(:names)
        """), {"names": indexes_to_check})
        
        found_indexes = [row[0] for row in result]
        
        print(f"\nExpected indexes: {len(indexes_to_check)}")
        print(f"Found indexes: {len(found_indexes)}")
        
        for idx in indexes_to_check:
            status = "✓" if idx in found_indexes else "✗"
            print(f"  {status} {idx}")
        
        # Test query performance with EXPLAIN
        print("\nQuery performance test (resolved_outcome_id lookup):")
        start = time.time()
        result = session.execute(text("""
            EXPLAIN ANALYZE
            SELECT id, question FROM markets 
            WHERE resolved_outcome_id IS NOT NULL 
            LIMIT 100
        """))
        elapsed = time.time() - start
        
        plan = "\n".join([row[0] for row in result])
        uses_index = "Index" in plan
        print(f"  Query time: {elapsed*1000:.1f}ms")
        print(f"  Uses index: {'✓ Yes' if uses_index else '✗ No'}")
        
    return len(found_indexes) == len(indexes_to_check)


def test_batch_prefetching():
    """Test batch prefetching in DataProvider."""
    print("\n" + "="*70)
    print("TEST 2: Batch Prefetching")
    print("="*70)
    
    from polytrader.backtest.data_provider import DataProvider
    
    db = get_database()
    provider = DataProvider(database=db)
    
    # Get a few market IDs with OHLCV data
    with db.session() as session:
        from sqlalchemy import text
        result = session.execute(text("""
            SELECT DISTINCT market_id FROM ohlcv_bars 
            WHERE market_id IS NOT NULL 
            LIMIT 5
        """))
        market_ids = [row[0] for row in result]
    
    if not market_ids:
        print("  ✗ No markets with OHLCV data found")
        return False
    
    print(f"\nTesting with {len(market_ids)} markets...")
    
    # Test prefetch
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=30)
    
    start = time.time()
    provider.prefetch_market_data(
        market_ids=market_ids,
        start_date=start_date,
        end_date=end_date,
        timeframes=[Timeframe.HOUR_1],
    )
    prefetch_time = time.time() - start
    
    print(f"  Prefetch time: {prefetch_time:.2f}s")
    print(f"  Prefetched: {provider._prefetched}")
    print(f"  Markets loaded: {len(provider._prefetch_markets)}")
    print(f"  Outcomes loaded: {sum(len(o) for o in provider._prefetch_outcomes.values())}")
    
    # Test get_prefetched_market_state
    if market_ids:
        test_market = market_ids[0]
        test_time = end_date - timedelta(days=1)
        
        start = time.time()
        state = provider.get_prefetched_market_state(test_market, test_time, Timeframe.HOUR_1)
        state_time = time.time() - start
        
        print(f"\n  get_prefetched_market_state() time: {state_time*1000:.2f}ms")
        if state:
            print(f"  ✓ Market: {state['market'].question[:50]}...")
            print(f"  ✓ Outcomes: {len(state['outcomes'])}")
            print(f"  ✓ OHLCV bars: {len(state['ohlcv_bars'])}")
            print(f"  ✓ Orderbook: {'Yes' if state['orderbook'] else 'No'}")
        else:
            print("  ✗ No state returned")
    
    # Cleanup
    provider.clear_prefetch()
    
    return provider._prefetched == False  # Should be cleared


def test_gap_detection():
    """Test gap detection in DataProvider."""
    print("\n" + "="*70)
    print("TEST 3: Gap Detection")
    print("="*70)
    
    from polytrader.backtest.data_provider import DataProvider
    from polytrader.core.models import OHLCVBar
    
    provider = DataProvider()
    
    # Create test bars with a gap
    now = datetime.now(timezone.utc)
    test_bars = [
        OHLCVBar(
            market_id="test",
            outcome_id="test",
            timestamp=now - timedelta(hours=5),
            timeframe=Timeframe.HOUR_1,
            open=Decimal("0.5"),
            high=Decimal("0.6"),
            low=Decimal("0.4"),
            close=Decimal("0.55"),
            volume=Decimal("1000"),
        ),
        OHLCVBar(
            market_id="test",
            outcome_id="test",
            timestamp=now - timedelta(hours=4),
            timeframe=Timeframe.HOUR_1,
            open=Decimal("0.55"),
            high=Decimal("0.65"),
            low=Decimal("0.5"),
            close=Decimal("0.6"),
            volume=Decimal("1200"),
        ),
        # Gap here (missing hours 3, 2)
        OHLCVBar(
            market_id="test",
            outcome_id="test",
            timestamp=now - timedelta(hours=1),
            timeframe=Timeframe.HOUR_1,
            open=Decimal("0.6"),
            high=Decimal("0.7"),
            low=Decimal("0.55"),
            close=Decimal("0.65"),
            volume=Decimal("1500"),
        ),
    ]
    
    gaps = provider.detect_gaps(test_bars, Timeframe.HOUR_1)
    
    print(f"\n  Test bars: {len(test_bars)}")
    print(f"  Gaps detected: {len(gaps)}")
    
    if gaps:
        for gap_start, gap_end, missing in gaps:
            print(f"  ✓ Gap: {gap_start} to {gap_end} ({missing} missing bars)")
        return True
    else:
        print("  ✗ Expected 1 gap, found 0")
        return False


def test_indicator_calculator():
    """Test indicator calculator."""
    print("\n" + "="*70)
    print("TEST 4: Indicator Calculator")
    print("="*70)
    
    import pandas as pd
    import numpy as np
    from polytrader.analytics.indicators import IndicatorCalculator
    
    calculator = IndicatorCalculator()
    
    # Create test OHLCV data
    np.random.seed(42)
    dates = pd.date_range(end=datetime.now(timezone.utc), periods=100, freq='1h')
    
    # Simulate price data
    close = 0.5 + np.cumsum(np.random.randn(100) * 0.01)
    close = np.clip(close, 0.1, 0.9)
    
    df = pd.DataFrame({
        'open': close + np.random.randn(100) * 0.005,
        'high': close + np.abs(np.random.randn(100) * 0.01),
        'low': close - np.abs(np.random.randn(100) * 0.01),
        'close': close,
        'volume': np.random.randint(1000, 10000, 100),
    }, index=dates)
    
    print(f"\n  Test data: {len(df)} bars")
    
    # Calculate indicators
    start = time.time()
    result = calculator.calculate_all_indicators(df)
    calc_time = time.time() - start
    
    print(f"  Calculation time: {calc_time*1000:.1f}ms")
    
    # Check indicators were calculated
    expected_columns = [
        'rsi_14', 'macd', 'macd_signal', 'sma_20', 'sma_50',
        'bollinger_upper', 'bollinger_lower', 'atr_14', 'adx_14'
    ]
    
    found_columns = [col for col in expected_columns if col in result.columns]
    print(f"  Expected indicators: {len(expected_columns)}")
    print(f"  Found indicators: {len(found_columns)}")
    
    # Show sample values
    print("\n  Sample indicator values (last row):")
    last_row = result.iloc[-1]
    for col in found_columns[:5]:
        val = last_row[col]
        print(f"    {col}: {val:.4f}" if pd.notna(val) else f"    {col}: NaN")
    
    return len(found_columns) == len(expected_columns)


def test_data_coverage():
    """Test data coverage calculation."""
    print("\n" + "="*70)
    print("TEST 5: Data Coverage Calculation")
    print("="*70)
    
    from polytrader.backtest.data_provider import DataProvider
    
    db = get_database()
    provider = DataProvider(database=db)
    
    # Get a market with OHLCV data
    with db.session() as session:
        from sqlalchemy import text
        result = session.execute(text("""
            SELECT market_id, outcome_id, COUNT(*) as bar_count
            FROM ohlcv_bars 
            WHERE market_id IS NOT NULL AND outcome_id IS NOT NULL
            GROUP BY market_id, outcome_id
            HAVING COUNT(*) > 50
            LIMIT 1
        """))
        row = result.fetchone()
    
    if not row:
        print("  ✗ No markets with sufficient OHLCV data found")
        return False
    
    market_id, outcome_id, bar_count = row
    print(f"\n  Testing market: {market_id[:16]}...")
    print(f"  Outcome: {outcome_id[:16]}...")
    print(f"  Total bars: {bar_count}")
    
    # Get coverage
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=7)
    
    coverage = provider.get_data_coverage(
        market_id=market_id,
        outcome_id=outcome_id,
        start_date=start_date,
        end_date=end_date,
        timeframe=Timeframe.HOUR_1,
    )
    
    print(f"\n  Coverage stats (last 7 days, 1h):")
    print(f"    Expected bars: {coverage['expected_bars']}")
    print(f"    Actual bars: {coverage['actual_bars']}")
    print(f"    Coverage: {coverage['coverage_pct']:.1f}%")
    print(f"    Gaps detected: {coverage['gap_count']}")
    
    return True


def main():
    """Run all validation tests."""
    print("\n" + "="*70)
    print("ML ENGINEERING CHANGES VALIDATION")
    print("="*70)
    print(f"Started: {datetime.now(timezone.utc).isoformat()}")
    
    results = {}
    
    # Run tests
    tests = [
        ("New Indexes", test_new_indexes),
        ("Batch Prefetching", test_batch_prefetching),
        ("Gap Detection", test_gap_detection),
        ("Indicator Calculator", test_indicator_calculator),
        ("Data Coverage", test_data_coverage),
    ]
    
    for name, test_func in tests:
        try:
            results[name] = test_func()
        except Exception as e:
            print(f"\n  ✗ ERROR: {e}")
            import traceback
            traceback.print_exc()
            results[name] = False
    
    # Summary
    print("\n" + "="*70)
    print("VALIDATION SUMMARY")
    print("="*70)
    
    passed = sum(1 for v in results.values() if v)
    total = len(results)
    
    for name, result in results.items():
        status = "✓ PASS" if result else "✗ FAIL"
        print(f"  {status}: {name}")
    
    print(f"\nTotal: {passed}/{total} tests passed")
    print("="*70)
    
    return passed == total


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
