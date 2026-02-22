"""
Repository for signal operations.
"""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import and_, desc
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from polytrader.core.cache import get_cache
from polytrader.core.config import Settings, get_settings
from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.data.storage.models import SignalModel

logger = get_logger(__name__)


class SignalRepository:
    """Repository for signal operations with deduplication support."""

    def __init__(self, session: Session, settings: Optional[Settings] = None) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
            settings: Optional settings. If not provided, uses global settings.
        """
        self.session = session
        self._settings = settings or get_settings()

    def _compute_bucket(self, timestamp: datetime) -> datetime:
        """Compute time bucket for a timestamp.

        The bucket is the timestamp floored to the nearest N-minute boundary,
        where N is configured via signal_dedup_bucket_minutes.

        Args:
            timestamp: Signal timestamp.

        Returns:
            Bucket timestamp (floored to bucket boundary).
        """
        bucket_minutes = self._settings.signal_dedup_bucket_minutes
        minute = timestamp.minute
        bucket_minute = (minute // bucket_minutes) * bucket_minutes
        return timestamp.replace(minute=bucket_minute, second=0, microsecond=0)

    def _get_current_bucket_signal(
        self,
        market_id: str,
        outcome_id: str,
        source: str,
        bucket: datetime,
    ) -> Optional[SignalModel]:
        """Get existing signal in the current bucket.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            source: Signal source (strategy name).
            bucket: Time bucket.

        Returns:
            Existing SignalModel or None.
        """
        return (
            self.session.query(SignalModel)
            .filter(
                and_(
                    SignalModel.market_id == market_id,
                    SignalModel.outcome_id == outcome_id,
                    SignalModel.source == source,
                    SignalModel.signal_bucket == bucket,
                )
            )
            .first()
        )

    def create_or_update(self, signal: Signal) -> Optional[SignalModel]:
        """Create or update a signal with deduplication.

        This method implements time-bucketed deduplication:
        - Only one signal per (market_id, outcome_id, source) per time bucket
        - Within a bucket, only updates if direction changed or strength changed by >threshold
        - Uses ON CONFLICT DO UPDATE for atomic upsert (follows FactorRepository pattern)

        Args:
            signal: Signal to create/update.

        Returns:
            Created/updated SignalModel, or None if skipped (no meaningful change).
        """
        bucket = self._compute_bucket(signal.timestamp)

        # Check for existing signal in bucket
        existing = self._get_current_bucket_signal(
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            source=signal.source,
            bucket=bucket,
        )

        if existing:
            # Check if update is warranted
            direction_changed = existing.direction != signal.direction.value
            strength_change = abs(Decimal(str(signal.strength)) - existing.strength)
            threshold = Decimal(str(self._settings.signal_dedup_strength_threshold))

            if not direction_changed and strength_change <= threshold:
                logger.debug(
                    "signal_skipped_no_change",
                    market_id=signal.market_id[:16] if signal.market_id else None,
                    source=signal.source,
                    strength_change=float(strength_change),
                    threshold=float(threshold),
                )
                return None

        # Prepare values for upsert
        values = {
            "symbol": signal.symbol,
            "market_id": signal.market_id,
            "outcome_id": signal.outcome_id,
            "outcome_direction": signal.outcome_direction,
            "direction": signal.direction.value,
            "strength": signal.strength,
            "timestamp": signal.timestamp,
            "source": signal.source,
            "signal_metadata": json.dumps(signal.metadata) if signal.metadata else None,
            "signal_bucket": bucket,
        }

        stmt = insert(SignalModel).values(**values)
        # Note: Use database column name "metadata" not Python attribute name "signal_metadata"
        stmt = stmt.on_conflict_do_update(
            constraint="uq_signals_market_outcome_source_bucket",
            set_={
                "direction": stmt.excluded.direction,
                "strength": stmt.excluded.strength,
                "timestamp": stmt.excluded.timestamp,
                "metadata": stmt.excluded.metadata,  # DB column name
                "outcome_direction": stmt.excluded.outcome_direction,
            },
        )

        self.session.execute(stmt)

        # Invalidate cache for this market + outcome combination
        # Must delete ALL cache entries for this market+outcome (all limits and time buckets)
        if signal.market_id and signal.outcome_id:
            cache = get_cache()

            # Pattern matches: signal:recent:{market_id}:{outcome_id}:*
            # This covers all limits and time buckets
            cache_pattern = f"signal:recent:{signal.market_id}:{signal.outcome_id}:*"

            # For Redis, use pattern-based deletion (SCAN + DEL)
            from polytrader.core.cache import is_redis_cache

            invalidated_count = 0
            if is_redis_cache():
                try:
                    # Get Redis client (access internal client)
                    redis_client = cache.client
                    # Build full pattern with prefix
                    full_pattern = cache._make_key(cache_pattern)
                    # Use SCAN to find matching keys (safe for production)
                    cursor = 0
                    while True:
                        cursor, keys = redis_client.scan(cursor=cursor, match=full_pattern, count=100)
                        if keys:
                            redis_client.delete(*keys)
                            invalidated_count += len(keys)
                        if cursor == 0:
                            break
                except Exception as e:
                    logger.warning("cache_invalidation_error", error=str(e))
            else:
                # For in-memory cache, manually check each key (less efficient but works)
                # This is fine since in-memory cache is only used in dev/test
                for limit in [100, 50, 200, 20, 500]:  # Common limit values
                    cache.delete(f"signal:recent:{signal.market_id}:{signal.outcome_id}:{limit}")
                    invalidated_count += 1

            logger.info(
                "signal_cache_invalidated",
                market_id=signal.market_id[:16] if signal.market_id else None,
                outcome_id=signal.outcome_id[:16] if signal.outcome_id else None,
                invalidated_count=invalidated_count,
            )

        # Return the updated/created signal
        return self._get_current_bucket_signal(
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            source=signal.source,
            bucket=bucket,
        )

    def bulk_create_or_update(self, signals: list) -> tuple[int, int]:
        """Bulk upsert signals in one round-trip (reduces latency vs Nx create_or_update).
        Skips per-signal cache invalidation; cache TTL handles staleness.
        Returns (created_or_updated_count, skipped_count).
        """
        if not signals:
            return (0, 0)
        from sqlalchemy.dialects.postgresql import insert
        rows = []
        for signal in signals:
            bucket = self._compute_bucket(signal.timestamp)
            rows.append({
                "symbol": signal.symbol,
                "market_id": signal.market_id,
                "outcome_id": signal.outcome_id,
                "outcome_direction": signal.outcome_direction,
                "direction": signal.direction.value,
                "strength": signal.strength,
                "timestamp": signal.timestamp,
                "source": signal.source,
                "signal_metadata": json.dumps(signal.metadata) if signal.metadata else None,
                "signal_bucket": bucket,
            })
        stmt = insert(SignalModel).values(rows)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_signals_market_outcome_source_bucket",
            set_={
                "direction": stmt.excluded.direction,
                "strength": stmt.excluded.strength,
                "timestamp": stmt.excluded.timestamp,
                "metadata": stmt.excluded.metadata,
                "outcome_direction": stmt.excluded.outcome_direction,
            },
        )
        self.session.execute(stmt)
        return (len(rows), 0)

    def create(self, signal: Signal) -> SignalModel:
        """Create a new signal (legacy method).

        NOTE: Prefer create_or_update() for deduplication support.
        This method is kept for backward compatibility but may fail
        on duplicate constraint violations.

        Args:
            signal: Signal model.

        Returns:
            Created signal model.
        """
        bucket = self._compute_bucket(signal.timestamp)

        db_signal = SignalModel(
            symbol=signal.symbol,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            outcome_direction=signal.outcome_direction,
            direction=signal.direction.value,
            strength=signal.strength,
            timestamp=signal.timestamp,
            source=signal.source,
            signal_metadata=json.dumps(signal.metadata) if signal.metadata else None,
            signal_bucket=bucket,
        )
        self.session.add(db_signal)
        return db_signal

    def get_recent(
        self,
        market_id: Optional[str] = None,
        outcome_id: Optional[str] = None,
        source: Optional[str] = None,
        limit: int = 100,
        since: Optional[datetime] = None,
        use_cache: bool = True,
    ) -> list[SignalModel]:
        """Get recent signals with Redis caching.

        Cache is only used for queries with market_id + outcome_id (source filter bypasses cache).
        The 'since' parameter is bucketed to 5-minute intervals to improve cache hit rates.
        Cache TTL: 20 seconds (signals are time-sensitive but 20s staleness is acceptable).

        Args:
            market_id: Market ID (optional).
            outcome_id: Outcome ID (optional).
            source: Signal source/strategy name (optional).
            limit: Maximum number of results.
            since: Get signals since this time (optional, bucketed to 5-min intervals for caching).
            use_cache: Whether to use Redis cache (default: True).

        Returns:
            List of signal models.
        """
        # Cache for queries with market_id + outcome_id (source filter excluded - too many permutations)
        cache_key = None
        if use_cache and market_id and outcome_id and not source:
            # Bucket 'since' to 5-minute intervals to improve cache hit rate
            # This means queries within the same 5-minute window share the same cache
            since_bucket = None
            if since:
                # Round down to nearest 5-minute bucket
                bucket_minutes = 5
                epoch = int(since.timestamp())
                bucket_epoch = (epoch // (bucket_minutes * 60)) * (bucket_minutes * 60)
                since_bucket = bucket_epoch

            # Build cache key with bucketed since timestamp
            if since_bucket:
                cache_key = f"signal:recent:{market_id}:{outcome_id}:{limit}:since_{since_bucket}"
            else:
                cache_key = f"signal:recent:{market_id}:{outcome_id}:{limit}"

            cache = get_cache()
            cached = cache.get(cache_key)
            if cached is not None:
                logger.info(
                    "signal_cache_hit",
                    market_id=market_id[:16] if market_id else None,
                    outcome_id=outcome_id[:16] if outcome_id else None,
                    limit=limit,
                    since_bucket=since_bucket,
                )
                return cached

        # Execute query
        query = self.session.query(SignalModel)

        if market_id and outcome_id:
            query = query.filter(
                and_(
                    SignalModel.market_id == market_id,
                    SignalModel.outcome_id == outcome_id,
                )
            )
        elif market_id:
            query = query.filter(SignalModel.market_id == market_id)

        if source:
            query = query.filter(SignalModel.source == source)

        if since:
            query = query.filter(SignalModel.timestamp >= since)

        results = query.order_by(desc(SignalModel.timestamp)).limit(limit).all()

        # Cache result (20-second TTL for time-sensitive data)
        if cache_key:
            cache = get_cache()
            cache.set(cache_key, results, ttl=20)

            # Extract since_bucket from cache_key for logging
            since_bucket_log = None
            if ":since_" in cache_key:
                since_bucket_log = cache_key.split(":since_")[1]

            logger.info(
                "signal_cache_miss",
                market_id=market_id[:16] if market_id else None,
                outcome_id=outcome_id[:16] if outcome_id else None,
                limit=limit,
                since_bucket=since_bucket_log,
            )

        return results
