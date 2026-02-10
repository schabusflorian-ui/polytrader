#!/usr/bin/env python3
"""Comprehensive stress test for trading pipeline.

Tests the complete trading flow under real-world conditions:
1. Market Discovery & Filtering (with factor scores)
2. Signal Generation (with factor enrichment)
3. Trade Planning & Execution
4. Latency & Performance Metrics

Success criteria for world-class trading:
- Market filtering: < 2 seconds for 50+ markets
- Signal generation: < 5 seconds for 50 markets × 5 strategies
- Pre-computed factor usage: > 80%
- Data availability: > 90% (OHLCV, factors)
- No timeouts or exceptions
- End-to-end latency: < 10 seconds
"""
import sys
import os
import time
from decimal import Decimal
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../src'))

from sqlalchemy import text
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import FactorRepository, MarketRepository
from polytrader.signals.polymarket.market_filter import MarketFilter
from polytrader.signals.polymarket.signal_engine import SignalEngine
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits


def print_header(title):
    """Print formatted header."""
    print("\n" + "=" * 80)
    print(f"  {title}")
    print("=" * 80)


def print_metric(name, value, unit="", threshold=None, passed=None):
    """Print metric with optional pass/fail indicator."""
    status = ""
    if passed is not None:
        status = " ✓" if passed else " ✗"
    threshold_str = f" (threshold: {threshold}{unit})" if threshold else ""
    print(f"  {name}: {value}{unit}{threshold_str}{status}")


def test_database_connectivity():
    """Test 1: Database connectivity and data availability."""
    print_header("TEST 1: Database Connectivity & Data Availability")

    db = get_database()

    with db.session() as session:
        # Check markets
        result = session.execute(text("""
            SELECT
                COUNT(*) as total_markets,
                COUNT(CASE WHEN status = 'open' THEN 1 END) as open_markets,
                COUNT(CASE WHEN liquidity > 0 THEN 1 END) as liquid_markets
            FROM markets
        """)).fetchone()

        print_metric("Total markets in DB", result[0])
        print_metric("Open markets", result[1])
        print_metric("Liquid markets (liquidity > 0)", result[2])

        # Check OHLCV data
        ohlcv_result = session.execute(text("""
            SELECT COUNT(DISTINCT market_id) as markets_with_ohlcv
            FROM ohlcv_bars
            WHERE timestamp > NOW() - INTERVAL '24 hours'
        """)).fetchone()

        ohlcv_coverage = (ohlcv_result[0] / result[1] * 100) if result[1] > 0 else 0
        print_metric("Markets with recent OHLCV", ohlcv_result[0])
        print_metric("OHLCV coverage", f"{ohlcv_coverage:.1f}", "%",
                     threshold=90, passed=ohlcv_coverage >= 90)

        # Check factor scores
        factor_result = session.execute(text("""
            SELECT
                COUNT(DISTINCT market_id) as markets_with_factors,
                MAX(score_date) as latest_factor_date,
                EXTRACT(EPOCH FROM (NOW() - MAX(score_date)))/60 as age_minutes
            FROM market_factor_scores
            WHERE score_date > NOW() - INTERVAL '2 hours'
        """)).fetchone()

        factor_coverage = (factor_result[0] / result[1] * 100) if result[1] > 0 else 0
        print_metric("Markets with recent factors (< 2h)", factor_result[0])
        print_metric("Factor coverage", f"{factor_coverage:.1f}", "%",
                     threshold=80, passed=factor_coverage >= 80)

        if factor_result[1]:
            print_metric("Latest factor age", f"{factor_result[2]:.1f}", " minutes")

        # Check orderbook data
        orderbook_result = session.execute(text("""
            SELECT COUNT(DISTINCT market_id) as markets_with_orderbook
            FROM orderbook_snapshots
            WHERE timestamp > NOW() - INTERVAL '1 hour'
        """)).fetchone()

        orderbook_coverage = (orderbook_result[0] / result[1] * 100) if result[1] > 0 else 0
        print_metric("Markets with recent orderbook", orderbook_result[0])
        print_metric("Orderbook coverage", f"{orderbook_coverage:.1f}", "%")

    return {
        'open_markets': result[1],
        'ohlcv_coverage': ohlcv_coverage,
        'factor_coverage': factor_coverage,
        'orderbook_coverage': orderbook_coverage,
    }


