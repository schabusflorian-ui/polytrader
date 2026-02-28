#!/usr/bin/env python3
"""
Test script to verify hybrid factor calculation works correctly.

Tests both paths:
1. Fast path: Pre-computed factors from database
2. Slow path: On-demand calculation when pre-computed unavailable

Usage:
    python scripts/test_hybrid_factors.py
"""

import asyncio
import sys
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, str(__file__).rsplit("/scripts/", 1)[0] + "/src")

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database

setup_logging()
logger = get_logger(__name__)


async def test_precomputed_factors():
    """Test querying pre-computed factors from database."""
    print("\n" + "=" * 60)
    print("TEST 1: Pre-computed factor retrieval")
    print("=" * 60)

    db = get_database()

    from polytrader.data.storage.repositories.factor_repository import FactorRepository

    with db.session() as session:
        repo = FactorRepository(session)

        # Get a sample of recent factors
        from sqlalchemy import text
        result = session.execute(text("""
            SELECT DISTINCT market_id, score_date
            FROM market_factor_scores
            WHERE score_date > NOW() - INTERVAL '2 hours'
            ORDER BY score_date DESC
            LIMIT 5
        """))
        recent_markets = result.fetchall()

        if not recent_markets:
            print("  [WARN] No fresh factors found in database (< 2 hours old)")
            print("  This could mean:")
            print("    - Factor calculation service hasn't run recently")
            print("    - Market ID migration is still in progress")
            return None

        print(f"  Found {len(recent_markets)} markets with fresh factors")

        # Test retrieval for first market
        test_market_id = recent_markets[0][0]
        score_date = recent_markets[0][1]

        start = time.time()
        factors = repo.get_latest_market_factors(test_market_id, max_age_hours=2.0)
        elapsed = (time.time() - start) * 1000

        if factors:
            print(f"\n  Market: {test_market_id}")
            print(f"  Score date: {score_date}")
            print(f"  Query time: {elapsed:.1f}ms")
            print(f"  Whale activity: {factors.whale_activity_factor}")
            print(f"  Smart money: {factors.smart_money_factor}")
            print(f"  Sentiment divergence: {factors.sentiment_divergence_factor}")
            return test_market_id
        else:
            print(f"  [FAIL] Could not retrieve factors for {test_market_id}")
            return None


async def test_signal_collector_fast_path(market_id: str):
    """Test signal collector using pre-computed factors (fast path)."""
    print("\n" + "=" * 60)
    print("TEST 2: Signal collector fast path (pre-computed factors)")
    print("=" * 60)

    db = get_database()

    from polytrader.signals.polymarket.signal_collector import SignalCollector

    collector = SignalCollector(database=db)

    # Time the whale signal collection specifically
    start = time.time()
    whale_signal = await collector._collect_whale_signals(market_id, f"{market_id}-yes")
    elapsed = (time.time() - start) * 1000

    if whale_signal:
        print(f"  Market: {market_id}")
        print(f"  Source: {whale_signal.get('source', 'unknown')}")
        print(f"  Collection time: {elapsed:.1f}ms")
        print(f"  Score: {whale_signal.get('score', 0):.4f}")
        print(f"  Age (seconds): {whale_signal.get('age_seconds', 0):.1f}")

        if whale_signal.get('source') == 'precomputed':
            print("  [PASS] Using pre-computed factors (fast path)")
        else:
            print("  [INFO] Used on-demand calculation (slow path)")
    else:
        print(f"  [FAIL] No whale signal returned for {market_id}")

    return elapsed


async def test_signal_collector_slow_path():
    """Test signal collector using on-demand calculation (slow path)."""
    print("\n" + "=" * 60)
    print("TEST 3: Signal collector slow path (on-demand calculation)")
    print("=" * 60)

    db = get_database()

    # Find a market without pre-computed factors
    from sqlalchemy import text

    with db.session() as session:
        # Find an active market without recent factors
        result = session.execute(text("""
            SELECT m.id, m.slug
            FROM markets m
            LEFT JOIN market_factor_scores mfs ON m.id = mfs.market_id
                AND mfs.score_date > NOW() - INTERVAL '2 hours'
            WHERE m.status = 'open'
            AND mfs.market_id IS NULL
            LIMIT 1
        """))
        row = result.fetchone()

        if not row:
            print("  [SKIP] All active markets have fresh factors")
            print("  This is good - factor service is working well!")
            return None

        market_id = row[0]
        slug = row[1]

    from polytrader.signals.polymarket.signal_collector import SignalCollector

    collector = SignalCollector(database=db)

    # Time the whale signal collection
    start = time.time()
    whale_signal = await collector._collect_whale_signals(market_id, f"{market_id}-yes")
    elapsed = (time.time() - start) * 1000

    print(f"  Market: {market_id}")
    print(f"  Slug: {slug}")
    print(f"  Collection time: {elapsed:.1f}ms")

    if whale_signal:
        print(f"  Source: {whale_signal.get('source', 'unknown')}")
        print(f"  Score: {whale_signal.get('score', 0):.4f}")

        if whale_signal.get('source') == 'on_demand':
            print("  [PASS] Used on-demand calculation (slow path)")
        else:
            print("  [INFO] Used pre-computed factors")
    else:
        print("  [INFO] No whale signal (market may lack required data)")

    return elapsed


