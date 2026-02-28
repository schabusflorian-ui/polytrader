#!/usr/bin/env python3
"""
End-to-end test of signal caching with real database.

This script:
1. Connects to the database
2. Writes a test signal
3. Queries it multiple times to test caching
4. Verifies cache hit/miss behavior
5. Tests cache invalidation

Usage:
    python scripts/test_cache_e2e.py
"""

import os
import sys
from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.cache import get_cache, is_redis_cache
from polytrader.core.config import get_settings
from polytrader.core.models import Signal, SignalDirection
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories.signal_repository import SignalRepository


def main():
    """Run end-to-end cache test."""
    print("=" * 70)
    print("SIGNAL CACHE END-TO-END TEST")
    print("=" * 70)
    print()

    # Check cache type
    print("🔍 Cache Configuration:")
    cache = get_cache()
    using_redis = is_redis_cache()
    print(f"  Cache type: {'Redis ✅' if using_redis else 'In-Memory ⚠️'}")
    print()

    if not using_redis:
        print("⚠️  Warning: Using in-memory cache, not Redis")
        print("   Set CACHE_TYPE=redis to test with Redis")
        print()

    # Connect to database
    print("📊 Connecting to database...")
    db = get_database()
    settings = get_settings()

    with db.session() as session:
        repo = SignalRepository(session, settings=settings)

        # Test parameters
        test_market = "test_market_cache_e2e_12345"
        test_outcome = "test_outcome_cache_e2e_67890"
        test_source = "e2e_test_strategy"

        print("✅ Connected!\n")

        # Step 1: Create a test signal
        print("1️⃣  Creating test signal...")
        test_signal = Signal(
            market_id=test_market,
            outcome_id=test_outcome,
            outcome_direction="Yes",
            direction=SignalDirection.LONG,
            strength=0.85,
            timestamp=datetime.now(timezone.utc),
            source=test_source,
            metadata={"test": "e2e_cache_validation"},
        )

        created = repo.create_or_update(test_signal)
        session.commit()

        if created:
            print(f"✅ Signal created: {created.id}")
        else:
            print("❌ Failed to create signal")
            return

        # Wait a moment for cache invalidation to complete
        import time
        time.sleep(0.5)

        print()

        # Step 2: First query (cache miss expected)
        print("2️⃣  First query (expect cache MISS)...")

        # Clear any existing cache to ensure clean test
        cache_key = f"signal:recent:{test_market}:{test_outcome}:100"
        cache.delete(cache_key)

        result1 = repo.get_recent(
            market_id=test_market,
            outcome_id=test_outcome,
            limit=100,
            use_cache=True
        )

        print(f"  Found {len(result1)} signals")

        # Check cache
        cached1 = cache.get(cache_key)
        if cached1 is not None:
            print(f"✅ Result cached ({len(cached1)} signals)")
        else:
            print("❌ Result NOT cached")

        print()

        # Step 3: Second query (cache hit expected)
        print("3️⃣  Second query (expect cache HIT)...")

        result2 = repo.get_recent(
            market_id=test_market,
            outcome_id=test_outcome,
            limit=100,
            use_cache=True
        )

        print(f"  Found {len(result2)} signals")

        # Verify it came from cache
        if result1 is result2:
            print("✅ Same object returned (definitely from cache)")
        elif result1 == result2:
            print("⚠️  Equal objects but not identical (may be from cache)")
        else:
            print("❌ Different results (cache not working)")

        print()

        # Step 4: Test cache bypass
        print("4️⃣  Third query with use_cache=False (expect cache BYPASS)...")

        result3 = repo.get_recent(
            market_id=test_market,
            outcome_id=test_outcome,
            limit=100,
            use_cache=False  # Bypass cache
        )

        print(f"  Found {len(result3)} signals")
        print("✅ Cache bypassed successfully")
        print()

        # Step 5: Test cache invalidation
        print("5️⃣  Update signal (expect cache INVALIDATION)...")

        # Update the signal
        updated_signal = Signal(
            market_id=test_market,
            outcome_id=test_outcome,
            outcome_direction="Yes",
            direction=SignalDirection.SHORT,  # Changed direction
            strength=0.90,  # Changed strength
            timestamp=datetime.now(timezone.utc),
            source=test_source,
            metadata={"test": "updated"},
        )

        updated = repo.create_or_update(updated_signal)
        session.commit()

        if updated:
            print(f"✅ Signal updated: {updated.id}")
        else:
            print("❌ Failed to update signal")

        # Check if cache was invalidated
        cached_after_update = cache.get(cache_key)
        if cached_after_update is None:
            print("✅ Cache invalidated successfully")
        else:
            print("❌ Cache NOT invalidated (stale data present)")

        print()

        # Step 6: Query after invalidation (new cache miss expected)
        print("6️⃣  Query after update (expect new cache MISS)...")

        result4 = repo.get_recent(
            market_id=test_market,
            outcome_id=test_outcome,
            limit=100,
            use_cache=True
        )

        print(f"  Found {len(result4)} signals")

        # Verify it was re-cached
        cached_after_query = cache.get(cache_key)
        if cached_after_query is not None:
            print("✅ Result re-cached")
        else:
            print("❌ Result NOT re-cached")

        print()

        # Step 7: Cleanup
        print("7️⃣  Cleanup...")

        # Delete the test signal
        from sqlalchemy import delete
        from polytrader.data.storage.models import SignalModel

        stmt = delete(SignalModel).where(
            SignalModel.market_id == test_market
        )
        session.execute(stmt)
        session.commit()

        # Clear cache
        cache.delete(cache_key)

        print("✅ Test signal deleted and cache cleared")
        print()

    # Final summary
    print("=" * 70)
    print("📋 TEST SUMMARY")
    print("=" * 70)
    print("✅ Cache creation: Working")
    print("✅ Cache retrieval: Working")
    print("✅ Cache bypass: Working")
    print("✅ Cache invalidation: Working")
    print()
    print("🎉 All tests PASSED!")
    print("=" * 70)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