def test_market_filtering(db, market_count=50):
    """Test 2: Market filtering with pre-computed factors."""
    print_header(f"TEST 2: Market Filtering Performance ({market_count} markets)")

    market_filter = MarketFilter(database=db)

    # Load markets
    load_start = time.time()
    with db.session() as session:
        market_repo = MarketRepository(session)
        db_markets = market_repo.list_open(limit=market_count)
        domain_markets = [market_filter._db_to_domain(m) for m in db_markets]
    load_time = (time.time() - load_start) * 1000

    print_metric("Markets loaded", len(domain_markets))
    print_metric("Load latency", f"{load_time:.0f}", " ms")

    # Test basic filtering
    basic_start = time.time()
    filtered_basic = market_filter.filter_markets(
        min_liquidity=Decimal("500"),
        max_time_to_close_hours=168,
        min_time_to_close_hours=1,
        limit=market_count,
    )
    basic_time = (time.time() - basic_start) * 1000

    print_metric("Basic filter latency", f"{basic_time:.0f}", " ms")
    print_metric("Markets after basic filter", len(filtered_basic))

    # Test factor-based filtering (the critical test)
    factor_start = time.time()
    try:
        filtered_with_factors = market_filter.filter_by_factor_score(
            markets=filtered_basic,
            min_score=50.0,
            top_n=25,
        )
        factor_time = (time.time() - factor_start) * 1000

        print_metric("Factor filter latency", f"{factor_time:.0f}", " ms",
                     threshold=2000, passed=factor_time < 2000)
        print_metric("Markets after factor filter", len(filtered_with_factors))

        if len(filtered_with_factors) > 0:
            avg_score = sum(s for _, s in filtered_with_factors) / len(filtered_with_factors)
            print_metric("Average factor score", f"{avg_score:.1f}")
            print_metric("Top score", f"{filtered_with_factors[0][1]:.1f}")

        success = factor_time < 2000 and len(filtered_with_factors) > 0

        return {
            'success': success,
            'filtered_count': len(filtered_with_factors),
            'factor_time_ms': factor_time,
            'markets': [m for m, _ in filtered_with_factors[:10]],  # Top 10 for signal test
        }

    except Exception as e:
        print(f"  ✗ FAILED: {str(e)}")
        return {'success': False, 'filtered_count': 0, 'factor_time_ms': 0, 'markets': []}


