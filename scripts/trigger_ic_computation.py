#!/usr/bin/env python3
"""
Manually trigger IC computation to validate signal cache.

This script triggers Agent 12's IC computation to test signal caching.
Expected behavior:
- First query per outcome: signal_cache_miss
- Subsequent queries: signal_cache_hit
- Cache keys created in Redis with 20s TTL
"""

import asyncio
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.analytics.ic_calculator import ICCalculator
from polytrader.core.cache import get_cache, is_redis_cache
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.outcome_store import OutcomeStore
from polytrader.orchestration.ic_computation_service import (
    ICComputationService,
    initialize_ic_service,
    get_ic_service,
)

logger = get_logger(__name__)


async def main():
    """Trigger IC computation and validate caching."""
    print("=" * 70)
    print("MANUAL IC COMPUTATION TRIGGER")
    print("=" * 70)
    print()

    # Check cache type
    print("🔍 Cache Configuration:")
    cache = get_cache()
    using_redis = is_redis_cache()
    print(f"  Type: {'Redis ✅' if using_redis else 'In-Memory ⚠️'}")

    if using_redis:
        try:
            cache.client.ping()
            print(f"  Status: Connected ✅")
            info = cache.client.info()
            print(f"  Memory: {info.get('used_memory_human')}")
            existing_keys = cache.client.keys("*signal:recent:*")
            print(f"  Existing signal cache keys: {len(existing_keys)}")
        except Exception as e:
            print(f"  Status: Error - {e}")
            return
    print()

    # Initialize database and IC service
    print("📊 Initializing IC service...")
    db = get_database()

    # Check if already initialized
    ic_service = get_ic_service()

    if not ic_service:
        # Initialize fresh
        ic_calculator = ICCalculator(
            min_samples=80,
            strong_ic_threshold=0.08,
            weak_ic_threshold=0.03,
        )
        outcome_store = OutcomeStore(db)
        ic_service = initialize_ic_service(
            database=db,
            ic_calculator=ic_calculator,
            outcome_store=outcome_store,
        )
        print("✅ IC service initialized")
    else:
        print("✅ Using existing IC service")
    print()

    # Run IC computation
    print("=" * 70)
    print("RUNNING IC COMPUTATION")
    print("=" * 70)
    print()
    print("This will query signals for each outcome...")
    print("Watch for 'signal_cache_hit' and 'signal_cache_miss' logs")
    print()

    result = await ic_service.compute_all_strategy_ic(
        lookback_days=90,
        min_samples=80,
    )

    print()
    print("=" * 70)
    print("IC COMPUTATION RESULTS")
    print("=" * 70)
    print(f"  Status: {result.get('status')}")
    print(f"  Strategies computed: {result.get('strategies_computed', 0)}")
    print(f"  Strategies skipped: {result.get('strategies_skipped', 0)}")
    print(f"  Errors: {result.get('errors', 0)}")

    if 'duration_seconds' in result:
        print(f"  Duration: {result['duration_seconds']:.2f}s")

    print()

    # Check Redis cache after computation
    if using_redis:
        print("=" * 70)
        print("CACHE VALIDATION")
        print("=" * 70)

        # Get signal cache keys
        signal_keys = cache.client.keys("*signal:recent:*")
        print(f"  Signal cache keys created: {len(signal_keys)}")

        if len(signal_keys) > 0:
            print(f"\n  Sample cache keys:")
            for i, key in enumerate(signal_keys[:5], 1):
                ttl = cache.client.ttl(key)
                print(f"    {i}. {key.decode() if isinstance(key, bytes) else key}")
                print(f"       TTL: {ttl}s")

            print(f"\n✅ SIGNAL CACHING IS WORKING!")
            print(f"   - {len(signal_keys)} cache entries created")
            print(f"   - Check logs above for 'signal_cache_hit/miss' messages")
        else:
            print("\n⚠️  No signal cache keys found")
            print("   Possible reasons:")
            print("   - No outcomes with signal_timestamp in last 90 days")
            print("   - IC computation skipped (insufficient data)")
            print("   - Cache keys already expired (20s TTL)")

        # Get overall cache stats
        info = cache.client.info()
        hits = info.get('keyspace_hits', 0)
        misses = info.get('keyspace_misses', 0)
        total = hits + misses
        hit_rate = (hits / total * 100) if total > 0 else 0

        print(f"\n  Redis Stats:")
        print(f"    Total lookups: {total:,}")
        print(f"    Hits: {hits:,}")
        print(f"    Misses: {misses:,}")
        print(f"    Hit rate: {hit_rate:.1f}%")

        print()
        print("=" * 70)
    else:
        print("\n⚠️  Not using Redis - cannot validate cache persistence")

    print()
    print("✅ Manual IC computation complete!")
    print()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
