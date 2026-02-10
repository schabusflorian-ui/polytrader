"""
Unit tests for price freshness validation.

Tests that position valuations reject stale prices and log appropriate warnings.
"""

import pytest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from polytrader.core.exceptions import DataError
from polytrader.execution.polymarket.price_freshness import (
    PriceFreshnessValidator,
    PRICE_FRESHNESS_WARNING_SECONDS,
    PRICE_FRESHNESS_ERROR_SECONDS,
    PRICE_FRESHNESS_CRITICAL_SECONDS,
)


class TestPriceFreshnessValidator:
    """Test price freshness validation."""

    def test_fresh_price(self):
        """Test that fresh prices pass validation."""
        validator = PriceFreshnessValidator()
        now = datetime.now(timezone.utc)

        # Price updated 1 minute ago
        updated_at = now - timedelta(seconds=60)

        is_fresh, age_seconds = validator.validate_price_timestamp(
            updated_at=updated_at,
            context="test:123",
            raise_on_stale=False,
        )

        assert is_fresh is True
        assert age_seconds == pytest.approx(60, abs=2)  # Allow 2 second tolerance

    def test_aging_price_warning(self):
        """Test that aging prices trigger warning but pass validation."""
        validator = PriceFreshnessValidator()
        now = datetime.now(timezone.utc)

        # Price updated 6 minutes ago (past warning threshold)
        updated_at = now - timedelta(seconds=360)

        is_fresh, age_seconds = validator.validate_price_timestamp(
            updated_at=updated_at,
            context="test:123",
            raise_on_stale=False,
        )

        assert is_fresh is True  # Still fresh, just warning
        assert age_seconds == pytest.approx(360, abs=2)

    def test_stale_price_error(self):
        """Test that stale prices fail validation."""
        validator = PriceFreshnessValidator()
        now = datetime.now(timezone.utc)

        # Price updated 20 minutes ago (past error threshold)
        updated_at = now - timedelta(seconds=1200)

        is_fresh, age_seconds = validator.validate_price_timestamp(
            updated_at=updated_at,
            context="test:123",
            raise_on_stale=False,
        )

        assert is_fresh is False
        assert age_seconds == pytest.approx(1200, abs=2)

    def test_critically_stale_price(self):
        """Test that critically stale prices fail validation."""
        validator = PriceFreshnessValidator()
        now = datetime.now(timezone.utc)

        # Price updated 2 hours ago (past critical threshold)
        updated_at = now - timedelta(seconds=7200)

        is_fresh, age_seconds = validator.validate_price_timestamp(
            updated_at=updated_at,
            context="test:123",
            raise_on_stale=False,
        )

        assert is_fresh is False
        assert age_seconds == pytest.approx(7200, abs=2)

    def test_raise_on_stale(self):
        """Test that raise_on_stale=True raises exception for stale prices."""
        validator = PriceFreshnessValidator()
        now = datetime.now(timezone.utc)

        # Price updated 20 minutes ago (past error threshold)
        updated_at = now - timedelta(seconds=1200)

        with pytest.raises(DataError, match="Price stale"):
            validator.validate_price_timestamp(
                updated_at=updated_at,
                context="test:123",
                raise_on_stale=True,
            )

    def test_missing_timestamp(self):
        """Test that missing timestamp fails validation."""
        validator = PriceFreshnessValidator()

        is_fresh, age_seconds = validator.validate_price_timestamp(
            updated_at=None,
            context="test:123",
            raise_on_stale=False,
        )

        assert is_fresh is False
        assert age_seconds is None

    def test_missing_timestamp_raises(self):
        """Test that missing timestamp raises when raise_on_stale=True."""
        validator = PriceFreshnessValidator()

        with pytest.raises(DataError, match="Price timestamp missing"):
            validator.validate_price_timestamp(
                updated_at=None,
                context="test:123",
                raise_on_stale=True,
            )

    def test_naive_timestamp_converted(self):
        """Test that naive timestamps are converted to UTC."""
        validator = PriceFreshnessValidator()
        now_utc = datetime.now(timezone.utc)

        # Naive timestamp (no timezone)
        naive_timestamp = datetime(
            now_utc.year, now_utc.month, now_utc.day,
            now_utc.hour, now_utc.minute, now_utc.second
        )

        is_fresh, age_seconds = validator.validate_price_timestamp(
            updated_at=naive_timestamp,
            context="test:123",
            raise_on_stale=False,
        )

        # Should work (assumes UTC)
        assert age_seconds is not None
        assert age_seconds < 60  # Should be very recent

    def test_custom_thresholds(self):
        """Test validator with custom thresholds."""
        # Very strict validator: 10s warning, 30s error, 60s critical
        validator = PriceFreshnessValidator(
            warning_seconds=10,
            error_seconds=30,
            critical_seconds=60,
        )
        now = datetime.now(timezone.utc)

        # Price 40 seconds old should fail with strict thresholds
        updated_at = now - timedelta(seconds=40)

        is_fresh, age_seconds = validator.validate_price_timestamp(
            updated_at=updated_at,
            context="test:123",
            raise_on_stale=False,
        )

        assert is_fresh is False  # Past 30s error threshold
        assert age_seconds == pytest.approx(40, abs=2)

    def test_validate_outcome_price_missing_price(self):
        """Test outcome validation with missing price."""
        validator = PriceFreshnessValidator()
        now = datetime.now(timezone.utc)

        is_fresh = validator.validate_outcome_price(
            outcome_id="outcome123",
            outcome_price=None,
            outcome_updated_at=now,
            raise_on_stale=False,
        )

        assert is_fresh is False

    def test_validate_outcome_price_stale(self):
        """Test outcome validation with stale price."""
        validator = PriceFreshnessValidator()
        now = datetime.now(timezone.utc)

        is_fresh = validator.validate_outcome_price(
            outcome_id="outcome123",
            outcome_price=Decimal("0.55"),
            outcome_updated_at=now - timedelta(seconds=1200),  # 20 minutes old
            raise_on_stale=False,
        )

        assert is_fresh is False

    def test_validate_outcome_price_fresh(self):
        """Test outcome validation with fresh price."""
        validator = PriceFreshnessValidator()
        now = datetime.now(timezone.utc)

        is_fresh = validator.validate_outcome_price(
            outcome_id="outcome123",
            outcome_price=Decimal("0.55"),
            outcome_updated_at=now - timedelta(seconds=60),  # 1 minute old
            raise_on_stale=False,
        )

        assert is_fresh is True

    def test_validate_position_price_missing_price(self):
        """Test position validation with missing price."""
        validator = PriceFreshnessValidator()
        now = datetime.now(timezone.utc)

        is_fresh = validator.validate_position_price(
            position_id=123,
            position_current_price=None,
            position_updated_at=now,
            raise_on_stale=False,
        )

        assert is_fresh is False

    def test_validate_position_price_stale(self):
        """Test position validation with stale price."""
        validator = PriceFreshnessValidator()
        now = datetime.now(timezone.utc)

        is_fresh = validator.validate_position_price(
            position_id=123,
            position_current_price=Decimal("0.55"),
            position_updated_at=now - timedelta(seconds=1200),  # 20 minutes old
            raise_on_stale=False,
        )

        assert is_fresh is False

    def test_validate_position_price_fresh(self):
        """Test position validation with fresh price."""
        validator = PriceFreshnessValidator()
        now = datetime.now(timezone.utc)

        is_fresh = validator.validate_position_price(
            position_id=123,
            position_current_price=Decimal("0.55"),
            position_updated_at=now - timedelta(seconds=60),  # 1 minute old
            raise_on_stale=False,
        )

        assert is_fresh is True

    def test_boundary_conditions(self):
        """Test validation at exact threshold boundaries."""
        validator = PriceFreshnessValidator(
            warning_seconds=300,
            error_seconds=900,
            critical_seconds=3600,
        )
        now = datetime.now(timezone.utc)

        # Exactly at warning threshold (should be fresh)
        updated_at = now - timedelta(seconds=300)
        is_fresh, _ = validator.validate_price_timestamp(updated_at, "test", False)
        assert is_fresh is True

        # Just past warning threshold
        updated_at = now - timedelta(seconds=301)
        is_fresh, _ = validator.validate_price_timestamp(updated_at, "test", False)
        assert is_fresh is True  # Still fresh, just warning

        # Exactly at error threshold (should be stale - conservative approach)
        updated_at = now - timedelta(seconds=900)
        is_fresh, _ = validator.validate_price_timestamp(updated_at, "test", False)
        assert is_fresh is False  # At or past threshold = stale for safety

        # Just past error threshold
        updated_at = now - timedelta(seconds=901)
        is_fresh, _ = validator.validate_price_timestamp(updated_at, "test", False)
        assert is_fresh is False  # Past threshold, definitely stale
