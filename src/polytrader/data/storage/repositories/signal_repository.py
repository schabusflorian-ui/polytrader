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

        # Return the updated/created signal
        return self._get_current_bucket_signal(
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            source=signal.source,
            bucket=bucket,
        )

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
    ) -> list[SignalModel]:
        """Get recent signals.

        Args:
            market_id: Market ID (optional).
            outcome_id: Outcome ID (optional).
            source: Signal source/strategy name (optional).
            limit: Maximum number of results.
            since: Get signals since this time (optional).

        Returns:
            List of signal models.
        """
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

        return query.order_by(desc(SignalModel.timestamp)).limit(limit).all()