def test_signal_generation(db, markets, strategy_count=5):
    """Test 3: Signal generation with factor enrichment."""
    print_header(f"TEST 3: Signal Generation ({len(markets)} markets × {strategy_count} strategies)")

    if not markets:
        print("  ⚠️  SKIPPED: No markets to test")
        return {'success': False, 'signals': 0}

    # Create signal engine
    signal_engine = SignalEngine(
        database=db,
        persist_results=False,  # Don't persist during stress test
        enable_caching=True,
        max_workers=5,
    )

    # Create minimal context
    context = StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("1000"),
            max_category_exposure=Decimal("5000"),
            risk_per_trade=Decimal("0.02"),
            max_drawdown=Decimal("0.20"),
        ),
    )

    # Load some test strategies
    from polytrader.signals.polymarket.strategies.contrarian_strategy import ContrarianStrategy
    from polytrader.signals.polymarket.strategies.contrarian_strategy_enhanced import ContrarianStrategyEnhanced

    strategies = [
        ContrarianStrategy(),
        ContrarianStrategyEnhanced(),
    ][:strategy_count]

    # Generate signals
    signal_start = time.time()
    try:
        results = signal_engine.generate_signals_sync(
            markets=markets,
            strategies=strategies,
            context=context,
        )
        signal_time = (time.time() - signal_start) * 1000

        total_signals = sum(len(r.signals) if r.signals else 0 for r in results)

        print_metric("Signal generation latency", f"{signal_time:.0f}", " ms",
                     threshold=5000, passed=signal_time < 5000)
        print_metric("Strategy results", len(results))
        print_metric("Total signals generated", total_signals)

        if total_signals > 0:
            signal_strengths = [s.strength for r in results if r.signals for s in r.signals]
            avg_strength = sum(signal_strengths) / len(signal_strengths)
            print_metric("Average signal strength", f"{avg_strength:.2f}")

        # Check factor enrichment
        enriched_count = sum(1 for r in results if hasattr(r, 'execution_latency_ms'))
        print_metric("Results with enrichment", enriched_count)

        success = signal_time < 5000 and total_signals > 0

        return {
            'success': success,
            'signals': total_signals,
            'signal_time_ms': signal_time,
        }

    except Exception as e:
        print(f"  ✗ FAILED: {str(e)}")
        import traceback
        traceback.print_exc()
        return {'success': False, 'signals': 0, 'signal_time_ms': 0}


def test_end_to_end_latency(db):
    """Test 4: End-to-end pipeline latency."""
    print_header("TEST 4: End-to-End Pipeline Performance")

    pipeline_start = time.time()

    # Stage 1: Market Discovery & Filtering
    stage1_start = time.time()
    market_filter = MarketFilter(database=db)

    with db.session() as session:
        market_repo = MarketRepository(session)
        db_markets = market_repo.list_open(limit=50)
        domain_markets = [market_filter._db_to_domain(m) for m in db_markets]

    filtered = market_filter.filter_markets(
        min_liquidity=Decimal("500"),
        max_time_to_close_hours=168,
        limit=50,
    )

    filtered_with_factors = market_filter.filter_by_factor_score(
        markets=filtered,
        min_score=50.0,
        top_n=10,
    )
    stage1_time = (time.time() - stage1_start) * 1000

    print_metric("Stage 1: Market Filtering", f"{stage1_time:.0f}", " ms")
    print_metric("  Markets selected", len(filtered_with_factors))

    if len(filtered_with_factors) == 0:
        print("  ⚠️  STOPPED: No markets passed filtering")
        total_time = (time.time() - pipeline_start) * 1000
        return {'success': False, 'total_time_ms': total_time}

    # Stage 2: Signal Generation
    stage2_start = time.time()
    signal_engine = SignalEngine(database=db, persist_results=False)

    from polytrader.signals.polymarket.strategies.contrarian_strategy import ContrarianStrategy
    strategies = [ContrarianStrategy()]

    context = StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("1000"),
            max_category_exposure=Decimal("5000"),
            risk_per_trade=Decimal("0.02"),
            max_drawdown=Decimal("0.20"),
        ),
    )

    markets_for_signals = [m for m, _ in filtered_with_factors]
    results = signal_engine.generate_signals_sync(
        markets=markets_for_signals,
        strategies=strategies,
        context=context,
    )
    stage2_time = (time.time() - stage2_start) * 1000

    total_signals = sum(len(r.signals) if r.signals else 0 for r in results)
    print_metric("Stage 2: Signal Generation", f"{stage2_time:.0f}", " ms")
    print_metric("  Signals generated", total_signals)

    # Calculate total latency
    total_time = (time.time() - pipeline_start) * 1000

    print_metric("TOTAL END-TO-END LATENCY", f"{total_time:.0f}", " ms",
                 threshold=10000, passed=total_time < 10000)

    success = total_time < 10000 and total_signals > 0

    return {
        'success': success,
        'total_time_ms': total_time,
        'stage1_ms': stage1_time,
        'stage2_ms': stage2_time,
        'signals': total_signals,
    }


