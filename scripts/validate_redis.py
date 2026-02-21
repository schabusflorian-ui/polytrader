#!/usr/bin/env python3
"""
Validate Redis connectivity and show cached data.

Usage:
    python scripts/validate_redis.py
"""

import os
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import redis


def main():
    """Connect to Redis and show stats."""
    host = os.environ.get("REDISHOST", "redis-q233.railway.internal")
    port = int(os.environ.get("REDISPORT", 6379))
    password = os.environ.get("REDIS_PASSWORD")

    print(f"Connecting to Redis at {host}:{port}...")

    try:
        r = redis.Redis(
            host=host,
            port=port,
            password=password,
            decode_responses=True,
            socket_connect_timeout=5,
        )

        # Test connection
        r.ping()
        print("✅ Redis connection successful!\n")

        # Get INFO stats
        info = r.info()
        print("=== Redis Stats ===")
        print(f"  Redis version: {info.get('redis_version')}")
        print(f"  Connected clients: {info.get('connected_clients')}")
        print(f"  Used memory: {info.get('used_memory_human')}")
        print(f"  Total connections received: {info.get('total_connections_received')}")
        print(f"  Total commands processed: {info.get('total_commands_processed')}")
        print(f"  Keyspace hits: {info.get('keyspace_hits', 0)}")
        print(f"  Keyspace misses: {info.get('keyspace_misses', 0)}")

        hits = info.get('keyspace_hits', 0)
        misses = info.get('keyspace_misses', 0)
        if hits + misses > 0:
            hit_rate = hits / (hits + misses) * 100
            print(f"  Hit rate: {hit_rate:.1f}%")
        print()

        # Get all keys
        keys = r.keys("*")
        print(f"=== Cached Keys ({len(keys)} total) ===")

        # Group by prefix
        key_groups = {}
        for key in keys:
            prefix = key.split(":")[0] if ":" in key else "other"
            key_groups.setdefault(prefix, []).append(key)

        for prefix, keys_in_group in sorted(key_groups.items()):
            print(f"\n{prefix}: ({len(keys_in_group)} keys)")
            for key in sorted(keys_in_group)[:10]:  # Show first 10
                key_type = r.type(key)
                ttl = r.ttl(key)
                ttl_str = f"{ttl}s" if ttl > 0 else ("no expiry" if ttl == -1 else "expired")
                print(f"    {key} (type={key_type}, ttl={ttl_str})")
            if len(keys_in_group) > 10:
                print(f"    ... and {len(keys_in_group) - 10} more")

        print("\n✅ Redis is working correctly!")

        # Show who's connected
        print("\n=== Connected Clients ===")
        clients = r.client_list()
        for i, client in enumerate(clients[:10], 1):
            print(f"  {i}. {client.get('addr')} (age={client.get('age')}s, cmd={client.get('cmd')})")

    except redis.ConnectionError as e:
        print(f"❌ Failed to connect to Redis: {e}")
        print(f"\nCheck:")
        print(f"  - REDISHOST={host}")
        print(f"  - REDISPORT={port}")
        print(f"  - REDIS_PASSWORD={'set' if password else 'NOT SET'}")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()