"""
Unit tests for SignalRepository deduplication functionality.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from polytrader.core.models import Signal, SignalDirection
from polytrader.data.storage.repositories.signal_repository import SignalRepository


class MockSettings:
    """Mock settings for testing."""

    def __init__(
        self,
        bucket_minutes: int = 5,
        strength_threshold: float = 0.05,
    ):
        self.signal_dedup_bucket_minutes = bucket_minutes
        self.signal_dedup_strength_threshold = strength_threshold


class TestComputeBucket:
    """Test the _compute_bucket method."""

    def test_bucket_rounds_to_5_minute_boundary(self):
        """Test that timestamps are bucketed to 5-minute boundaries."""
        mock_session = MagicMock()
        settings = MockSettings(bucket_minutes=5)
        repo = SignalRepository(mock_session, settings=settings)

        # Test various timestamps within a 5-minute bucket
        test_cases = [
            (datetime(2026, 2, 19, 10, 0, 0), datetime(2026, 2, 19, 10, 0, 0)),
            (datetime(2026, 2, 19, 10, 1, 30), datetime(2026, 2, 19, 10, 0, 0)),
            (datetime(2026, 2, 19, 10, 4, 59), datetime(2026, 2, 19, 10, 0, 0)),
            (datetime(2026, 2, 19, 10, 5, 0), datetime(2026, 2, 19, 10, 5, 0)),
            (datetime(2026, 2, 19, 10, 7, 30), datetime(2026, 2, 19, 10, 5, 0)),
            (datetime(2026, 2, 19, 10, 59, 59), datetime(2026, 2, 19, 10, 55, 0)),
        ]

        for input_ts, expected_bucket in test_cases:
            result = repo._compute_bucket(input_ts)
            assert result == expected_bucket, f"Input {input_ts} should bucket to {expected_bucket}, got {result}"

    def test_bucket_with_different_bucket_size(self):
        """Test bucketing with different bucket sizes."""
        mock_session = MagicMock()

        # Test 10-minute buckets
        settings = MockSettings(bucket_minutes=10)
        repo = SignalRepository(mock_session, settings=settings)

        assert repo._compute_bucket(datetime(2026, 2, 19, 10, 3, 0)) == datetime(2026, 2, 19, 10, 0, 0)
        assert repo._compute_bucket(datetime(2026, 2, 19, 10, 9, 59)) == datetime(2026, 2, 19, 10, 0, 0)
        assert repo._compute_bucket(datetime(2026, 2, 19, 10, 10, 0)) == datetime(2026, 2, 19, 10, 10, 0)
        assert repo._compute_bucket(datetime(2026, 2, 19, 10, 15, 30)) == datetime(2026, 2, 19, 10, 10, 0)

        # Test 1-minute buckets (no dedup effect)
        settings = MockSettings(bucket_minutes=1)
        repo = SignalRepository(mock_session, settings=settings)

        assert repo._compute_bucket(datetime(2026, 2, 19, 10, 3, 45)) == datetime(2026, 2, 19, 10, 3, 0)
        assert repo._compute_bucket(datetime(2026, 2, 19, 10, 4, 0)) == datetime(2026, 2, 19, 10, 4, 0)

    def test_bucket_clears_seconds_and_microseconds(self):
        """Test that seconds and microseconds are cleared."""
        mock_session = MagicMock()
        settings = MockSettings(bucket_minutes=5)
        repo = SignalRepository(mock_session, settings=settings)

        ts = datetime(2026, 2, 19, 10, 3, 45, 123456)
        bucket = repo._compute_bucket(ts)

        assert bucket.second == 0
        assert bucket.microsecond == 0


class TestCreateOrUpdate:
    """Test the create_or_update method."""

    def _create_signal(
        self,
        market_id: str = "market_123",
        outcome_id: str = "outcome_456",
        source: str = "test_strategy",
        direction: SignalDirection = SignalDirection.LONG,
        strength: float = 0.75,
        timestamp: datetime = None,
    ) -> Signal:
        """Helper to create test signals."""
        return Signal(
            market_id=market_id,
            outcome_id=outcome_id,
            outcome_direction="Yes",
            direction=direction,
            strength=strength,
            timestamp=timestamp or datetime(2026, 2, 19, 10, 3, 0),
            source=source,
            metadata={"test": "data"},
        )

    def test_skip_unchanged_signal(self):
        """Test that unchanged signals are skipped."""
        mock_session = MagicMock()
        settings = MockSettings(bucket_minutes=5, strength_threshold=0.05)
        repo = SignalRepository(mock_session, settings=settings)

        # Create existing signal with same direction, similar strength
        existing = MagicMock()
        existing.direction = 1  # LONG
        existing.strength = Decimal("0.75")

        with patch.object(repo, "_get_current_bucket_signal", return_value=existing):
            signal = self._create_signal(strength=0.76)  # 1% change (< 5% threshold)
            result = repo.create_or_update(signal)

            assert result is None
            mock_session.execute.assert_not_called()

    def test_update_on_strength_change_above_threshold(self):
        """Test that signals with strength change above threshold are updated."""
        mock_session = MagicMock()
        settings = MockSettings(bucket_minutes=5, strength_threshold=0.05)
        repo = SignalRepository(mock_session, settings=settings)

        # Create existing signal
        existing = MagicMock()
        existing.direction = 1  # LONG
        existing.strength = Decimal("0.75")

        with patch.object(repo, "_get_current_bucket_signal") as mock_get:
            # First call returns existing, second call returns the updated signal
            mock_get.side_effect = [existing, MagicMock()]

            signal = self._create_signal(strength=0.85)  # 10% change (> 5% threshold)
            result = repo.create_or_update(signal)

            assert result is not None
            mock_session.execute.assert_called_once()

    def test_update_on_direction_change(self):
        """Test that direction change triggers update."""
        mock_session = MagicMock()
        settings = MockSettings(bucket_minutes=5, strength_threshold=0.05)
        repo = SignalRepository(mock_session, settings=settings)

        # Create existing LONG signal
        existing = MagicMock()
        existing.direction = 1  # LONG
        existing.strength = Decimal("0.75")

        with patch.object(repo, "_get_current_bucket_signal") as mock_get:
            mock_get.side_effect = [existing, MagicMock()]

            # Create SHORT signal with same strength
            signal = self._create_signal(direction=SignalDirection.SHORT, strength=0.75)
            result = repo.create_or_update(signal)

            assert result is not None
            mock_session.execute.assert_called_once()

    def test_create_new_signal_when_no_existing(self):
        """Test that new signals are created when no existing signal in bucket."""
        mock_session = MagicMock()
        settings = MockSettings(bucket_minutes=5, strength_threshold=0.05)
        repo = SignalRepository(mock_session, settings=settings)

        with patch.object(repo, "_get_current_bucket_signal") as mock_get:
            # No existing signal, then return the created one
            mock_get.side_effect = [None, MagicMock()]

            signal = self._create_signal()
            result = repo.create_or_update(signal)

            assert result is not None
            mock_session.execute.assert_called_once()

    def test_threshold_boundary_cases(self):
        """Test strength threshold boundary cases."""
        mock_session = MagicMock()
        settings = MockSettings(bucket_minutes=5, strength_threshold=0.05)
        repo = SignalRepository(mock_session, settings=settings)

        existing = MagicMock()
        existing.direction = 1  # LONG
        existing.strength = Decimal("0.50")

        # Exactly 5% change should NOT trigger update (< threshold)
        with patch.object(repo, "_get_current_bucket_signal", return_value=existing):
            signal = self._create_signal(strength=0.55)  # Exactly 5%
            result = repo.create_or_update(signal)
            assert result is None

        # Just above 5% should trigger update
        mock_session.reset_mock()
        with patch.object(repo, "_get_current_bucket_signal") as mock_get:
            mock_get.side_effect = [existing, MagicMock()]
            signal = self._create_signal(strength=0.551)  # 5.1% change
            result = repo.create_or_update(signal)
            assert result is not None


class TestCreate:
    """Test the legacy create method."""

    def test_create_includes_signal_bucket(self):
        """Test that create method populates signal_bucket."""
        mock_session = MagicMock()
        settings = MockSettings(bucket_minutes=5)
        repo = SignalRepository(mock_session, settings=settings)

        signal = Signal(
            market_id="market_123",
            outcome_id="outcome_456",
            outcome_direction="Yes",
            direction=SignalDirection.LONG,
            strength=0.75,
            timestamp=datetime(2026, 2, 19, 10, 3, 0),
            source="test_strategy",
            metadata={},
        )

        result = repo.create(signal)

        # Verify session.add was called
        mock_session.add.assert_called_once()

        # Get the SignalModel that was added
        signal_model = mock_session.add.call_args[0][0]

        # Verify signal_bucket was set to correct bucket
        expected_bucket = datetime(2026, 2, 19, 10, 0, 0)  # Floored to 5-min
        assert signal_model.signal_bucket == expected_bucket


class TestGetRecent:
    """Test the get_recent method."""

    def test_get_recent_with_source_filter(self):
        """Test that source filter is applied correctly."""
        mock_session = MagicMock()
        mock_query = MagicMock()
        mock_session.query.return_value = mock_query
        mock_query.filter.return_value = mock_query
        mock_query.order_by.return_value = mock_query
        mock_query.limit.return_value = mock_query
        mock_query.all.return_value = []

        settings = MockSettings()
        repo = SignalRepository(mock_session, settings=settings)

        repo.get_recent(source="momentum_strategy", limit=50)

        # Verify filter was called (source filter should be applied)
        assert mock_query.filter.called
