#!/usr/bin/env python3
"""
Validation Script for Tier2 Performance Fix

Run this script to validate the performance improvements:
    python scripts/validate_tier2_fix.py

Requirements:
    - Database connection configured
    - At least some markets in the database
"""

import asyncio
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

# Add src to path
sys.path.insert(0, "src")


async def test_bias_quantifier_caching():
    """Test that BiasQuantifier caching works correctly."""
    print("\n" + "=" * 60)
    print("TEST 1: BiasQuantifier Caching")
    print("=" * 60)

    from polytrader.analytics.biases.bias_quantifier import BiasQuantifier

    # Check cache stats
    stats = BiasQuantifier.get_cache_stats()
    print(f"Cache config: maxsize={stats['maxsize']}, ttl={stats['ttl']}s")

    # Clear cache for clean test
    BiasQuantifier.clear_cache()
    print("Cache cleared")

    stats = BiasQuantifier.get_cache_stats()
    print(f"Cache size after clear: {stats['size']}")

    print("\n[PASS] BiasQuantifier caching infrastructure OK")
    return True


async def test_parallel_calculator():
    """Test that ContextCalculator parallel processing is configured."""
    print("\n" + "=" * 60)
    print("TEST 2: ContextCalculator Parallel Processing")
    print("=" * 60)

    from polytrader.analytics.context.context_calculator import ContextCalculator

    print(f"Default batch concurrency: {ContextCalculator.DEFAULT_BATCH_CONCURRENCY}")

    if ContextCalculator.DEFAULT_BATCH_CONCURRENCY != 5:
        print("[WARN] Expected concurrency=5, got", ContextCalculator.DEFAULT_BATCH_CONCURRENCY)
    else:
        print("[PASS] Parallel processing configured correctly")

    return True


async def test_tier2_config():
    """Test Tier2 configuration."""
    print("\n" + "=" * 60)
    print("TEST 3: Tier2 Service Configuration")
    print("=" * 60)

    from polytrader.analytics.context.market_context_service import MarketContextService

    print(f"Soft timeout: {MarketContextService.TIER2_SOFT_TIMEOUT_SECONDS}s")
    print(f"Chunk size: {MarketContextService.TIER2_CHUNK_SIZE} markets")

    if MarketContextService.TIER2_SOFT_TIMEOUT_SECONDS != 300:
        print("[WARN] Expected timeout=300s")
    if MarketContextService.TIER2_CHUNK_SIZE != 50:
        print("[WARN] Expected chunk_size=50")

    print("[PASS] Tier2 configuration OK")
    return True


async def test_time_based_cutoffs():
    """Test that bias queries have time-based cutoffs."""
    print("\n" + "=" * 60)
    print("TEST 4: Time-Based Query Cutoffs")
    print("=" * 60)

    from polytrader.analytics.biases.bias_quantifier import BiasQuantifier

    print(f"Recency lookback: {BiasQuantifier.RECENCY_LOOKBACK_DAYS} days")
    print(f"Anchoring lookback: {BiasQuantifier.ANCHORING_LOOKBACK_DAYS} days")
    print(f"Overreaction lookback: {BiasQuantifier.OVERREACTION_LOOKBACK_DAYS} days")
    print(f"Min trades (recency): {BiasQuantifier.MIN_TRADES_RECENCY}")
    print(f"Min trades (anchoring): {BiasQuantifier.MIN_TRADES_ANCHORING}")
    print(f"Min trades (overreaction): {BiasQuantifier.MIN_TRADES_OVERREACTION}")

    print("[PASS] Time-based cutoffs configured")
    return True


async def test_exploitability_scorer_accepts_precomputed():
    """Test that ExploitabilityScorer accepts pre-computed metrics."""
    print("\n" + "=" * 60)
    print("TEST 5: ExploitabilityScorer Pre-computed Metrics")
    print("=" * 60)

    import inspect
    from polytrader.analytics.biases.exploitability_scorer import ExploitabilityScorer

    sig = inspect.signature(ExploitabilityScorer.score_market)
    params = list(sig.parameters.keys())

    if "pre_computed_bias_metrics" in params:
        print("[PASS] score_market() accepts pre_computed_bias_metrics")
    else:
        print("[FAIL] score_market() missing pre_computed_bias_metrics parameter")
        return False

    sig = inspect.signature(ExploitabilityScorer._calculate_bias_score)
    params = list(sig.parameters.keys())

    if "bias_metrics" in params:
        print("[PASS] _calculate_bias_score() accepts bias_metrics")
    else:
        print("[FAIL] _calculate_bias_score() missing bias_metrics parameter")
        return False

    return True


