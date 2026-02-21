#!/bin/bash
# Quick validation check for signal caching in production
# Run this from: railway shell --service polytrader-intelligence

python3 -c "
from polytrader.core.cache import get_cache, is_redis_cache

cache = get_cache()
print('=' * 70)
print('QUICK SIGNAL CACHE VALIDATION')
print('=' * 70)
print()

if is_redis_cache():
    try:
        cache.client.ping()
        print('✅ Redis connected')
        print()

        # Check signal cache keys
        signal_keys = cache.client.keys('*signal:recent:*')
        print(f'📦 Signal cache keys: {len(signal_keys)}')

        # Show cache stats
        info = cache.client.info()
        hits = info.get('keyspace_hits', 0)
        misses = info.get('keyspace_misses', 0)
        total = hits + misses
        hit_rate = (hits / total * 100) if total > 0 else 0

        print(f'📊 Hit rate: {hit_rate:.1f}%')
        print(f'   Hits: {hits:,}')
        print(f'   Misses: {misses:,}')
        print()

        # Sample a few keys to show TTL
        if signal_keys:
            print('🔍 Sample keys (first 3):')
            for i, key in enumerate(list(signal_keys)[:3], 1):
                key_str = key.decode('utf-8') if isinstance(key, bytes) else key
                ttl = cache.client.ttl(key)
                ttl_str = f'{ttl}s' if ttl > 0 else ('no expiry' if ttl == -1 else 'expired')
                print(f'   {i}. {key_str[:60]}...')
                print(f'      TTL: {ttl_str}')
            print()

        # Validation result
        print('=' * 70)
        if len(signal_keys) > 0:
            print('✅ VALIDATION PASSED: Signal caching is ACTIVE')
            print(f'   {len(signal_keys)} markets cached')
            if hit_rate > 80:
                print(f'   Hit rate EXCELLENT ({hit_rate:.1f}%)')
            elif hit_rate > 50:
                print(f'   Hit rate GOOD ({hit_rate:.1f}%)')
            else:
                print(f'   Hit rate needs improvement ({hit_rate:.1f}%)')
        else:
            print('⏳ VALIDATION PENDING: No signal cache keys found yet')
            print('   This is normal if:')
            print('   - Trading loop just started (< 5 minutes ago)')
            print('   - No active signal queries yet')
            print('   - Cache keys expired (20s TTL)')
            print()
            print('   Wait 5-10 minutes and run this check again')
        print('=' * 70)

    except Exception as e:
        print(f'❌ Redis error: {e}')
else:
    print('❌ Redis NOT connected - using in-memory cache')
    print('   Check CACHE_TYPE and Redis environment variables')
"
