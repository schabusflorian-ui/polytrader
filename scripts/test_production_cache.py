#!/usr/bin/env python3
"""
Test signal caching in production with real trading loop data.

This script should be run ON Railway (has access to internal Redis).

It simulates the trading loop's signal queries to validate caching works.
"""

import os
import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.cache import get_cache, is_redis_cache
from polytrader.core.config import get_settings
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories.signal_repository import SignalRepository


def main():
    """Test signal caching with production data."""
    print("=" * 70)
    print("PRODUCTION SIGNAL CACHE TEST")
    print("=" * 70)
    print()

    # Check environment
    print("🔍 Environment Check:")
    print(f"  CACHE_TYPE: {os.environ.get('CACHE_TYPE', 'not set')}")
    print(f"  REDISHOST: {os.environ.get('REDISHOST', 'not set')}")
    print(f"  REDISPORT: {os.environ.get('REDISPORT', 'not set')}")
    print()

    # Check cache
    print("📦 Cache Configuration:")
    cache = get_cache()
    using_redis = is_redis_cache()
    print(f"  Type: {'Redis ✅' if using_redis else 'In-Memory ⚠️'}")

    if using_redis:
        try:
            # Test Redis connection
            cache.client.ping()
            print("  Status: Connected ✅")

            # Get Redis info
            info = cache.client.info()
            print(f"  Memory: {info.get('used_memory_human')}")
            print(f"  Keys: {info.get('db0', {}).get('keys', 0) if 'db0' in info else 'unknown'}")
            print(f"  Hit rate: {info.get('keyspace_hits', 0) / max(info.get('keyspace_hits', 0) + info.get('keyspace_misses', 1), 1) * 100:.1f}%")
        except Exception as e:
            print(f"  Status: Error - {e}")
            return
    else:
        print("⚠️  Using in-memory cache - Redis not configured")
        return

    print()

    # Connect to database
    print("📊 Connecting to database...")
    db = get_database()
    settings = get_settings()

    with db.session() as session:
        repo = SignalRepository(session, settings=settings)

        # Find active markets with signals
        print("🔍 Finding active markets with signals...")

        from sqlalchemy import text, func
        from polytrader.data.storage.models import SignalModel

        # Get top 5 most active markets (by signal count)
        query = session.query(
            SignalModel.market_id,
            SignalModel.outcome_id,
            func.count(SignalModel.id).label('signal_count'),
            func.max(SignalModel.timestamp).label('latest_signal')
        ).filter(
            SignalModel.timestamp >= datetime.now(timezone.utc) - timedelta(hours=24)
        ).group_by(
            SignalModel.market_id,
            SignalModel.outcome_id
        ).order_by(
            text('signal_count DESC')
        ).limit(5)

        active_markets = query.all()

        if not active_markets:
            print("❌ No recent signals found in database")
            print("   Trading loop may not be running")
            return

        print(f"✅ Found {len(active_markets)} active markets\n")

        # Test caching for each market
        for i, (market_id, outcome_id, signal_count, latest_signal) in enumerate(active_markets, 1):
            print(f"{'='*70}")
            print(f"Test {i}/5: Market {market_id[:16]}... / Outcome {outcome_id[:16]}...")
            print(f"{'='*70}")
            print(f"  Signals in 24h: {signal_count}")
            print(f"  Latest signal: {latest_signal}")
            print()

            # Clear cache to ensure clean test
            cache_key = f"signal:recent:{market_id}:{outcome_id}:100"
            cache.delete(cache_key)

            # Query 1: Cache MISS (should query database)
            print("  Query 1: First query (expect cache MISS)")
            import time
            start = time.time()
            result1 = repo.get_recent(
                market_id=market_id,
                outcome_id=outcome_id,
                limit=100,
                use_cache=True
            )
            elapsed1 = (time.time() - start) * 1000
            print(f"    Found: {len(result1)} signals")
            print(f"    Latency: {elapsed1:.1f}ms")

            # Check if cached
            cached = cache.get(cache_key)
            if cached is not None:
                print(f"    Cache: ✅ Stored ({len(cached)} signals)")
            else:
                print(f"    Cache: ❌ Not stored")
            print()

            # Query 2: Cache HIT (should use cache)
            print("  Query 2: Second query (expect cache HIT)")
            start = time.time()
            result2 = repo.get_recent(
                market_id=market_id,
                outcome_id=outcome_id,
                limit=100,
                use_cache=True
            )
            elapsed2 = (time.time() - start) * 1000
            print(f"    Found: {len(result2)} signals")
            print(f"    Latency: {elapsed2:.1f}ms")

            # Verify from cache
            if result1 is result2:
                print(f"    Cache: ✅ HIT (same object)")
            elif len(result1) == len(result2):
                print(f"    Cache: ⚠️  Equal but not identical")
            else:
                print(f"    Cache: ❌ Different results")

            # Calculate speedup
            if elapsed1 > 0 and elapsed2 > 0:
                speedup = elapsed1 / elapsed2
                print(f"    Speedup: {speedup:.1f}x faster")
            print()

        # Overall cache stats
        print("=" * 70)
        print("📊 OVERALL CACHE STATS")
        print("=" * 70)

        # Get all signal cache keys
        all_keys = cache.client.keys("polytrader:production:signal:recent:*")
        print(f"  Signal cache keys: {len(all_keys)}")

        if len(all_keys) > 0:
            # Sample TTLs
            ttls = []
            for key in all_keys[:20]:  # Sample first 20
                ttl = cache.client.ttl(key)
                if ttl > 0:
                    ttls.append(ttl)

            if ttls:
                avg_ttl = sum(ttls) / len(ttls)
                print(f"  Average TTL: {avg_ttl:.1f}s (expected: ~10-20s)")
                print(f"  TTL range: {min(ttls)}s - {max(ttls)}s")

        # Redis stats
        info = cache.client.info()
        hits = info.get('keyspace_hits', 0)
        misses = info.get('keyspace_misses', 0)
        total = hits + misses
        hit_rate = (hits / total * 100) if total > 0 else 0

        print()
        print(f"  Total cache lookups: {total:,}")
        print(f"  Cache hits: {hits:,}")
        print(f"  Cache misses: {misses:,}")
        print(f"  Hit rate: {hit_rate:.1f}%")

        # Success criteria
        print()
        print("=" * 70)
        print("✅ SUCCESS CRITERIA")
        print("=" * 70)

        success = True

        if len(all_keys) > 0:
            print("✅ Signal cache keys present")
        else:
            print("❌ No signal cache keys found")
            success = False

        if hit_rate > 50:
            print(f"✅ Cache hit rate: {hit_rate:.1f}% (>50%)")
        else:
            print(f"⚠️  Cache hit rate: {hit_rate:.1f}% (<50%)")

        if ttls and 0 < avg_ttl <= 20:
            print(f"✅ TTL within expected range: {avg_ttl:.1f}s")
        elif ttls:
            print(f"⚠️  TTL outside expected range: {avg_ttl:.1f}s")
        else:
            print("⚠️  Could not verify TTL")

        print()
        if success:
            print("🎉 SIGNAL CACHING IS WORKING!")
        else:
            print("⚠️  SIGNAL CACHING NEEDS ATTENTION")

        print("=" * 70)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