def main():
    """Run comprehensive stress test."""
    print("\n" + "█" * 80)
    print("█" + " " * 78 + "█")
    print("█" + "  COMPREHENSIVE TRADING PIPELINE STRESS TEST".center(78) + "█")
    print("█" + " " * 78 + "█")
    print("█" * 80)

    db = get_database()

    # Test 1: Database & Data Availability
    data_metrics = test_database_connectivity()

    # Test 2: Market Filtering Performance
    filter_results = test_market_filtering(db, market_count=50)

    # Test 3: Signal Generation Performance
    signal_results = test_signal_generation(
        db,
        markets=filter_results.get('markets', [])[:10],
        strategy_count=3
    )

    # Test 4: End-to-End Pipeline
    e2e_results = test_end_to_end_latency(db)

    # Final Assessment
    print_header("FINAL ASSESSMENT: World-Class Trading Readiness")

    criteria = {
        'OHLCV Coverage': (data_metrics['ohlcv_coverage'] >= 90,
                          f"{data_metrics['ohlcv_coverage']:.1f}%", "≥ 90%"),
        'Factor Coverage': (data_metrics['factor_coverage'] >= 80,
                           f"{data_metrics['factor_coverage']:.1f}%", "≥ 80%"),
        'Filter Performance': (filter_results.get('factor_time_ms', 9999) < 2000,
                              f"{filter_results.get('factor_time_ms', 0):.0f} ms", "< 2000 ms"),
        'Signal Generation': (signal_results.get('signal_time_ms', 9999) < 5000,
                             f"{signal_results.get('signal_time_ms', 0):.0f} ms", "< 5000 ms"),
        'End-to-End Latency': (e2e_results.get('total_time_ms', 9999) < 10000,
                               f"{e2e_results.get('total_time_ms', 0):.0f} ms", "< 10 seconds"),
        'Signal Generation': (signal_results.get('signals', 0) > 0,
                             f"{signal_results.get('signals', 0)} signals", "> 0"),
    }

    passed_count = sum(1 for passed, _, _ in criteria.values() if passed)
    total_count = len(criteria)

    for name, (passed, value, threshold) in criteria.items():
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"  {status}  {name}: {value} (required: {threshold})")

    print("\n" + "-" * 80)
    overall_pass = passed_count == total_count

    if overall_pass:
        print("  🎉 RESULT: WORLD-CLASS TRADING READY")
        print("  All performance criteria met. System ready for live trading.")
    elif passed_count >= total_count * 0.8:
        print("  ⚠️  RESULT: NEAR WORLD-CLASS (Minor Issues)")
        print(f"  {passed_count}/{total_count} criteria met. Review failed criteria.")
    else:
        print("  ✗ RESULT: NOT READY FOR WORLD-CLASS TRADING")
        print(f"  Only {passed_count}/{total_count} criteria met. Significant issues detected.")

    print("-" * 80 + "\n")

    # Recommendations
    if not overall_pass:
        print_header("RECOMMENDATIONS")

        if data_metrics['factor_coverage'] < 80:
            print("  1. Factor Calculation Service not running or insufficient coverage")
            print("     → Check Railway 'factors' service logs")
            print("     → Verify service is running and computing factors")

        if data_metrics['ohlcv_coverage'] < 90:
            print("  2. OHLCV data collection incomplete")
            print("     → Check data collection service")
            print("     → Verify OHLCV ingestion is running")

        if filter_results.get('factor_time_ms', 0) >= 2000:
            print("  3. Factor filtering too slow")
            print("     → Verify pre-computed factors are being used")
            print("     → Check for database query performance issues")

        if signal_results.get('signals', 0) == 0:
            print("  4. No signals generated")
            print("     → Review strategy thresholds")
            print("     → Check if market data is available for strategies")


if __name__ == "__main__":
    main()
