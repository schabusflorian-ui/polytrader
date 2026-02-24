#!/usr/bin/env python3
"""
Check what keys exist in Redis.
Usage: python scripts/diagnostic/check_redis_keys.py <redis_url>
"""
import sys

def main():
    """Check Redis keys directly."""
    if len(sys.argv) < 2:
        print("Usage: python scripts/diagnostic/check_redis_keys.py <redis_url>")
        print("Example: python scripts/diagnostic/check_redis_keys.py redis://default:password@host:6379")
        return 1

    redis_url = sys.argv[1]

    try:
        import redis
    except ImportError:
        print("❌ redis package not installed")
        print("Install with: pip3 install redis")
        return 1

    print("=" * 70)
    print("REDIS KEY CHECK")
    print("=" * 70)
    print()

    try:
        # Connect to Redis
        r = redis.from_url(redis_url, decode_responses=True)

        # Test connection
        r.ping()
        print("✅ Connected to Redis")
        print()

        # Get Redis info
        info = r.info()
        print(f"Redis Version: {info.get('redis_version', 'unknown')}")
        print(f"Connected Clients: {info.get('connected_clients', 0)}")
        print(f"Used Memory: {info.get('used_memory_human', 'unknown')}")
        print(f"Total Keys: {info.get('db0', {}).get('keys', 0)}")
        print()

        # Check for polytrader keys
        print("Checking for polytrader keys...")
        patterns = [
            "polytrader:*",
            "polytrader:production:*",
            "polytrader:staging:*",
        ]

        for pattern in patterns:
            keys = r.keys(pattern)
            print(f"  Pattern '{pattern}': {len(keys)} keys")
            if keys:
                print(f"    Sample: {keys[:10]}")

        # Get all keys (if not too many)
        all_keys = r.keys("*")
        print()
        print(f"Total keys in Redis: {len(all_keys)}")
        if len(all_keys) < 50:
            print(f"All keys: {all_keys}")
        else:
            print(f"First 20 keys: {all_keys[:20]}")

        print()
        print("=" * 70)
        if any(r.keys(p) for p in patterns):
            print("✅ Polytrader is USING Redis (keys found)")
        else:
            print("❌ No polytrader keys found - may not be using Redis")
        print("=" * 70)

    except redis.ConnectionError as e:
        print(f"❌ Connection Error: {e}")
        return 1
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
