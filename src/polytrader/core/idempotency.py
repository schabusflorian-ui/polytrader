"""
Idempotency System.

Ensures safe retries and prevents duplicate orders by tracking
idempotency keys and request results.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, TypeVar, Union

from sqlalchemy import text

from polytrader.core.logging import get_logger

logger = get_logger(__name__)

T = TypeVar("T")


@dataclass
class IdempotencyRecord:
    """Idempotency record for a request."""

    key: str
    """Idempotency key."""

    request_hash: str
    """Hash of request parameters."""

    result: Any
    """Cached result (if available)."""

    created_at: datetime
    """Creation time."""

    expires_at: datetime
    """Expiration time."""

    status: str
    """Status: 'pending', 'completed', 'failed'."""


class IdempotencyStore:
    """In-memory idempotency store.
    
    In production, would use Redis or database for distributed systems.
    """

    def __init__(self, default_ttl_seconds: int = 3600):
        """Initialize idempotency store.
        
        Args:
            default_ttl_seconds: Default TTL for idempotency keys (1 hour).
        """
        self._records: dict[str, IdempotencyRecord] = {}
        self.default_ttl = default_ttl_seconds

    def get(self, key: str) -> Optional[IdempotencyRecord]:
        """Get idempotency record.
        
        Args:
            key: Idempotency key.
        
        Returns:
            IdempotencyRecord or None if not found/expired.
        """
        record = self._records.get(key)
        if not record:
            return None

        # Check expiration
        if datetime.now(timezone.utc) > record.expires_at:
            del self._records[key]
            return None

        return record

    def set(
        self,
        key: str,
        request_hash: str,
        result: Any = None,
        status: str = "pending",
        ttl_seconds: Optional[int] = None,
    ) -> IdempotencyRecord:
        """Set idempotency record.
        
        Args:
            key: Idempotency key.
            request_hash: Hash of request parameters.
            result: Optional result to cache.
            status: Status ('pending', 'completed', 'failed').
            ttl_seconds: Optional TTL override.
        
        Returns:
            Created IdempotencyRecord.
        """
        now = datetime.now(timezone.utc)
        ttl = ttl_seconds or self.default_ttl

        record = IdempotencyRecord(
            key=key,
            request_hash=request_hash,
            result=result,
            created_at=now,
            expires_at=now + timedelta(seconds=ttl),
            status=status,
        )

        self._records[key] = record
        return record

    def update(
        self,
        key: str,
        result: Any = None,
        status: str = "completed",
    ) -> bool:
        """Update idempotency record.
        
        Args:
            key: Idempotency key.
            result: Optional result to cache.
            status: New status.
        
        Returns:
            True if record was updated, False if not found.
        """
        record = self._records.get(key)
        if not record:
            return False

        record.result = result
        record.status = status
        return True

    def delete(self, key: str) -> bool:
        """Delete idempotency record.
        
        Args:
            key: Idempotency key.
        
        Returns:
            True if record was deleted, False if not found.
        """
        if key in self._records:
            del self._records[key]
            return True
        return False

    def cleanup_expired(self) -> int:
        """Clean up expired records.
        
        Returns:
            Number of records cleaned up.
        """
        now = datetime.now(timezone.utc)
        expired_keys = [
            key
            for key, record in self._records.items()
            if now > record.expires_at
        ]

        for key in expired_keys:
            del self._records[key]

        return len(expired_keys)


class DatabaseIdempotencyStore:
    """Database-backed idempotency store.

    Persists idempotency keys to PostgreSQL for durability across restarts.
    CRITICAL: Required for production to prevent duplicate orders on service restart.
    """

    def __init__(self, database: Any, default_ttl_seconds: int = 3600):
        """Initialize database idempotency store.

        Args:
            database: Database instance with session() context manager.
            default_ttl_seconds: Default TTL for idempotency keys (1 hour).
        """
        self.database = database
        self.default_ttl = default_ttl_seconds

    def get(self, key: str) -> Optional[IdempotencyRecord]:
        """Get idempotency record from database.

        Args:
            key: Idempotency key.

        Returns:
            IdempotencyRecord or None if not found/expired.
        """
        try:
            with self.database.session() as session:
                result = session.execute(
                    text("""SELECT key, request_hash, result, status, created_at, expires_at
                       FROM idempotency_keys
                       WHERE key = :key AND expires_at > NOW()"""),
                    {"key": key}
                ).fetchone()

                if not result:
                    return None

                return IdempotencyRecord(
                    key=result[0],
                    request_hash=result[1],
                    result=json.loads(result[2]) if result[2] else None,
                    status=result[3],
                    created_at=result[4],
                    expires_at=result[5],
                )
        except Exception as e:
            logger.error("idempotency_get_failed", key=key, error=str(e))
            return None

    def set(
        self,
        key: str,
        request_hash: str,
        result: Any = None,
        status: str = "pending",
        ttl_seconds: Optional[int] = None,
    ) -> IdempotencyRecord:
        """Set idempotency record in database.

        Args:
            key: Idempotency key.
            request_hash: Hash of request parameters.
            result: Optional result to cache.
            status: Status ('pending', 'completed', 'failed').
            ttl_seconds: Optional TTL override.

        Returns:
            Created IdempotencyRecord.
        """
        now = datetime.now(timezone.utc)
        ttl = ttl_seconds or self.default_ttl
        expires_at = now + timedelta(seconds=ttl)

        result_json = json.dumps(result) if result is not None else None

        try:
            with self.database.session() as session:
                # Use upsert to handle race conditions
                session.execute(
                    text("""INSERT INTO idempotency_keys (key, request_hash, result, status, created_at, expires_at, updated_at)
                       VALUES (:key, :request_hash, :result, :status, :created_at, :expires_at, :updated_at)
                       ON CONFLICT (key) DO UPDATE SET
                           request_hash = EXCLUDED.request_hash,
                           result = EXCLUDED.result,
                           status = EXCLUDED.status,
                           expires_at = EXCLUDED.expires_at,
                           updated_at = EXCLUDED.updated_at"""),
                    {
                        "key": key,
                        "request_hash": request_hash,
                        "result": result_json,
                        "status": status,
                        "created_at": now,
                        "expires_at": expires_at,
                        "updated_at": now,
                    }
                )
                session.commit()

            return IdempotencyRecord(
                key=key,
                request_hash=request_hash,
                result=result,
                created_at=now,
                expires_at=expires_at,
                status=status,
            )
        except Exception as e:
            logger.error("idempotency_set_failed", key=key, error=str(e))
            raise

    def update(
        self,
        key: str,
        result: Any = None,
        status: str = "completed",
    ) -> bool:
        """Update idempotency record in database.

        Args:
            key: Idempotency key.
            result: Optional result to cache.
            status: New status.

        Returns:
            True if record was updated, False if not found.
        """
        result_json = json.dumps(result) if result is not None else None

        try:
            with self.database.session() as session:
                row_count = session.execute(
                    """UPDATE idempotency_keys
                       SET result = :result, status = :status, updated_at = NOW()
                       WHERE key = :key""",
                    {"key": key, "result": result_json, "status": status}
                ).rowcount
                session.commit()
                return row_count > 0
        except Exception as e:
            logger.error("idempotency_update_failed", key=key, error=str(e))
            return False

    def delete(self, key: str) -> bool:
        """Delete idempotency record from database.

        Args:
            key: Idempotency key.

        Returns:
            True if record was deleted, False if not found.
        """
        try:
            with self.database.session() as session:
                row_count = session.execute(
                    "DELETE FROM idempotency_keys WHERE key = :key",
                    {"key": key}
                ).rowcount
                session.commit()
                return row_count > 0
        except Exception as e:
            logger.error("idempotency_delete_failed", key=key, error=str(e))
            return False

    def cleanup_expired(self) -> int:
        """Clean up expired records from database.

        Returns:
            Number of records cleaned up.
        """
        try:
            with self.database.session() as session:
                row_count = session.execute(
                    "DELETE FROM idempotency_keys WHERE expires_at < NOW()"
                ).rowcount
                session.commit()
                logger.debug("idempotency_cleanup_complete", cleaned=row_count)
                return row_count
        except Exception as e:
            logger.error("idempotency_cleanup_failed", error=str(e))
            return 0


# Type alias for either store implementation
IdempotencyStoreType = Union[IdempotencyStore, DatabaseIdempotencyStore]


def get_idempotency_store(database: Any = None) -> IdempotencyStoreType:
    """Get idempotency store - ALWAYS database-backed in production.

    CRITICAL: In production, idempotency MUST be database-backed to prevent
    duplicate orders on service restart. In-memory store only allowed in test
    environment.

    Args:
        database: Optional database instance. If None, will be auto-created
                 in production environments.

    Returns:
        Idempotency store instance (database-backed in production).

    Raises:
        RuntimeError: If database cannot be obtained in production.
    """
    import os

    environment = os.getenv("ENVIRONMENT", "production")

    # Allow in-memory store ONLY in test environment and only if explicitly requested
    if environment == "test" and database is None:
        logger.warning(
            "using_in_memory_idempotency_store",
            env="test",
            warning="Idempotency will not persist across restarts - only safe in tests!",
        )
        return IdempotencyStore()

    # Production: database is REQUIRED
    if database is None:
        logger.info("auto_creating_database_for_idempotency_store", environment=environment)
        try:
            from polytrader.data.storage import get_database

            database = get_database()
        except Exception as e:
            logger.critical(
                "failed_to_get_database_for_idempotency",
                environment=environment,
                error=str(e),
                exc_info=True,
            )
            raise RuntimeError(
                f"CRITICAL: Cannot create idempotency store without database in {environment} environment. "
                f"Duplicate orders possible! Error: {e}"
            ) from e

    logger.info("using_database_idempotency_store", environment=environment)
    return DatabaseIdempotencyStore(database=database)


class IdempotencyManager:
    """Manages idempotency for requests.
    
    Usage:
        manager = IdempotencyManager()
        
        @manager.idempotent(key_prefix="order")
        def place_order(order_data):
            # ... place order ...
            return result
    """

    def __init__(self, store: Optional[IdempotencyStore] = None):
        """Initialize idempotency manager.
        
        Args:
            store: Optional idempotency store (creates default if None).
        """
        self.store = store or IdempotencyStore()

    def generate_key(
        self,
        prefix: str,
        request_data: dict[str, Any],
        user_id: Optional[str] = None,
    ) -> str:
        """Generate idempotency key from request data.
        
        Args:
            prefix: Key prefix (e.g., "order", "trade").
            request_data: Request data dictionary.
            user_id: Optional user ID.
        
        Returns:
            Idempotency key string.
        """
        # Create deterministic hash from request data
        data_str = json.dumps(request_data, sort_keys=True)
        if user_id:
            data_str = f"{user_id}:{data_str}"

        hash_value = hashlib.sha256(data_str.encode()).hexdigest()[:16]
        return f"{prefix}:{hash_value}"

    def check_duplicate(
        self,
        key: str,
        request_hash: str,
    ) -> tuple[bool, Optional[Any]]:
        """Check if request is duplicate.
        
        Args:
            key: Idempotency key.
            request_hash: Hash of request parameters.
        
        Returns:
            Tuple of (is_duplicate, cached_result).
        """
        record = self.store.get(key)
        if not record:
            return False, None

        # Check if request matches
        if record.request_hash != request_hash:
            logger.warning(
                "idempotency_key_collision",
                key=key,
                expected_hash=record.request_hash,
                actual_hash=request_hash,
            )
            return False, None

        # Return cached result if available
        if record.status == "completed" and record.result is not None:
            logger.debug("idempotency_cache_hit", key=key)
            return True, record.result

        # Request is in progress or failed
        return True, None

    def record_request(
        self,
        key: str,
        request_hash: str,
        ttl_seconds: Optional[int] = None,
    ) -> IdempotencyRecord:
        """Record a new request.
        
        Args:
            key: Idempotency key.
            request_hash: Hash of request parameters.
            ttl_seconds: Optional TTL override.
        
        Returns:
            Created IdempotencyRecord.
        """
        return self.store.set(
            key=key,
            request_hash=request_hash,
            status="pending",
            ttl_seconds=ttl_seconds,
        )

    def record_result(
        self,
        key: str,
        result: Any,
        status: str = "completed",
    ) -> bool:
        """Record request result.
        
        Args:
            key: Idempotency key.
            result: Result to cache.
            status: Status ('completed' or 'failed').
        
        Returns:
            True if record was updated.
        """
        return self.store.update(key, result=result, status=status)

    def idempotent(
        self,
        key_prefix: str = "request",
        ttl_seconds: Optional[int] = None,
    ):
        """Decorator to make function idempotent.
        
        Args:
            key_prefix: Prefix for idempotency key.
            ttl_seconds: Optional TTL override.
        
        Returns:
            Decorator function.
        """
        def decorator(func):
            def wrapper(*args, **kwargs):
                # Generate key from function name and arguments
                request_data = {
                    "func": func.__name__,
                    "args": str(args),
                    "kwargs": str(kwargs),
                }
                key = self.generate_key(key_prefix, request_data)
                request_hash = hashlib.sha256(
                    json.dumps(request_data, sort_keys=True).encode()
                ).hexdigest()

                # Check for duplicate
                is_duplicate, cached_result = self.check_duplicate(key, request_hash)
                if is_duplicate:
                    if cached_result is not None:
                        return cached_result
                    # Request in progress - raise error
                    raise IdempotencyError(
                        f"Request with key '{key}' is already in progress"
                    )

                # Record request
                self.record_request(key, request_hash, ttl_seconds)

                try:
                    # Execute function
                    result = func(*args, **kwargs)
                    # Record result
                    self.record_result(key, result, status="completed")
                    return result
                except Exception as e:
                    # Record failure
                    self.record_result(key, result=None, status="failed")
                    raise

            return wrapper
        return decorator


class IdempotencyError(Exception):
    """Raised when idempotency check fails."""

    pass


# Global idempotency manager instance
_global_manager: Optional["IdempotencyManager"] = None


def get_idempotency_manager(database: Any = None) -> "IdempotencyManager":
    """Get global idempotency manager instance.

    CRITICAL: For production, call initialize_idempotency_manager(database) during startup
    to ensure idempotency keys are persisted across service restarts.

    Args:
        database: Optional database instance. If provided and manager not initialized,
                  creates a database-backed idempotency store.

    Returns:
        Global IdempotencyManager instance.
    """
    global _global_manager
    if _global_manager is None:
        store = get_idempotency_store(database=database)
        _global_manager = IdempotencyManager(store=store)
        if database is not None:
            logger.info("idempotency_manager_initialized_with_database")
        else:
            logger.warning(
                "idempotency_manager_initialized_without_database",
                warning="CRITICAL: Idempotency will not persist - call initialize_idempotency_manager(database) first!"
            )
    return _global_manager


def initialize_idempotency_manager(database: Any) -> "IdempotencyManager":
    """Initialize global idempotency manager with database persistence.

    CRITICAL: Call this during application startup to ensure idempotency
    keys persist across service restarts and prevent duplicate orders.

    Args:
        database: Database instance with session() context manager.

    Returns:
        Initialized IdempotencyManager with database-backed store.
    """
    global _global_manager
    store = DatabaseIdempotencyStore(database=database)
    _global_manager = IdempotencyManager(store=store)
    logger.info("idempotency_manager_initialized_with_database_persistence")
    return _global_manager


def set_idempotency_manager(manager: "IdempotencyManager") -> None:
    """Set global idempotency manager instance.
    
    Args:
        manager: IdempotencyManager instance to use.
    """
    global _global_manager
    _global_manager = manager


def generate_idempotency_key(
    prefix: str,
    request_data: dict[str, Any],
    user_id: Optional[str] = None,
) -> str:
    """Generate idempotency key.
    
    Args:
        prefix: Key prefix.
        request_data: Request data.
        user_id: Optional user ID.
    
    Returns:
        Idempotency key.
    """
    return get_idempotency_manager().generate_key(prefix, request_data, user_id)
