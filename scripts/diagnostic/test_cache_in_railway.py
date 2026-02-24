#!/usr/bin/env python3
"""
Test cache connectivity from WITHIN Railway environment.
This must be run using: railway run --service <service-name> python scripts/diagnostic/test_cache_in_railway.py
"""
import sys
from pathlib import Path

project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root / "src"))

def main():
    """Test cache initialization and connectivity."""
    print("=" * 70)
    print("RAILWAY CACHE TEST")
    print("=" * 70)
    print()

    # Import after path is set
    from polytrader.core.config import get_settings
    from polytrader.core.cache import get_cache

    settings = get_settings()

    # Show configuration
    print("Configuration:")
    print(f"  CACHE_TYPE: {settings.cache_type}")
    print(f"  REDIS_HOST: {settings.redis_host}")
    print(f"  REDIS_PORT: {settings.redis_port}")
    print(f"  REDIS_PASSWORD: {'***' if settings.redis_password else '(not set)'}")
    print()

    # Determine what cache should be used
    should_use_redis = settings.cache_type == "redis" and settings.redis_host
    print(f"Expected cache type: {'Redis' if should_use_redis else 'InMemory'}")
    print()

    # Initialize cache (this will log redis_cache_initialized or in_memory_cache_initialized)
    print("Initializing cache...")
    try:
        cache = get_cache()
        cache_type_name = type(cache).__name__
        print(f"✅ Cache initialized: {cache_type_name}")
        print()

        if cache_type_name == "RedisCache":
            print("Testing Redis connection...")
            try:
                # Test ping
                result = cache.client.ping()
                if result:
                    print("✅ Redis PING successful")
                else:
                    print("❌ Redis PING failed")
                    return 1

                # Test set/get
                test_key = "railway:test:connection"
                test_value = "working"
                cache.set(test_key, test_value, ttl=60)
                retrieved = cache.get(test_key)

                if retrieved == test_value:
                    print("✅ Redis SET/GET successful")
                    cache.delete(test_key)
                else:
                    print(f"❌ Redis SET/GET failed (got: {retrieved})")
                    return 1

                # Get Redis info
                info = cache.client.info()
                print()
                print("Redis Info:")
                print(f"  Version: {info.get('redis_version')}")
                print(f"  Connected clients: {info.get('connected_clients')}")
                print(f"  Memory used: {info.get('used_memory_human')}")
                print(f"  Total keys: {info.get('db0', {}).get('keys', 0)}")

                print()
                print("=" * 70)
                print("✅ SUCCESS: Redis is working correctly!")
                print("=" * 70)
                return 0

            except Exception as e:
                print(f"❌ Redis operation failed: {e}")
                return 1

        elif cache_type_name == "InMemoryCache":
            print("⚠️  Using InMemoryCache (Redis not connected)")
            print()
            print("Reasons:")
            if settings.cache_type != "redis":
                print(f"  - CACHE_TYPE is '{settings.cache_type}' (not 'redis')")
            if not settings.redis_host:
                print("  - REDIS_HOST is not set")
            print()
            print("To enable Redis:")
            print("  1. Ensure CACHE_TYPE=redis is set in service variables")
            print("  2. Ensure Redis service is connected to this service")
            print("  3. Redeploy the service")
            return 1
        else:
            print(f"❌ Unknown cache type: {cache_type_name}")
            return 1

    except Exception as e:
        print(f"❌ Cache initialization failed: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
