#!/usr/bin/env python3
"""
Quick Redis connection test for Railway services.
Checks if Redis is actually working in production.
"""
import sys
from pathlib import Path

project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


def main():
    """Test Redis connection in Railway environment."""
    from polytrader.core.cache import get_cache

    print("Testing Redis connection...")
    print()

    # Get cache instance
    cache = get_cache()
    cache_type = type(cache).__name__

    print(f"Cache type: {cache_type}")

    if cache_type == "RedisCache":
        print("✅ RedisCache is initialized")
        print()

        # Test ping
        try:
            result = cache.client.ping()
            if result:
                print("✅ Redis PING successful")
            else:
                print("❌ Redis PING failed")
        except Exception as e:
            print(f"❌ Redis connection error: {e}")
            return 1

        # Test set/get
        try:
            test_key = "test:redis:connection"
            test_value = "working"

            cache.set(test_key, test_value, ttl=60)
            retrieved = cache.get(test_key)

            if retrieved == test_value:
                print("✅ Redis SET/GET successful")
            else:
                print(f"❌ Redis SET/GET failed (got: {retrieved})")
                return 1

            # Cleanup
            cache.delete(test_key)

        except Exception as e:
            print(f"❌ Redis operation error: {e}")
            return 1

        print()
        print("=" * 50)
        print("✅ Redis is working correctly!")
        print("=" * 50)
        return 0

    elif cache_type == "InMemoryCache":
        print("❌ Using InMemoryCache (Redis not configured)")
        print()
        print("Check:")
        print("1. Is CACHE_TYPE=redis in Railway variables?")
        print("2. Is REDISHOST configured?")
        print("3. Check service logs for 'redis_cache_initialized'")
        return 1

    else:
        print(f"❌ Unknown cache type: {cache_type}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
