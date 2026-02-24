#!/usr/bin/env python3
"""
Definitively verify which cache type is being used.
Run via: railway run --service <service-name> python scripts/diagnostic/verify_cache_type.py
"""
import sys
from pathlib import Path

project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root / "src"))

def main():
    """Verify actual cache type in use."""
    print("=" * 70)
    print("CACHE TYPE VERIFICATION")
    print("=" * 70)
    print()

    # Import after path is set
    from polytrader.core.cache import get_cache
    from polytrader.core.config import get_settings

    settings = get_settings()

    # Show configuration
    print("Configuration:")
    print(f"  CACHE_TYPE env var: {settings.cache_type}")
    print(f"  REDIS_HOST: {settings.redis_host}")
    print()

    # Get cache instance (singleton, so this is what the app uses)
    cache = get_cache()
    cache_type_name = type(cache).__name__

    print(f"Actual Cache Type: {cache_type_name}")
    print()

    if cache_type_name == "RedisCache":
        print("✅ CONFIRMED: Using Redis")

        # Test actual Redis connectivity
        try:
            # Ping
            result = cache.client.ping()
            print(f"  Redis PING: {'✅ OK' if result else '❌ FAILED'}")

            # Get info
            info = cache.client.info()
            print(f"  Redis Version: {info.get('redis_version', 'unknown')}")
            print(f"  Connected Clients: {info.get('connected_clients', 0)}")
            print(f"  Used Memory: {info.get('used_memory_human', 'unknown')}")

            # Check for polytrader keys
            key_pattern = f"polytrader:{settings.environment}:*"
            keys = cache.client.keys(key_pattern)
            print(f"  Polytrader Keys Found: {len(keys)}")
            if keys:
                print(f"  Sample Keys: {keys[:5]}")

            # Test write/read
            test_key = "test:verification:key"
            cache.set(test_key, "verified", ttl=60)
            retrieved = cache.get(test_key)
            print(f"  Write/Read Test: {'✅ OK' if retrieved == 'verified' else '❌ FAILED'}")
            cache.delete(test_key)

        except Exception as e:
            print(f"❌ Redis Error: {e}")
            return 1

    elif cache_type_name == "InMemoryCache":
        print("❌ USING IN-MEMORY CACHE (Not Redis)")
        print()
        print("Reasons:")
        if settings.cache_type != "redis":
            print(f"  - CACHE_TYPE is '{settings.cache_type}' (expected 'redis')")
        if not settings.redis_host:
            print("  - REDIS_HOST is not set")
        return 1
    else:
        print(f"❌ Unknown cache type: {cache_type_name}")
        return 1

    print()
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
