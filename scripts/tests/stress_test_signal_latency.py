#!/usr/bin/env python3
"""
Stress test for signal collector latency optimization.

Tests the hybrid approach:
1. Fast path: Pre-computed factors (target: <100ms)
2. Slow path: On-demand calculation (fallback: ~1500ms)

Target: <500ms average per market
"""

import asyncio
import statistics
import time
from datetime import datetime, timezone
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.signals.polymarket.signal_collector import (
    SignalCollector,
    MAX_FACTOR_AGE_SECONDS,
    PRECOMPUTED_FACTOR_MAX_AGE_HOURS,
)

logger = get_logger(__name__)


async def get_test_markets(database: Database, limit: int = 50) -> list[tuple[str, str]]:
    """Get active markets with outcomes for testing.

    Returns:
        List of (market_id, outcome_id) tuples
    """
    from sqlalchemy import text

    async with database.async_session() as session:
        result = await session.execute(text("""
            SELECT m.id as market_id, o.id as outcome_id
            FROM markets m
            JOIN outcomes o ON o.market_id = m.id
            WHERE m.status = 'open'
              AND m.liquidity >= 100
            ORDER BY m.volume_24h DESC NULLS LAST
            LIMIT :limit
        """), {"limit": limit})

        rows = result.fetchall()
        return [(row.market_id, row.outcome_id) for row in rows]


async def check_precomputed_factor_coverage(database: Database) -> dict:
    """Check what percentage of markets have fresh pre-computed factors."""
    from sqlalchemy import text

    async with database.async_session() as session:
        result = await session.execute(text("""
            SELECT
                COUNT(*) as total,
                COUNT(*) FILTER (WHERE score_date > NOW() - INTERVAL '2 hours') as fresh,
                MIN(score_date) as oldest,
                MAX(score_date) as newest
            FROM market_factor_scores
        """))
        row = result.fetchone()

        if not row or not row.total:
            return {"total": 0, "fresh": 0, "coverage_pct": 0.0}

        return {
            "total": row.total,
            "fresh": row.fresh,
            "coverage_pct": row.fresh / row.total if row.total > 0 else 0.0,
            "oldest_age_hours": (datetime.now(timezone.utc) - row.oldest).total_seconds() / 3600 if row.oldest else None,
            "newest_age_hours": (datetime.now(timezone.utc) - row.newest).total_seconds() / 3600 if row.newest else None,
        }


async def run_latency_test(
    database: Database,
    markets: list[tuple[str, str]],
    collector: SignalCollector,
) -> dict:
    """Run latency test on markets and collect metrics.

    Returns:
        Dictionary with latency statistics
    """
    latencies = []
    fast_path_count = 0
    slow_path_count = 0
    failed_count = 0

    print(f"\n{'='*60}")
    print(f"Testing {len(markets)} markets...")
    print(f"{'='*60}\n")

    for i, (market_id, outcome_id) in enumerate(markets):
        start = time.perf_counter()

        try:
            # Collect whale signals (this is what we optimized)
            result = await collector._collect_whale_signals(market_id, outcome_id)

            elapsed_ms = (time.perf_counter() - start) * 1000
            latencies.append(elapsed_ms)

            if result:
                source = result.get("source", "unknown")
                if source == "precomputed":
                    fast_path_count += 1
                    path_indicator = "⚡"
                else:
                    slow_path_count += 1
                    path_indicator = "🐢"
            else:
                failed_count += 1
                path_indicator = "❌"

            # Progress indicator every 10 markets
            if (i + 1) % 10 == 0 or i == len(markets) - 1:
                avg_so_far = statistics.mean(latencies)
                print(f"  [{i+1}/{len(markets)}] avg={avg_so_far:.0f}ms, "
                      f"fast={fast_path_count}, slow={slow_path_count}, failed={failed_count}")

        except Exception as e:
            elapsed_ms = (time.perf_counter() - start) * 1000
            latencies.append(elapsed_ms)
            failed_count += 1
            logger.error("test_error", market_id=market_id, error=str(e))

    # Calculate statistics
    if not latencies:
        return {"error": "No latency data collected"}

    return {
        "count": len(latencies),
        "mean_ms": statistics.mean(latencies),
        "median_ms": statistics.median(latencies),
        "p50_ms": statistics.median(latencies),
        "p90_ms": sorted(latencies)[int(len(latencies) * 0.9)] if len(latencies) >= 10 else max(latencies),
        "p99_ms": sorted(latencies)[int(len(latencies) * 0.99)] if len(latencies) >= 100 else max(latencies),
        "min_ms": min(latencies),
        "max_ms": max(latencies),
        "stdev_ms": statistics.stdev(latencies) if len(latencies) > 1 else 0,
        "fast_path_count": fast_path_count,
        "slow_path_count": slow_path_count,
        "failed_count": failed_count,
        "fast_path_pct": fast_path_count / len(latencies) * 100 if latencies else 0,
    }


