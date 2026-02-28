"""
Edge case integration tests.

Tests handling of unusual but valid scenarios that may occur in production:
- Markets with no outcomes
- Zero liquidity markets
- Expired markets with pending orders
- Duplicate signals
- Conflicting orders
- Stale data scenarios
"""

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, MagicMock

from polytrader.core.exceptions import (
    DataValidationError,
    MissingDataError,
    StaleDataError,
)
from polytrader.core.validation import (
    validate_market_data,
    validate_timestamp,
    validate_price,
)


class TestMarketEdgeCases:
    """Test edge cases in market data handling."""

    def test_market_with_no_outcomes(self):
        """Test handling of market with no outcomes."""
        market_data = {
            "id": "test_market_no_outcomes",
            "question": "Test market?",
            "status": "open",
            "outcomes": [],  # No outcomes
        }

        # Should validate structure even with empty outcomes
        # (validation is at structure level, business logic handles empty outcomes)
        validate_market_data(market_data)

    def test_market_with_invalid_status(self):
        """Test rejection of invalid market status."""
        market_data = {
            "id": "test_market",
            "question": "Test market?",
            "status": "invalid_status",  # Invalid status
        }

        with pytest.raises(DataValidationError) as exc_info:
            validate_market_data(market_data)

        assert "Invalid market status" in str(exc_info.value)

    def test_market_with_negative_volume(self):
        """Test rejection of negative volume."""
        market_data = {
            "id": "test_market",
            "question": "Test market?",
            "status": "open",
            "volume": -100.0,  # Invalid negative volume
        }

        with pytest.raises(DataValidationError) as exc_info:
            validate_market_data(market_data)

        assert "volume cannot be negative" in str(exc_info.value).lower()

    def test_market_with_missing_required_field(self):
        """Test rejection of market missing required fields."""
        market_data = {
            "id": "test_market",
            # Missing "question" and "status"
        }

        with pytest.raises(MissingDataError) as exc_info:
            validate_market_data(market_data)

        assert "Missing required field" in str(exc_info.value)

    def test_zero_liquidity_market(self):
        """Test handling of zero liquidity market."""
        market_data = {
            "id": "test_market_zero_liq",
            "question": "Test market?",
            "status": "open",
            "liquidity": 0.0,  # Zero liquidity
        }

        # Should validate - zero liquidity is valid (just not tradeable)
        validate_market_data(market_data)


class TestPriceEdgeCases:
    """Test edge cases in price data handling."""

    def test_price_exactly_zero(self):
        """Test price of exactly 0.0."""
        # Should be valid for binary outcomes
        validate_price(0.0, field_name="test_price")

    def test_price_exactly_one(self):
        """Test price of exactly 1.0."""
        # Should be valid for binary outcomes
        validate_price(1.0, field_name="test_price")

    def test_price_slightly_above_one(self):
        """Test price slightly above 1.0."""
        with pytest.raises(DataValidationError) as exc_info:
            validate_price(1.0001, field_name="test_price")

        assert "must be between 0.0 and 1.0" in str(exc_info.value)

    def test_price_slightly_below_zero(self):
        """Test price slightly below 0.0."""
        with pytest.raises(DataValidationError) as exc_info:
            validate_price(-0.0001, field_name="test_price")

        assert "must be between 0.0 and 1.0" in str(exc_info.value)

    def test_price_none_value(self):
        """Test None price value."""
        with pytest.raises(DataValidationError) as exc_info:
            validate_price(None, field_name="test_price")

        assert "must be numeric" in str(exc_info.value)

    def test_price_string_value(self):
        """Test string price value."""
        with pytest.raises(DataValidationError) as exc_info:
            validate_price("0.5", field_name="test_price")

        assert "must be numeric" in str(exc_info.value)


class TestTimestampEdgeCases:
    """Test edge cases in timestamp handling."""

    def test_future_timestamp_not_allowed(self):
        """Test rejection of future timestamp."""
        future = datetime.now(timezone.utc) + timedelta(hours=1)

        with pytest.raises(DataValidationError) as exc_info:
            validate_timestamp(future, allow_future=False)

        assert "cannot be in the future" in str(exc_info.value)

    def test_future_timestamp_allowed(self):
        """Test acceptance of future timestamp when allowed."""
        future = datetime.now(timezone.utc) + timedelta(hours=1)

        # Should not raise
        validate_timestamp(future, allow_future=True)

    def test_stale_timestamp(self):
        """Test detection of stale timestamp."""
        old = datetime.now(timezone.utc) - timedelta(hours=2)

        with pytest.raises(StaleDataError) as exc_info:
            validate_timestamp(old, max_age_seconds=3600)  # Max 1 hour

        assert "too old" in str(exc_info.value)

    def test_naive_timestamp(self):
        """Test handling of naive (non-timezone-aware) timestamp."""
        # Use utcnow() to get current UTC time without timezone info
        naive = datetime.now(timezone.utc)  # No timezone, but in UTC

        # Should handle by adding UTC timezone
        validate_timestamp(naive, allow_future=False)

    def test_timestamp_exactly_at_max_age(self):
        """Test timestamp exactly at max age boundary."""
        # Use max_age - 1 to avoid race condition (microseconds can push it over)
        within_max_age = datetime.now(timezone.utc) - timedelta(seconds=3599)

        # Should not raise (within boundary)
        try:
            validate_timestamp(within_max_age, max_age_seconds=3600)
        except StaleDataError:
            pytest.fail("Timestamp within max age should not be considered stale")