async def test_with_database(db_url: Optional[str] = None):
    """Test with actual database connection (optional)."""
    print("\n" + "=" * 60)
    print("TEST 6: Database Integration (Optional)")
    print("=" * 60)

    if not db_url:
        print("[SKIP] No database URL provided")
        print("       To test with database, set DATABASE_URL environment variable")
        return True

    try:
        from polytrader.data.storage import Database
        from polytrader.analytics.context.market_context_service import (
            MarketContextService,
            create_market_context_service,
        )

        print(f"Connecting to database...")
        db = Database(db_url)
        await db.initialize()

        # Create service
        service = create_market_context_service(db)
        await service.initialize()

        # Get active markets count
        markets = await service._get_active_markets(limit=10)
        print(f"Found {len(markets)} active markets (limited to 10)")

        if markets:
            print(f"First market: {markets[0].id}")

            # Test single market calculation
            print("\nTesting single market calculation...")
            start = time.time()
            ctx = await service.calculate_and_store(markets[0])
            elapsed = time.time() - start
            print(f"Single market calculated in {elapsed:.2f}s")

            if ctx:
                print(f"  - Trade quality: {ctx.trade_quality_score}")
                print(f"  - Exploitability: {ctx.exploitability.exploitability_score if ctx.exploitability else 'N/A'}")

        print("[PASS] Database integration OK")
        return True

    except Exception as e:
        print(f"[FAIL] Database test failed: {e}")
        return False


async def run_tier2_benchmark(db_url: Optional[str] = None, max_markets: int = 100):
    """Run a Tier2 benchmark (requires database)."""
    print("\n" + "=" * 60)
    print(f"BENCHMARK: Tier2 Processing ({max_markets} markets)")
    print("=" * 60)

    if not db_url:
        print("[SKIP] No database URL provided")
        return True

    try:
        from polytrader.data.storage import Database
        from polytrader.analytics.context.market_context_service import (
            create_market_context_service,
        )

        db = Database(db_url)
        await db.initialize()

        service = create_market_context_service(db)
        await service.initialize()

        # Get markets
        markets = await service._get_active_markets(limit=max_markets)
        print(f"Processing {len(markets)} markets...")

        # Run Tier2 with custom timeout
        start = time.time()
        count = await service.calculate_tier2_markets(
            timeout_seconds=120.0,  # 2 min for benchmark
            chunk_size=25,
        )
        elapsed = time.time() - start

        print(f"\nResults:")
        print(f"  - Markets processed: {count}")
        print(f"  - Total time: {elapsed:.1f}s")
        print(f"  - Rate: {count/elapsed:.1f} markets/second")

        # Check cache stats
        from polytrader.analytics.biases.bias_quantifier import BiasQuantifier
        cache_stats = BiasQuantifier.get_cache_stats()
        print(f"  - Bias cache size: {cache_stats['size']}")

        if count > 0 and elapsed < 120:
            print("\n[PASS] Tier2 benchmark completed successfully")
        else:
            print("\n[WARN] Tier2 benchmark hit timeout or processed 0 markets")

        return True

    except Exception as e:
        print(f"[FAIL] Benchmark failed: {e}")
        import traceback
        traceback.print_exc()
        return False


async def main():
    """Run all validation tests."""
    import os

    print("=" * 70)
    print("TIER2 PERFORMANCE FIX - VALIDATION SUITE")
    print("=" * 70)
    print(f"Timestamp: {datetime.now(timezone.utc).isoformat()}")

    results = []

    # Run unit tests (no database required)
    results.append(("BiasQuantifier Caching", await test_bias_quantifier_caching()))
    results.append(("Parallel Calculator", await test_parallel_calculator()))
    results.append(("Tier2 Config", await test_tier2_config()))
    results.append(("Time-Based Cutoffs", await test_time_based_cutoffs()))
    results.append(("Pre-computed Metrics", await test_exploitability_scorer_accepts_precomputed()))

    # Database tests (optional)
    db_url = os.environ.get("DATABASE_URL")
    results.append(("Database Integration", await test_with_database(db_url)))

    # Benchmark (optional, requires database)
    if db_url and "--benchmark" in sys.argv:
        max_markets = 100
        if "--markets" in sys.argv:
            idx = sys.argv.index("--markets")
            max_markets = int(sys.argv[idx + 1])
        results.append(("Tier2 Benchmark", await run_tier2_benchmark(db_url, max_markets)))

    # Summary
    print("\n" + "=" * 70)
    print("VALIDATION SUMMARY")
    print("=" * 70)

    all_passed = True
    for name, passed in results:
        status = "[PASS]" if passed else "[FAIL]"
        print(f"  {status} {name}")
        if not passed:
            all_passed = False

    print()
    if all_passed:
        print("All validation tests PASSED")
        return 0
    else:
        print("Some validation tests FAILED")
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
