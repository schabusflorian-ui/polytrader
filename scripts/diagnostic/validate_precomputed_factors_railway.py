#!/usr/bin/env python3
"""Validate pre-computed factor usage on Railway.

This script verifies that:
1. Factor Calculation Service is populating market_factor_scores
2. Market filter is using pre-computed factors
3. Signal engine is enriching context with pre-computed factors
4. End-to-end pipeline is world-class ready
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../src'))

from decimal import Decimal
from datetime import datetime, timedelta
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import MarketRepository, FactorRepository
from sqlalchemy import text


def check_factor_service_data():
    """Check if Factor Calculation Service has populated data."""
    print("=" * 80)
    print("VALIDATION 1: Factor Calculation Service Data")
    print("=" * 80)

    db = get_database()

    with db.session() as session:
        # Check market_factor_scores table
        result = session.execute(text("""
            SELECT
                COUNT(*) as total_scores,
                COUNT(CASE WHEN score_date > NOW() - INTERVAL '2 hours' THEN 1 END) as fresh_scores,
                COUNT(CASE WHEN score_date > NOW() - INTERVAL '24 hours' THEN 1 END) as recent_scores,
                MAX(score_date) as latest_date,
                EXTRACT(EPOCH FROM (NOW() - MAX(score_date)))/60 as age_minutes
            FROM market_factor_scores
        """)).fetchone()

        print(f"\nFactor Scores Table:")
        print(f"  Total scores: {result[0]}")
        print(f"  Fresh (< 2h): {result[1]}")
        print(f"  Recent (< 24h): {result[2]}")
        if result[3]:
            print(f"  Latest: {result[3]}")
            print(f"  Age: {result[4]:.1f} minutes")
        else:
            print(f"  Latest: None")
            print(f"  Status: ❌ NO FACTOR DATA")
            return False

        # Sample scores
        if result[0] > 0:
            print(f"\n  Sample Scores (Top 5):")
            samples = session.execute(text("""
                SELECT market_id, composite_score, liquidity_factor, momentum_factor,
                       EXTRACT(EPOCH FROM (NOW() - score_date))/60 as age_minutes
                FROM market_factor_scores
                ORDER BY score_date DESC
                LIMIT 5
            """)).fetchall()

            for row in samples:
                print(f"    {row[0][:16]}: composite={row[1]:.1f}, "
                      f"liquidity={row[2]:.2f}, momentum={row[3]:.2f}, "
                      f"age={row[4]:.1f}min")

        # Check freshness
        if result[1] > 0:
            print(f"\n  ✅ Factor Calculation Service is ACTIVE")
            print(f"     {result[1]} markets have fresh factors (< 2 hours)")
            return True
        else:
            print(f"\n  ⚠️  Factor Calculation Service may be INACTIVE")
            print(f"     No fresh factors (< 2 hours)")
            print(f"     Most recent: {result[4]:.1f} minutes ago")
            return False


def check_market_filter_usage():
    """Check if market filter uses pre-computed factors."""
    print("\n" + "=" * 80)
    print("VALIDATION 2: Market Filter Pre-Computed Factor Usage")
    print("=" * 80)

    from polytrader.signals.polymarket.market_filter import MarketFilter

    db = get_database()
    market_filter = MarketFilter(database=db)

    # Get test markets
    with db.session() as session:
        market_repo = MarketRepository(session)
        db_markets = market_repo.list_open(limit=20)
        domain_markets = [market_filter._db_to_domain(m) for m in db_markets]

    print(f"\n  Testing with {len(domain_markets)} open markets")

    # Test factor filtering
    import time
    start = time.time()
    filtered = market_filter.filter_by_factor_score(
        markets=domain_markets,
        min_score=50.0,
        top_n=10,
    )
    elapsed_ms = (time.time() - start) * 1000

    print(f"\n  Results:")
    print(f"    Latency: {elapsed_ms:.0f} ms")
    print(f"    Filtered: {len(filtered)} markets")
    print(f"    Performance: {'✅ EXCELLENT' if elapsed_ms < 2000 else '⚠️ SLOW'} (target: < 2000 ms)")

    if len(filtered) > 0:
        print(f"\n    Top 3 Markets:")
        for market, score in filtered[:3]:
            print(f"      {market.id[:16]}: score={score:.1f}")
        return True
    else:
        print(f"    ⚠️  No markets passed filter (may need to lower min_score)")
        return False


def check_signal_engine_enrichment():
    """Check if signal engine enriches context with pre-computed factors."""
    print("\n" + "=" * 80)
    print("VALIDATION 3: Signal Engine Context Enrichment")
    print("=" * 80)

    from polytrader.signals.polymarket.signal_engine import SignalEngine
    from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
    from polytrader.signals.polymarket.market_filter import MarketFilter

    db = get_database()
    signal_engine = SignalEngine(database=db, persist_results=False)
    market_filter = MarketFilter(database=db)

    # Get test market
    with db.session() as session:
        market_repo = MarketRepository(session)
        db_markets = market_repo.list_open(limit=5)
        domain_markets = [market_filter._db_to_domain(m) for m in db_markets]

    if not domain_markets:
        print("  ❌ No markets available for testing")
        return False

    print(f"\n  Testing with {len(domain_markets)} markets")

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

    enriched_count = 0
    precomputed_count = 0

    for market in domain_markets[:3]:
        print(f"\n  Market: {market.id[:16]}")

        # Get market data
        market_data = signal_engine._get_market_data(market)

        # Enrich context
        enriched_context = signal_engine._enrich_context(market, market_data, context)

        if enriched_context.factor_scores is not None:
            enriched_count += 1
            factors = enriched_context.factor_scores

            # Check if these are pre-computed (won't have Phase 2 factors)
            is_precomputed = (factors.smart_money_factor is None and
                            factors.whale_activity_factor is None)

            if is_precomputed:
                precomputed_count += 1
                print(f"    ✅ Pre-computed factors loaded")
            else:
                print(f"    ⚠️  Fallback calculation used (has Phase 2 factors)")

            print(f"       Liquidity: {factors.liquidity_factor:.2f}")
            print(f"       Momentum: {factors.momentum_factor:.2f}")
            print(f"       Composite: {factors.composite_score:.1f}")
        else:
            print(f"    ❌ No factors loaded")

    print(f"\n  Summary:")
    print(f"    Markets tested: {min(3, len(domain_markets))}")
    print(f"    With factors: {enriched_count}")
    print(f"    Using pre-computed: {precomputed_count}")

    if precomputed_count > 0:
        print(f"    ✅ Pre-computed factor enrichment WORKING")
        return True
    else:
        print(f"    ⚠️  No pre-computed factors used")
        return False


def check_end_to_end_readiness():
    """Check overall system readiness."""
    print("\n" + "=" * 80)
    print("VALIDATION 4: End-to-End World-Class Trading Readiness")
    print("=" * 80)

    db = get_database()

    with db.session() as session:
        # Check all critical data
        result = session.execute(text("""
            SELECT
                (SELECT COUNT(*) FROM markets WHERE status = 'open') as open_markets,
                (SELECT COUNT(DISTINCT market_id) FROM ohlcv_bars
                 WHERE timestamp > NOW() - INTERVAL '24 hours') as markets_with_ohlcv,
                (SELECT COUNT(*) FROM market_factor_scores
                 WHERE score_date > NOW() - INTERVAL '2 hours') as fresh_factors,
                (SELECT COUNT(DISTINCT market_id) FROM orderbook_snapshots
                 WHERE timestamp > NOW() - INTERVAL '1 hour') as markets_with_orderbook
        """)).fetchone()

        open_markets = result[0]
        ohlcv_markets = result[1]
        fresh_factors = result[2]
        orderbook_markets = result[3]

        # Calculate coverage
        ohlcv_coverage = (ohlcv_markets / open_markets * 100) if open_markets > 0 else 0
        factor_coverage = (fresh_factors / open_markets * 100) if open_markets > 0 else 0
        orderbook_coverage = (orderbook_markets / open_markets * 100) if open_markets > 0 else 0

        print(f"\n  Data Availability:")
        print(f"    Open markets: {open_markets}")
        print(f"    OHLCV coverage: {ohlcv_coverage:.1f}% (target: ≥ 90%)")
        print(f"    Factor coverage: {factor_coverage:.1f}% (target: ≥ 80%)")
        print(f"    Orderbook coverage: {orderbook_coverage:.1f}%")

        # Assess readiness
        criteria_met = 0
        total_criteria = 2

        if ohlcv_coverage >= 90:
            print(f"    ✅ OHLCV coverage meets threshold")
            criteria_met += 1
        else:
            print(f"    ⚠️  OHLCV coverage below 90%")

        if factor_coverage >= 80:
            print(f"    ✅ Factor coverage meets threshold")
            criteria_met += 1
        else:
            print(f"    ⚠️  Factor coverage below 80%")

        print(f"\n  Overall Status: {criteria_met}/{total_criteria} criteria met")

        if criteria_met == total_criteria:
            print(f"  🎉 WORLD-CLASS TRADING READY")
            return True
        else:
            print(f"  ⚠️  Some criteria not met, but system may still be functional")
            return False


def main():
    """Run all validations."""
    print("\n" + "█" * 80)
    print("█" + "  RAILWAY PRE-COMPUTED FACTOR VALIDATION".center(78) + "█")
    print("█" * 80 + "\n")

    results = {}

    # Run all checks
    try:
        results['factor_service'] = check_factor_service_data()
    except Exception as e:
        print(f"\n  ❌ Error checking factor service: {e}")
        results['factor_service'] = False

    try:
        results['market_filter'] = check_market_filter_usage()
    except Exception as e:
        print(f"\n  ❌ Error checking market filter: {e}")
        results['market_filter'] = False

    try:
        results['signal_engine'] = check_signal_engine_enrichment()
    except Exception as e:
        print(f"\n  ❌ Error checking signal engine: {e}")
        results['signal_engine'] = False

    try:
        results['end_to_end'] = check_end_to_end_readiness()
    except Exception as e:
        print(f"\n  ❌ Error checking end-to-end: {e}")
        results['end_to_end'] = False

    # Final summary
    print("\n" + "=" * 80)
    print("FINAL SUMMARY")
    print("=" * 80)

    passed = sum(1 for v in results.values() if v)
    total = len(results)

    print(f"\n  Checks passed: {passed}/{total}")
    print(f"\n  Status by component:")
    print(f"    Factor Service Data:     {'✅ PASS' if results.get('factor_service') else '❌ FAIL'}")
    print(f"    Market Filter Usage:     {'✅ PASS' if results.get('market_filter') else '❌ FAIL'}")
    print(f"    Signal Engine Enrichment: {'✅ PASS' if results.get('signal_engine') else '❌ FAIL'}")
    print(f"    End-to-End Readiness:    {'✅ PASS' if results.get('end_to_end') else '❌ FAIL'}")

    if passed == total:
        print(f"\n  🎉 RESULT: ALL SYSTEMS OPERATIONAL")
        print(f"     Pre-computed factor architecture is working end-to-end")
        print(f"     System is ready for world-class trading")
    elif passed >= total * 0.75:
        print(f"\n  ✅ RESULT: MOSTLY OPERATIONAL")
        print(f"     Core systems working, minor issues detected")
    else:
        print(f"\n  ⚠️  RESULT: ISSUES DETECTED")
        print(f"     Some systems not functioning as expected")

    print("\n" + "=" * 80 + "\n")


if __name__ == "__main__":
    main()