async def main():
    """Run the stress test."""
    print("\n" + "="*60)
    print("SIGNAL COLLECTOR LATENCY STRESS TEST")
    print("="*60)
    print(f"Started: {datetime.now(timezone.utc).isoformat()}")
    print(f"Target latency: <500ms per market")
    print(f"Max factor age: {MAX_FACTOR_AGE_SECONDS}s ({PRECOMPUTED_FACTOR_MAX_AGE_HOURS}h)")

    # Initialize
    database = get_database()
    collector = SignalCollector(database=database)

    # Check pre-computed factor coverage first
    print("\n" + "-"*60)
    print("CHECKING PRE-COMPUTED FACTOR COVERAGE")
    print("-"*60)

    coverage = await check_precomputed_factor_coverage(database)
    print(f"  Total factors in DB: {coverage['total']}")
    print(f"  Fresh (<2h old): {coverage['fresh']}")
    print(f"  Coverage: {coverage['coverage_pct']*100:.1f}%")
    if coverage.get('newest_age_hours'):
        print(f"  Newest factor age: {coverage['newest_age_hours']:.2f}h")
    if coverage.get('oldest_age_hours'):
        print(f"  Oldest factor age: {coverage['oldest_age_hours']:.1f}h")

    if coverage['coverage_pct'] < 0.5:
        print("\n⚠️  WARNING: Low pre-computed factor coverage!")
        print("   Most markets will use slow path (on-demand calculation)")
        print("   Run FactorCalculationService to populate factors first.")

    # Get test markets
    print("\n" + "-"*60)
    print("LOADING TEST MARKETS")
    print("-"*60)

    markets = await get_test_markets(database, limit=50)
    print(f"  Found {len(markets)} active markets with outcomes")

    if not markets:
        print("❌ No markets found for testing!")
        return

    # Run latency test
    print("\n" + "-"*60)
    print("RUNNING LATENCY TEST")
    print("-"*60)

    results = await run_latency_test(database, markets, collector)

    # Print results
    print("\n" + "="*60)
    print("RESULTS")
    print("="*60)

    print(f"\n📊 LATENCY STATISTICS:")
    print(f"   Mean:   {results['mean_ms']:.1f}ms")
    print(f"   Median: {results['median_ms']:.1f}ms")
    print(f"   P90:    {results['p90_ms']:.1f}ms")
    print(f"   P99:    {results['p99_ms']:.1f}ms")
    print(f"   Min:    {results['min_ms']:.1f}ms")
    print(f"   Max:    {results['max_ms']:.1f}ms")
    print(f"   StdDev: {results['stdev_ms']:.1f}ms")

    print(f"\n📈 PATH DISTRIBUTION:")
    print(f"   Fast path (precomputed): {results['fast_path_count']} ({results['fast_path_pct']:.1f}%)")
    print(f"   Slow path (on-demand):   {results['slow_path_count']}")
    print(f"   Failed:                  {results['failed_count']}")

    # Verdict
    print("\n" + "-"*60)
    target_ms = 500
    if results['mean_ms'] < target_ms:
        print(f"✅ PASS: Mean latency {results['mean_ms']:.1f}ms < {target_ms}ms target")
    else:
        print(f"❌ FAIL: Mean latency {results['mean_ms']:.1f}ms > {target_ms}ms target")

    if results['p90_ms'] < target_ms:
        print(f"✅ PASS: P90 latency {results['p90_ms']:.1f}ms < {target_ms}ms target")
    else:
        print(f"⚠️  WARN: P90 latency {results['p90_ms']:.1f}ms > {target_ms}ms target")

    if results['fast_path_pct'] > 70:
        print(f"✅ PASS: Fast path usage {results['fast_path_pct']:.1f}% > 70% target")
    else:
        print(f"⚠️  WARN: Fast path usage {results['fast_path_pct']:.1f}% < 70% target")
        print(f"   (Run FactorCalculationService to improve coverage)")

    print("\n" + "="*60)
    print(f"Completed: {datetime.now(timezone.utc).isoformat()}")
    print("="*60 + "\n")

    return results


if __name__ == "__main__":
    asyncio.run(main())
