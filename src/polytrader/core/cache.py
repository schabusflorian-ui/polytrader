"""
Cache abstraction layer for Polytrader.

Provides a unified interface for caching that supports both in-memory
and Redis implementations, enabling easy migration as the system scales.
"""

from __future__ import annotations

import json
import pickle
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from cachetools import TTLCache

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class Cache(ABC):
    """Abstract base class for cache implementations."""

    @abstractmethod
    def get(self, key: str, default: Any = None) -> Any:
        """Get value from cache.

        Args:
            key: Cache key
            default: Default value if key not found

        Returns:
            Cached value or default
        """
        pass

    @abstractmethod
    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        """Set value in cache.

        Args:
            key: Cache key
            value: Value to cache
            ttl: Time to live in seconds (None for no expiration)
        """
        pass

    @abstractmethod
    def delete(self, key: str) -> None:
        """Delete key from cache.

        Args:
            key: Cache key to delete
        """
        pass

    @abstractmethod
    def clear(self) -> None:
        """Clear all entries from cache."""
        pass

    @abstractmethod
    def exists(self, key: str) -> bool:
        """Check if key exists in cache.

        Args:
            key: Cache key to check

        Returns:
            True if key exists, False otherwise
        """
        pass


class InMemoryCache(Cache):
    """In-memory cache implementation using TTLCache.

    Suitable for single-instance deployments. Data is lost on restart.
    """

    def __init__(self, maxsize: int = 1000, default_ttl: int = 60) -> None:
        """Initialize in-memory cache.

        Args:
            maxsize: Maximum number of entries
            default_ttl: Default time to live in seconds
        """
        self.cache: TTLCache[str, tuple[Any, datetime]] = TTLCache(
            maxsize=maxsize,
            ttl=default_ttl,
        )
        self.default_ttl = default_ttl
        logger.info("in_memory_cache_initialized", maxsize=maxsize, default_ttl=default_ttl)

    def get(self, key: str, default: Any = None) -> Any:
        """Get value from cache."""
        try:
            value, _ = self.cache[key]
            # NOTE: cache_hit/miss logs removed to reduce log volume (Railway 500/sec limit)
            return value
        except KeyError:
            return default

    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        """Set value in cache."""
        ttl_seconds = ttl if ttl is not None else self.default_ttl
        expiry = datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)
        self.cache[key] = (value, expiry)
        # NOTE: cache_set log removed to reduce log volume

    def delete(self, key: str) -> None:
        """Delete key from cache."""
        try:
            del self.cache[key]
        except KeyError:
            pass  # Key didn't exist, that's fine

    def clear(self) -> None:
        """Clear all entries from cache."""
        self.cache.clear()
        logger.info("cache_cleared")

    def exists(self, key: str) -> bool:
        """Check if key exists in cache."""
        return key in self.cache