async def test_full_signal_collection(market_id: str):
    """Test full signal collection for a market."""
    print("\n" + "=" * 60)
    print("TEST 4: Full signal collection")
    print("=" * 60)

    db = get_database()

    from polytrader.signals.polymarket.signal_collector import SignalCollector

    collector = SignalCollector(database=db)

    start = time.time()
    signals = await collector.collect_signals(market_id, f"{market_id}-yes")
    elapsed = (time.time() - start) * 1000

    print(f"  Market: {market_id}")
    print(f"  Total collection time: {elapsed:.1f}ms")
    print(f"  Signals collected: {len(signals)}")

    for source_id, signal in signals.items():
        score = signal.get('score', 0)
        age = signal.get('age_seconds', 0)
        source = signal.get('source', 'n/a')
        print(f"    - {source_id}: score={score:.4f}, age={age:.1f}s, source={source}")

    if elapsed < 500:
        print(f"  [PASS] Collection completed in <500ms")
    elif elapsed < 1000:
        print(f"  [WARN] Collection took {elapsed:.0f}ms (target: <500ms)")
    else:
        print(f"  [FAIL] Collection too slow: {elapsed:.0f}ms (target: <500ms)")

    return elapsed


async def check_factor_coverage():
    """Check factor coverage statistics."""
    print("\n" + "=" * 60)
    print("STATS: Factor coverage")
    print("=" * 60)

    db = get_database()

    from sqlalchemy import text

    with db.session() as session:
        result = session.execute(text("""
            SELECT
                COUNT(*) as total,
                COUNT(*) FILTER (WHERE score_date > NOW() - INTERVAL '2 hours') as fresh_2h,
                COUNT(*) FILTER (WHERE score_date > NOW() - INTERVAL '1 hour') as fresh_1h,
                COUNT(*) FILTER (WHERE score_date > NOW() - INTERVAL '15 minutes') as fresh_15m
            FROM market_factor_scores
        """))
        row = result.fetchone()

        total = row[0] or 0
        fresh_2h = row[1] or 0
        fresh_1h = row[2] or 0
        fresh_15m = row[3] or 0

        print(f"  Total factor records: {total:,}")
        print(f"  Fresh (<2 hours): {fresh_2h:,} ({100*fresh_2h/total if total else 0:.1f}%)")
        print(f"  Fresh (<1 hour): {fresh_1h:,} ({100*fresh_1h/total if total else 0:.1f}%)")
        print(f"  Fresh (<15 min): {fresh_15m:,} ({100*fresh_15m/total if total else 0:.1f}%)")

        # Check active markets coverage
        result = session.execute(text("""
            SELECT
                COUNT(DISTINCT m.id) as active_markets,
                COUNT(DISTINCT mfs.market_id) as with_fresh_factors
            FROM markets m
            LEFT JOIN market_factor_scores mfs ON m.id = mfs.market_id
                AND mfs.score_date > NOW() - INTERVAL '2 hours'
            WHERE m.status = 'open'
        """))
        row = result.fetchone()

        active = row[0] or 0
        covered = row[1] or 0

        print(f"\n  Active markets: {active:,}")
        print(f"  With fresh factors: {covered:,} ({100*covered/active if active else 0:.1f}%)")

        if covered / active < 0.8 if active > 0 else True:
            print("  [WARN] Less than 80% coverage - migration may still be in progress")


async def main():
    print("\n" + "=" * 60)
    print("HYBRID FACTOR CALCULATION TEST")
    print("=" * 60)
    print(f"Timestamp: {datetime.now(timezone.utc).isoformat()}")

    # Check factor coverage first
    await check_factor_coverage()

    # Test 1: Pre-computed factor retrieval
    test_market_id = await test_precomputed_factors()

    if test_market_id:
        # Test 2: Signal collector fast path
        fast_time = await test_signal_collector_fast_path(test_market_id)

        # Test 4: Full signal collection
        total_time = await test_full_signal_collection(test_market_id)

    # Test 3: Signal collector slow path
    slow_time = await test_signal_collector_slow_path()

    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)

    if test_market_id:
        print(f"  Fast path latency: {fast_time:.1f}ms")
    if slow_time:
        print(f"  Slow path latency: {slow_time:.1f}ms")
        if test_market_id and slow_time > fast_time:
            speedup = slow_time / fast_time if fast_time > 0 else 0
            print(f"  Speedup: {speedup:.1f}x")

    print("\nDone.")


if __name__ == "__main__":
    asyncio.run(main())