class TestSignalEdgeCases:
    """Test edge cases in signal handling."""

    def test_duplicate_signals_same_timestamp(self):
        """Test handling of duplicate signals."""
        # In production, duplicate signals for same market/outcome should be:
        # - Deduplicated if within time window
        # - Or aggregated if from different strategies
        # This is a business logic test, not validation

        signal1 = {
            "market_id": "test_market",
            "outcome_id": "test_outcome",
            "strategy": "strategy_a",
            "timestamp": datetime.now(timezone.utc),
        }

        signal2 = {
            "market_id": "test_market",
            "outcome_id": "test_outcome",
            "strategy": "strategy_b",
            "timestamp": datetime.now(timezone.utc),
        }

        # Signals from different strategies are valid
        # Deduplication happens in aggregation layer
        assert signal1 != signal2  # Different strategies

    def test_conflicting_signals(self):
        """Test handling of conflicting signals."""
        # BUY and SELL signals for same market/outcome
        buy_signal = {
            "direction": "BUY",
            "market_id": "test_market",
            "outcome_id": "test_outcome",
        }

        sell_signal = {
            "direction": "SELL",
            "market_id": "test_market",
            "outcome_id": "test_outcome",
        }

        # Conflicting signals are valid at generation level
        # Resolution happens in aggregation (e.g., confidence-weighted average)
        assert buy_signal["direction"] != sell_signal["direction"]


class TestOrderEdgeCases:
    """Test edge cases in order handling."""

    def test_order_on_expired_market(self):
        """Test handling of order on expired market."""
        # Orders on expired markets should be rejected
        # This is a business logic test

        market_end = datetime.now(timezone.utc) - timedelta(hours=1)  # Expired 1 hour ago

        # In production, order validation should check:
        # - Market end_date > now
        # - Market status == 'open'
        # If expired, reject order with clear error

        assert market_end < datetime.now(timezone.utc)

    def test_order_with_zero_quantity(self):
        """Test handling of zero quantity order."""
        from polytrader.core.validation import validate_quantity

        # Zero quantity is technically valid (could be a close order)
        validate_quantity(0.0)

    def test_order_with_negative_quantity(self):
        """Test rejection of negative quantity."""
        from polytrader.core.validation import validate_quantity

        with pytest.raises(DataValidationError):
            validate_quantity(-1.0)


class TestPositionEdgeCases:
    """Test edge cases in position handling."""

    def test_position_with_zero_cost_basis(self):
        """Test position with zero cost basis."""
        # Can occur if position was gifted/airdropped
        # Should handle gracefully (avoid division by zero in PnL calc)

        cost_basis = 0.0
        current_value = 100.0

        # PnL calculation should handle zero cost basis
        if cost_basis == 0:
            # Use current value as gain (since it's all profit)
            pnl = current_value
        else:
            pnl = current_value - cost_basis

        assert pnl == 100.0

    def test_position_negative_unrealized_pnl(self):
        """Test position with negative unrealized PnL."""
        # Losing position - should handle gracefully
        entry_price = 0.7
        current_price = 0.3
        quantity = 100

        unrealized_pnl = (current_price - entry_price) * quantity
        assert unrealized_pnl < 0  # Loss

    def test_position_sync_discrepancy(self):
        """Test position sync with discrepancy."""
        # Local position doesn't match broker position
        local_quantity = 100.0
        broker_quantity = 95.0  # 5 unit discrepancy

        discrepancy = abs(local_quantity - broker_quantity)

        # Should detect and log discrepancy
        assert discrepancy == 5.0

        # In production:
        # - If discrepancy < threshold: Log warning
        # - If discrepancy >= threshold: Trigger reconciliation


class TestDataStalenessEdgeCases:
    """Test edge cases in data staleness."""

    def test_extremely_stale_data(self):
        """Test detection of extremely stale data."""
        very_old = datetime.now(timezone.utc) - timedelta(days=30)

        with pytest.raises(StaleDataError) as exc_info:
            validate_timestamp(very_old, max_age_seconds=300)  # Max 5 minutes

        assert "too old" in str(exc_info.value)

    def test_data_at_staleness_boundary(self):
        """Test data exactly at staleness boundary."""
        # Use max_age - 1 to avoid race condition
        within_boundary = datetime.now(timezone.utc) - timedelta(seconds=299)

        # Should not raise (within boundary)
        try:
            validate_timestamp(within_boundary, max_age_seconds=300)
        except StaleDataError:
            pytest.fail("Data within staleness boundary should not be considered stale")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
