"""
Cache abstraction layer for Polytrader.

Provides a unified interface for caching that supports both in-memory
and Redis implementations, enabling easy migration as the system scales.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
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
            logger.debug("cache_hit", key=key)
            return value
        except KeyError:
            logger.debug("cache_miss", key=key)
            return default

    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        """Set value in cache."""
        ttl_seconds = ttl if ttl is not None else self.default_ttl
        expiry = datetime.utcnow() + timedelta(seconds=ttl_seconds)
        self.cache[key] = (value, expiry)
        logger.debug("cache_set", key=key, ttl=ttl_seconds)

    def delete(self, key: str) -> None:
        """Delete key from cache."""
        try:
            del self.cache[key]
            logger.debug("cache_delete", key=key)
        except KeyError:
            logger.debug("cache_delete_miss", key=key)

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
    """

    def __init__(
        self,
        host: str = "localhost",
        port: int = 6379,
        db: int = 0,
        password: Optional[str] = None,
        default_ttl: int = 60,
    ) -> None:
        """Initialize Redis cache.

        Args:
            host: Redis host
            port: Redis port
            db: Redis database number
            password: Redis password (if required)
            default_ttl: Default time to live in seconds
        """
        try:
            import redis

            self.client = redis.Redis(
                host=host,
                port=port,
                db=db,
                password=password,
                decode_responses=False,  # We'll handle encoding/decoding
            )
            # Test connection
            self.client.ping()
            self.default_ttl = default_ttl
            logger.info(
                "redis_cache_initialized",
                host=host,
                port=port,
                db=db,
                default_ttl=default_ttl,
            )
        except ImportError:
            raise ImportError(
                "Redis is not installed. Install it with: pip install redis>=5.0.0"
            ) from None
        except Exception as e:
            logger.error("redis_connection_failed", error=str(e))
            raise

    def get(self, key: str, default: Any = None) -> Any:
        """Get value from cache."""
        try:
            value = self.client.get(key)
            if value is None:
                logger.debug("cache_miss", key=key)
                return default
            # Deserialize JSON
            decoded = json.loads(value.decode("utf-8"))
            logger.debug("cache_hit", key=key)
            return decoded
        except Exception as e:
            logger.warning("redis_get_error", key=key, error=str(e))
            return default

    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        """Set value in cache."""
        try:
            # Serialize to JSON
            serialized = json.dumps(value).encode("utf-8")
            ttl_seconds = ttl if ttl is not None else self.default_ttl
            self.client.setex(key, ttl_seconds, serialized)
            logger.debug("cache_set", key=key, ttl=ttl_seconds)
        except Exception as e:
            logger.warning("redis_set_error", key=key, error=str(e))
            # Don't raise - cache failures shouldn't break the app

    def delete(self, key: str) -> None:
        """Delete key from cache."""
        try:
            self.client.delete(key)
            logger.debug("cache_delete", key=key)
        except Exception as e:
            logger.warning("redis_delete_error", key=key, error=str(e))

    def clear(self) -> None:
        """Clear all entries from cache."""
        try:
            self.client.flushdb()
            logger.info("cache_cleared")
        except Exception as e:
            logger.warning("redis_clear_error", error=str(e))

    def exists(self, key: str) -> bool:
        """Check if key exists in cache."""
        try:
            return bool(self.client.exists(key))
        except Exception as e:
            logger.warning("redis_exists_error", key=key, error=str(e))
            return False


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
            _cache = RedisCache(
                host=settings.redis_host,
                port=settings.redis_port,
                db=settings.redis_db,
                password=settings.redis_password if settings.redis_password else None,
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
