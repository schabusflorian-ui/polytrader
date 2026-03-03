"""
Price freshness validation.

Validates that market prices and position valuations use recent data.
Stale prices can lead to incorrect P&L calculations and poor trading decisions.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.exceptions import DataError
from polytrader.core.logging import get_logger, sampled_error, sampled_warning

logger = get_logger(__name__)

# Price freshness thresholds
PRICE_FRESHNESS_WARNING_SECONDS = 300  # 5 minutes
PRICE_FRESHNESS_ERROR_SECONDS = 900  # 15 minutes
PRICE_FRESHNESS_CRITICAL_SECONDS = 3600  # 1 hour


class PriceFreshnessValidator:
    """Validates price data freshness for position valuation."""

    def __init__(
        self,
        warning_seconds: int = PRICE_FRESHNESS_WARNING_SECONDS,
        error_seconds: int = PRICE_FRESHNESS_ERROR_SECONDS,
        critical_seconds: int = PRICE_FRESHNESS_CRITICAL_SECONDS,
    ) -> None:
        """Initialize price freshness validator.

        Args:
            warning_seconds: Log warning if price older than this (default: 5 minutes).
            error_seconds: Raise error if price older than this (default: 15 minutes).
            critical_seconds: Critical threshold for alerts (default: 1 hour).
        """
        self.warning_seconds = warning_seconds
        self.error_seconds = error_seconds
        self.critical_seconds = critical_seconds

    def validate_price_timestamp(
        self,
        updated_at: Optional[datetime],
        context: str,
        raise_on_stale: bool = False,
    ) -> tuple[bool, Optional[float]]:
        """Validate a price timestamp is fresh enough.

        Args:
            updated_at: Timestamp when price was last updated (UTC).
            context: Context string for logging (e.g., "outcome:123", "position:456").
            raise_on_stale: If True, raise DataError when price is too stale.

        Returns:
            Tuple of (is_fresh, age_seconds). is_fresh is True if within error threshold.
            age_seconds is None if updated_at is None.

        Raises:
            DataError: If price is too stale and raise_on_stale=True.
        """
        if updated_at is None:
            logger.error(
                "price_timestamp_missing",
                context=context,
                message="Price updated_at timestamp is None",
            )
            if raise_on_stale:
                raise DataError(f"Price timestamp missing for {context}")
            return False, None

        # Ensure timezone-aware
        if updated_at.tzinfo is None:
            # Assume UTC for naive timestamps
            updated_at = updated_at.replace(tzinfo=timezone.utc)
            logger.warning(
                "price_timestamp_naive",
                context=context,
                message="Price timestamp was naive, assumed UTC",
            )

        now = datetime.now(timezone.utc)
        age_seconds = (now - updated_at).total_seconds()

        # Check freshness thresholds
        if age_seconds > self.critical_seconds:
            sampled_error(
                logger,
                "price_critically_stale",
                context=context,
                age_seconds=age_seconds,
                age_minutes=age_seconds / 60,
                critical_threshold_seconds=self.critical_seconds,
                updated_at=updated_at.isoformat(),
            )
            if raise_on_stale:
                raise DataError(
                    f"Price critically stale for {context}: "
                    f"{age_seconds/60:.1f} minutes old (threshold: {self.critical_seconds/60:.1f} minutes)"
                )
            return False, age_seconds

        elif age_seconds > self.error_seconds:
            sampled_error(
                logger,
                "price_stale",
                context=context,
                age_seconds=age_seconds,
                age_minutes=age_seconds / 60,
                error_threshold_seconds=self.error_seconds,
                updated_at=updated_at.isoformat(),
            )
            if raise_on_stale:
                raise DataError(
                    f"Price stale for {context}: "
                    f"{age_seconds/60:.1f} minutes old (threshold: {self.error_seconds/60:.1f} minutes)"
                )
            return False, age_seconds

        elif age_seconds > self.warning_seconds:
            sampled_warning(
                logger,
                "price_aging",
                context=context,
                age_seconds=age_seconds,
                age_minutes=age_seconds / 60,
                warning_threshold_seconds=self.warning_seconds,
                updated_at=updated_at.isoformat(),
            )
            return True, age_seconds

        else:
            logger.debug(
                "price_fresh",
                context=context,
                age_seconds=age_seconds,
                updated_at=updated_at.isoformat(),
            )
            return True, age_seconds

    def validate_outcome_price(
        self,
        outcome_id: str,
        outcome_price: Optional[Decimal],
        outcome_updated_at: Optional[datetime],
        raise_on_stale: bool = False,
    ) -> bool:
        """Validate outcome price freshness.

        Args:
            outcome_id: Outcome identifier.
            outcome_price: Outcome price value.
            outcome_updated_at: Timestamp when outcome was last updated.
            raise_on_stale: If True, raise DataError when price is too stale.

        Returns:
            True if price is fresh, False if stale or missing.

        Raises:
            DataError: If price is too stale and raise_on_stale=True.
        """
        context = f"outcome:{outcome_id}"

        if outcome_price is None:
            logger.warning(
                "outcome_price_missing",
                outcome_id=outcome_id,
                message="Outcome price is None",
            )
            if raise_on_stale:
                raise DataError(f"Outcome price missing for {outcome_id}")
            return False

        is_fresh, age_seconds = self.validate_price_timestamp(
            outcome_updated_at, context, raise_on_stale
        )

        return is_fresh

    def validate_position_price(
        self,
        position_id: int,
        position_current_price: Optional[Decimal],
        position_updated_at: Optional[datetime],
        raise_on_stale: bool = False,
    ) -> bool:
        """Validate position price freshness.

        Args:
            position_id: Position identifier.
            position_current_price: Position current price value.
            position_updated_at: Timestamp when position was last updated.
            raise_on_stale: If True, raise DataError when price is too stale.

        Returns:
            True if price is fresh, False if stale or missing.

        Raises:
            DataError: If price is too stale and raise_on_stale=True.
        """
        context = f"position:{position_id}"

        if position_current_price is None:
            logger.warning(
                "position_price_missing",
                position_id=position_id,
                message="Position current_price is None",
            )
            if raise_on_stale:
                raise DataError(f"Position price missing for {position_id}")
            return False

        is_fresh, age_seconds = self.validate_price_timestamp(
            position_updated_at, context, raise_on_stale
        )

        return is_fresh