class RedisCache(Cache):
    """Redis cache implementation.

    Suitable for multi-instance deployments. Requires Redis server.
    
    Features:
    - Connection pooling for performance
    - Distributed locking for multi-instance coordination
    - Health checking
    - Key prefixing for namespace isolation
    - Graceful degradation on connection failures
    """

    def __init__(
        self,
        host: str = "localhost",
        port: int = 6379,
        db: int = 0,
        password: Optional[str] = None,
        default_ttl: int = 60,
        key_prefix: str = "polytrader:",
        max_connections: int = 10,
        socket_timeout: float = 5.0,
        socket_connect_timeout: float = 5.0,
    ) -> None:
        """Initialize Redis cache with connection pooling.

        Args:
            host: Redis host
            port: Redis port
            db: Redis database number
            password: Redis password (if required)
            default_ttl: Default time to live in seconds
            key_prefix: Prefix for all keys (namespace isolation)
            max_connections: Maximum connections in pool
            socket_timeout: Socket timeout in seconds
            socket_connect_timeout: Connection timeout in seconds
        """
        try:
            import redis
            from redis import ConnectionPool

            # Create connection pool for better performance
            self.pool = ConnectionPool(
                host=host,
                port=port,
                db=db,
                password=password,
                max_connections=max_connections,
                socket_timeout=socket_timeout,
                socket_connect_timeout=socket_connect_timeout,
                decode_responses=False,
            )
            self.client = redis.Redis(connection_pool=self.pool)
            
            # Test connection
            self.client.ping()
            
            self.default_ttl = default_ttl
            self.key_prefix = key_prefix
            self._healthy = True
            
            logger.info(
                "redis_cache_initialized",
                host=host,
                port=port,
                db=db,
                default_ttl=default_ttl,
                max_connections=max_connections,
            )
        except ImportError:
            raise ImportError(
                "Redis is not installed. Install it with: pip install redis>=5.0.0"
            ) from None
        except Exception as e:
            logger.error("redis_connection_failed", error=str(e))
            raise

    def _make_key(self, key: str) -> str:
        """Create prefixed key for namespace isolation."""
        return f"{self.key_prefix}{key}"

    def get(self, key: str, default: Any = None) -> Any:
        """Get value from cache."""
        try:
            value = self.client.get(self._make_key(key))
            if value is None:
                return default
            # Deserialize with pickle (supports complex Python objects like MarketData)
            decoded = pickle.loads(value)
            # NOTE: cache_hit/miss logs removed to reduce log volume (Railway 500/sec limit)
            self._healthy = True
            return decoded
        except Exception as e:
            logger.warning("redis_get_error", key=key, error=str(e))
            self._healthy = False
            return default

    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        """Set value in cache."""
        try:
            # Serialize with pickle (supports complex Python objects like MarketData)
            serialized = pickle.dumps(value)
            ttl_seconds = ttl if ttl is not None else self.default_ttl
            self.client.setex(self._make_key(key), ttl_seconds, serialized)
            # NOTE: cache_set log removed to reduce log volume
            self._healthy = True
        except Exception as e:
            logger.warning("redis_set_error", key=key, error=str(e))
            self._healthy = False
            # Don't raise - cache failures shouldn't break the app

    def delete(self, key: str) -> None:
        """Delete key from cache."""
        try:
            self.client.delete(self._make_key(key))
            # NOTE: cache_delete log removed to reduce log volume
        except Exception as e:
            logger.warning("redis_delete_error", key=key, error=str(e))

    def clear(self) -> None:
        """Clear all entries from cache (within prefix namespace)."""
        try:
            # Only clear keys with our prefix
            pattern = f"{self.key_prefix}*"
            cursor = 0
            while True:
                cursor, keys = self.client.scan(cursor=cursor, match=pattern, count=100)
                if keys:
                    self.client.delete(*keys)
                if cursor == 0:
                    break
            logger.info("cache_cleared", prefix=self.key_prefix)
        except Exception as e:
            logger.warning("redis_clear_error", error=str(e))

    def exists(self, key: str) -> bool:
        """Check if key exists in cache."""
        try:
            return bool(self.client.exists(self._make_key(key)))
        except Exception as e:
            logger.warning("redis_exists_error", key=key, error=str(e))
            return False

    def get_many(self, keys: list[str]) -> dict[str, Any]:
        """Get multiple values from cache efficiently.

        Args:
            keys: List of cache keys

        Returns:
            Dictionary of key -> value for found keys
        """
        try:
            prefixed_keys = [self._make_key(k) for k in keys]
            values = self.client.mget(prefixed_keys)

            result = {}
            for key, value in zip(keys, values):
                if value is not None:
                    try:
                        result[key] = pickle.loads(value)
                    except (pickle.UnpicklingError, TypeError, ValueError) as e:
                        logger.debug("redis_pickle_load_failed", key=key, error=str(e))
            return result
        except Exception as e:
            logger.warning("redis_get_many_error", error=str(e))
            return {}

    def set_many(self, items: dict[str, Any], ttl: Optional[int] = None) -> None:
        """Set multiple values in cache efficiently.

        Args:
            items: Dictionary of key -> value to cache
            ttl: Time to live in seconds
        """
        try:
            ttl_seconds = ttl if ttl is not None else self.default_ttl
            pipe = self.client.pipeline()

            for key, value in items.items():
                serialized = pickle.dumps(value)
                pipe.setex(self._make_key(key), ttl_seconds, serialized)

            pipe.execute()
            logger.debug("cache_set_many", count=len(items))
        except Exception as e:
            logger.warning("redis_set_many_error", error=str(e))

    def acquire_lock(
        self,
        lock_name: str,
        timeout: int = 10,
        blocking: bool = True,
        blocking_timeout: float = 5.0,
    ) -> Optional["RedisLock"]:
        """Acquire a distributed lock.
        
        Useful for coordinating operations across multiple instances.
        
        Args:
            lock_name: Name of the lock
            timeout: Lock auto-release timeout in seconds
            blocking: Whether to wait for lock
            blocking_timeout: How long to wait for lock
            
        Returns:
            RedisLock context manager if acquired, None otherwise
        """
        try:
            lock = self.client.lock(
                self._make_key(f"lock:{lock_name}"),
                timeout=timeout,
                blocking=blocking,
                blocking_timeout=blocking_timeout,
            )
            if lock.acquire():
                return RedisLock(lock)
            return None
        except Exception as e:
            logger.warning("redis_lock_error", lock_name=lock_name, error=str(e))
            return None

    def is_healthy(self) -> bool:
        """Check if Redis connection is healthy.
        
        Returns:
            True if Redis is reachable
        """
        try:
            self.client.ping()
            self._healthy = True
            return True
        except (ConnectionError, TimeoutError, OSError) as e:
            logger.debug("redis_health_check_failed", error=str(e))
            self._healthy = False
            return False

    def get_stats(self) -> dict:
        """Get cache statistics.

        Returns:
            Dictionary with cache stats including memory details
        """
        try:
            info = self.client.info()
            pool_info = self.pool.connection_kwargs

            # Memory stats for alerting thresholds
            used_memory_bytes = info.get("used_memory", 0)
            maxmemory_bytes = info.get("maxmemory", 0)
            memory_utilization = None
            if maxmemory_bytes > 0:
                memory_utilization = round(used_memory_bytes / maxmemory_bytes, 4)

            return {
                "healthy": self._healthy,
                "connected_clients": info.get("connected_clients", 0),
                "used_memory": info.get("used_memory_human", "unknown"),
                "used_memory_bytes": used_memory_bytes,
                "maxmemory_bytes": maxmemory_bytes,
                "maxmemory_human": info.get("maxmemory_human", "unlimited"),
                "memory_utilization": memory_utilization,
                "used_memory_peak": info.get("used_memory_peak_human", "unknown"),
                "keyspace_hits": info.get("keyspace_hits", 0),
                "keyspace_misses": info.get("keyspace_misses", 0),
                "total_keys": sum(
                    int(v.get("keys", 0))
                    for k, v in info.items()
                    if k.startswith("db") and isinstance(v, dict)
                ),
                "pool_max_connections": pool_info.get("max_connections", 0),
            }
        except Exception as e:
            logger.warning("redis_stats_error", error=str(e))
            return {"healthy": False, "error": str(e)}

    def publish(self, channel: str, message: Any) -> int:
        """Publish message to Redis channel (for cache invalidation).
        
        Args:
            channel: Channel name
            message: Message to publish
            
        Returns:
            Number of subscribers that received the message
        """
        try:
            serialized = json.dumps(message, default=str)
            return self.client.publish(self._make_key(channel), serialized)
        except Exception as e:
            logger.warning("redis_publish_error", channel=channel, error=str(e))
            return 0


