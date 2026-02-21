#!/usr/bin/env python3
"""Quick Redis validation - can be run via railway run."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

try:
    import redis

    host = os.environ.get("REDISHOST", "redis-q233.railway.internal")
    port = int(os.environ.get("REDISPORT", 6379))
    password = os.environ.get("REDIS_PASSWORD")

    print("="*70)
    print("SIGNAL CACHE VALIDATION")
    print("="*70)
    print()
    print(f"Connecting to Redis at {host}:{port}...")

    r = redis.Redis(
        host=host,
        port=port,
        password=password,
        decode_responses=True,
        socket_connect_timeout=5,
    )

    r.ping()
    print("✅ Redis connected!")
    print()

    # Check signal cache keys
    signal_keys = r.keys("*signal:recent:*")
    print(f"📦 Signal cache keys: {len(signal_keys)}")

    # Get cache stats
    info = r.info()
    hits = info.get('keyspace_hits', 0)
    misses = info.get('keyspace_misses', 0)
    total = hits + misses
    hit_rate = (hits / total * 100) if total > 0 else 0

    print(f"📊 Hit rate: {hit_rate:.1f}%")
    print(f"   Hits: {hits:,}")
    print(f"   Misses: {misses:,}")
    print()

    # Sample TTLs
    if signal_keys:
        print("🔍 Sample signal keys (first 3):")
        for i, key in enumerate(list(signal_keys)[:3], 1):
            ttl = r.ttl(key)
            ttl_str = f"{ttl}s" if ttl > 0 else ("no expiry" if ttl == -1 else "expired")
            print(f"   {i}. {key[:60]}...")
            print(f"      TTL: {ttl_str}")
        print()

    # Result
    print("="*70)
    if len(signal_keys) > 0:
        print(f"✅ VALIDATION PASSED: {len(signal_keys)} signal cache keys found")
        if hit_rate > 80:
            print(f"   Hit rate EXCELLENT ({hit_rate:.1f}%)")
        elif hit_rate > 50:
            print(f"   Hit rate GOOD ({hit_rate:.1f}%)")
        else:
            print(f"   Hit rate needs improvement ({hit_rate:.1f}%)")
    else:
        print("⏳ VALIDATION PENDING: No signal cache keys found yet")
        print("   Wait 5-10 minutes for trading activity")
    print("="*70)

except Exception as e:
    print(f"❌ Error: {e}")
    sys.exit(1)
