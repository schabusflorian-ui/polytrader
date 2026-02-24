#!/usr/bin/env python3
"""
Diagnostic script to check Redis cache configuration.

Usage:
    python scripts/diagnostic/check_redis_config.py

This will show:
- Whether CACHE_TYPE is set to "redis"
- Whether REDISHOST/redis_host is configured
- Whether Redis connection is actually working
- What cache type is being used
"""
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.core.config import get_settings
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


def main():
    """Check Redis configuration and connection."""
    print("=" * 70)
    print("REDIS CONFIGURATION DIAGNOSTIC")
    print("=" * 70)
    print()

    settings = get_settings()

    # Check cache_type setting
    print("1. CACHE_TYPE Setting:")
    print(f"   cache_type = '{settings.cache_type}'")
    if settings.cache_type == "redis":
        print("   ✅ Set to 'redis'")
    else:
        print("   ❌ NOT set to 'redis' (defaulting to 'memory')")
        print("   FIX: Set environment variable CACHE_TYPE=redis")
    print()

    # Check redis_host setting
    print("2. Redis Host Configuration:")
    print(f"   redis_host = '{settings.redis_host}'")
    if settings.redis_host:
        print(f"   ✅ Redis host configured: {settings.redis_host}")
    else:
        print("   ❌ Redis host NOT configured")
        print("   FIX: Set REDISHOST or REDIS_HOST environment variable")
    print()

    # Check redis_port
    print("3. Redis Port:")
    print(f"   redis_port = {settings.redis_port}")
    print()

    # Check redis_password
    print("4. Redis Password:")
    if settings.redis_password and settings.redis_password.get_secret_value():
        print("   ✅ Password configured (redacted)")
    else:
        print("   ⚠️  No password configured")
    print()

    # Check what cache will be used
    print("5. Resulting Cache Type:")
    will_use_redis = settings.cache_type == "redis" and bool(settings.redis_host)
    if will_use_redis:
        print("   ✅ Will use REDIS cache")
    else:
        print("   ❌ Will use IN-MEMORY cache")
        print()
        print("   Reasons:")
        if settings.cache_type != "redis":
            print(f"   - cache_type is '{settings.cache_type}' (not 'redis')")
        if not settings.redis_host:
            print("   - redis_host is empty")
    print()

    # Try to initialize cache
    print("6. Cache Initialization Test:")
    try:
        from polytrader.core.cache import get_cache
        cache = get_cache()
        cache_type_name = type(cache).__name__
        print(f"   Cache initialized: {cache_type_name}")

        if cache_type_name == "RedisCache":
            print("   ✅ Using RedisCache")
            # Test connection
            try:
                cache.client.ping()
                print("   ✅ Redis connection SUCCESSFUL (ping OK)")
            except Exception as e:
                print(f"   ❌ Redis connection FAILED: {e}")
        elif cache_type_name == "InMemoryCache":
            print("   ⚠️  Using InMemoryCache (Redis not configured)")

    except Exception as e:
        print(f"   ❌ Cache initialization FAILED: {e}")
        import traceback
        traceback.print_exc()
    print()

    # Summary
    print("=" * 70)
    print("SUMMARY")
    print("=" * 70)

    if will_use_redis:
        print("✅ Redis cache is properly configured")
        print()
        print("Expected log on service startup:")
        print('   redis_cache_initialized host=... port=6379')
    else:
        print("❌ Redis cache is NOT properly configured")
        print()
        print("ACTION REQUIRED:")
        print("1. In Railway dashboard → Your Service → Variables")
        print("2. Add environment variable:")
        print("   CACHE_TYPE=redis")
        print("3. Redeploy the service")
        print()
        print("After redeployment, you should see this log:")
        print('   redis_cache_initialized host=... port=6379')
    print()
    print("=" * 70)


if __name__ == "__main__":
    main()