class RedisLock:
    """Context manager for Redis distributed locks."""
    
    def __init__(self, lock):
        """Initialize with Redis lock object."""
        self._lock = lock
    
    def __enter__(self):
        """Enter context."""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Exit context and release lock."""
        try:
            self._lock.release()
        except (RuntimeError, ConnectionError) as e:
            logger.debug("redis_lock_release_failed_exit", error=str(e))
        return False
    
    def release(self):
        """Manually release the lock."""
        try:
            self._lock.release()
        except (RuntimeError, ConnectionError) as e:
            logger.debug("redis_lock_manual_release_failed", error=str(e))


# Global cache instance
_cache: Optional[Cache] = None


def get_cache() -> Cache:
    """Get or create the global cache instance.

    Returns:
        Cache instance (InMemoryCache by default, RedisCache if configured)

    Example:
        ```python
        from polytrader.core.cache import get_cache

        cache = get_cache()
        value = cache.get("my_key", default="default_value")
        cache.set("my_key", "my_value", ttl=60)
        ```
    """
    global _cache
    if _cache is None:
        from polytrader.core.config import get_settings

        settings = get_settings()
        # Use Redis if configured, otherwise in-memory
        if settings.cache_type == "redis" and settings.redis_host:
            try:
                # Extract password from SecretStr (empty string means no password)
                password = settings.redis_password.get_secret_value() if settings.redis_password else None
                _cache = RedisCache(
                    host=settings.redis_host,
                    port=settings.redis_port,
                    db=settings.redis_db,
                    password=password if password else None,
                    default_ttl=settings.cache_default_ttl,
                    key_prefix=f"polytrader:{settings.environment}:",
                )
            except Exception as e:
                logger.warning(
                    "redis_fallback_to_memory",
                    error=str(e),
                    message="Redis unavailable, falling back to in-memory cache",
                )
                _cache = InMemoryCache(
                    maxsize=settings.cache_maxsize,
                    default_ttl=settings.cache_default_ttl,
                )
        else:
            _cache = InMemoryCache(
                maxsize=settings.cache_maxsize,
                default_ttl=settings.cache_default_ttl,
            )
    return _cache


def reset_cache() -> None:
    """Reset the global cache instance (useful for testing)."""
    global _cache
    _cache = None


def is_redis_cache() -> bool:
    """Check if the current cache is Redis-backed.
    
    Returns:
        True if using RedisCache, False otherwise
    """
    cache = get_cache()
    return isinstance(cache, RedisCache)


def get_cache_stats() -> dict:
    """Get cache statistics.
    
    Returns:
        Dictionary with cache stats
    """
    cache = get_cache()
    if isinstance(cache, RedisCache):
        return cache.get_stats()
    elif isinstance(cache, InMemoryCache):
        return {
            "type": "memory",
            "size": len(cache.cache),
            "maxsize": cache.cache.maxsize,
            "default_ttl": cache.default_ttl,
        }
    return {"type": "unknown"}


class CacheHealthCheck:
    """Health check for cache with detailed status."""
    
    def __init__(self):
        """Initialize cache health check."""
        pass
    
    def is_healthy(self) -> bool:
        """Check if cache is healthy.
        
        Returns:
            True if cache is operational
        """
        try:
            cache = get_cache()
            if isinstance(cache, RedisCache):
                return cache.is_healthy()
            # In-memory cache is always "healthy"
            return True
        except (AttributeError, RuntimeError) as e:
            logger.warning("cache_health_check_failed", error=str(e))
            return False
    
    def get_status(self) -> dict:
        """Get detailed cache status.

        Returns:
            Dictionary with health status
        """
        try:
            cache = get_cache()
            stats = get_cache_stats()

            return {
                "healthy": self.is_healthy(),
                "type": "redis" if isinstance(cache, RedisCache) else "memory",
                "stats": stats,
            }
        except Exception as e:
            return {
                "healthy": False,
                "error": str(e),
            }


class CacheMemoryMonitor:
    """Monitor cache memory usage and create alerts when thresholds exceeded.

    Thresholds:
    - If maxmemory is configured: warn at 80%, critical at 90% utilization
    - If maxmemory not configured: warn at 500MB, critical at 1GB absolute

    Usage:
        monitor = CacheMemoryMonitor()
        monitor.check_memory()  # Creates alerts if thresholds exceeded
    """

    # Utilization thresholds (when maxmemory is configured)
    UTILIZATION_WARNING = 0.80
    UTILIZATION_CRITICAL = 0.90

    # Absolute thresholds in bytes (when maxmemory is not configured)
    ABSOLUTE_WARNING_BYTES = 500 * 1024 * 1024  # 500 MB
    ABSOLUTE_CRITICAL_BYTES = 1024 * 1024 * 1024  # 1 GB

    def __init__(self) -> None:
        """Initialize cache memory monitor."""
        self._last_check_result: Optional[dict] = None

    def check_memory(self) -> dict:
        """Check cache memory and create alerts if thresholds exceeded.

        Returns:
            Dictionary with check results including status and any alerts created.
        """
        from polytrader.observability.alerts import get_alert_manager

        result = {
            "status": "healthy",
            "memory_bytes": 0,
            "maxmemory_bytes": 0,
            "utilization": None,
            "alerts_created": [],
            "alerts_resolved": [],
        }

        cache = get_cache()
        if not isinstance(cache, RedisCache):
            result["status"] = "skipped"
            result["reason"] = "not_redis"
            return result

        try:
            stats = cache.get_stats()
        except Exception as e:
            logger.warning("cache_memory_check_failed", error=str(e))
            result["status"] = "error"
            result["error"] = str(e)
            return result

        memory_bytes = stats.get("used_memory_bytes", 0)
        maxmemory_bytes = stats.get("maxmemory_bytes", 0)
        utilization = stats.get("memory_utilization")

        result["memory_bytes"] = memory_bytes
        result["maxmemory_bytes"] = maxmemory_bytes
        result["utilization"] = utilization
        result["memory_human"] = stats.get("used_memory", "unknown")

        alert_manager = get_alert_manager()

        # Determine severity based on thresholds
        severity = None
        alert_rule = None
        message = None

        if maxmemory_bytes > 0 and utilization is not None:
            # Use utilization-based thresholds
            if utilization >= self.UTILIZATION_CRITICAL:
                severity = "critical"
                alert_rule = "cache_memory_critical"
                message = f"Redis memory at {utilization:.1%} of maxmemory ({stats.get('used_memory', 'unknown')} / {stats.get('maxmemory_human', 'unknown')})"
            elif utilization >= self.UTILIZATION_WARNING:
                severity = "warning"
                alert_rule = "cache_memory_warning"
                message = f"Redis memory at {utilization:.1%} of maxmemory ({stats.get('used_memory', 'unknown')} / {stats.get('maxmemory_human', 'unknown')})"
        else:
            # Use absolute thresholds (no maxmemory configured)
            if memory_bytes >= self.ABSOLUTE_CRITICAL_BYTES:
                severity = "critical"
                alert_rule = "cache_memory_critical"
                message = f"Redis memory usage high: {stats.get('used_memory', 'unknown')} (no maxmemory limit configured)"
            elif memory_bytes >= self.ABSOLUTE_WARNING_BYTES:
                severity = "warning"
                alert_rule = "cache_memory_warning"
                message = f"Redis memory usage elevated: {stats.get('used_memory', 'unknown')} (no maxmemory limit configured)"

        # Create or resolve alerts
        if severity:
            result["status"] = severity
            # Check if alert already exists
            existing = alert_manager.get_active_alerts(
                component="cache",
                alert_rule=alert_rule,
            )
            if not existing:
                alert_manager.create_alert(
                    severity=severity,
                    title=f"Redis Cache Memory {severity.title()}",
                    message=message,
                    component="cache",
                    alert_rule=alert_rule,
                    metadata={
                        "memory_bytes": memory_bytes,
                        "maxmemory_bytes": maxmemory_bytes,
                        "utilization": utilization,
                        "total_keys": stats.get("total_keys", 0),
                    },
                )
                result["alerts_created"].append(alert_rule)
                logger.warning(
                    "cache_memory_alert_created",
                    severity=severity,
                    memory_bytes=memory_bytes,
                    utilization=utilization,
                )
        else:
            # Auto-resolve any existing memory alerts
            for rule in ["cache_memory_warning", "cache_memory_critical"]:
                active_alerts = alert_manager.get_active_alerts(
                    component="cache",
                    alert_rule=rule,
                )
                for alert in active_alerts:
                    alert_manager.resolve_alert(alert.id)
                    result["alerts_resolved"].append(rule)
                    logger.info(
                        "cache_memory_alert_resolved",
                        alert_rule=rule,
                        memory_bytes=memory_bytes,
                    )

        self._last_check_result = result
        return result

    def get_last_check(self) -> Optional[dict]:
        """Get result of last memory check.

        Returns:
            Last check result or None if never checked.
        """
        return self._last_check_result


# Global memory monitor instance
_cache_memory_monitor: Optional[CacheMemoryMonitor] = None


def get_cache_memory_monitor() -> CacheMemoryMonitor:
    """Get or create the global cache memory monitor.

    Returns:
        CacheMemoryMonitor instance
    """
    global _cache_memory_monitor
    if _cache_memory_monitor is None:
        _cache_memory_monitor = CacheMemoryMonitor()
    return _cache_memory_monitor


def check_cache_memory() -> dict:
    """Convenience function to check cache memory health.

    Returns:
        Dictionary with memory check results
    """
    return get_cache_memory_monitor().check_memory()
