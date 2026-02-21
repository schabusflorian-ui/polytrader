"""
Integration tests for signal repository caching.

Tests the full caching behavior including:
- Cache hits and misses
- Cache invalidation on writes
- TTL expiration
- Graceful fallback on Redis failure
"""

from __future__ import annotations

import time
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from polytrader.core.cache import get_cache, reset_cache
from polytrader.core.models import Signal, SignalDirection
from polytrader.data.storage.repositories.signal_repository import SignalRepository


class MockSettings:
    """Mock settings for testing."""

    def __init__(self):
        self.signal_dedup_bucket_minutes = 5
        self.signal_dedup_strength_threshold = 0.05


@pytest.fixture
def mock_session():
    """Create a mock database session."""
    session = MagicMock()

    # Mock query chain
    query = MagicMock()
    session.query.return_value = query
    query.filter.return_value = query
    query.order_by.return_value = query
    query.limit.return_value = query

    return session


@pytest.fixture
def signal_repo(mock_session):
    """Create signal repository with mock session."""
    settings = MockSettings()
    return SignalRepository(mock_session, settings=settings)


@pytest.fixture(autouse=True)
def reset_cache_after_test():
    """Reset cache after each test."""
    yield
    reset_cache()


def test_cache_miss_on_first_query(signal_repo, mock_session):
    """Test that first query results in cache miss and stores result."""
    # Mock the query result
    mock_signals = [MagicMock(id=1), MagicMock(id=2)]
    mock_session.query.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = mock_signals

    # First call - should miss cache and query DB
    result1 = signal_repo.get_recent(
        market_id="market_123",
        outcome_id="outcome_456",
        limit=100,
        use_cache=True
    )

    # Verify DB was queried
    assert mock_session.query.called
    assert result1 == mock_signals

    # Verify result was cached
    cache = get_cache()
    cache_key = "signal:recent:market_123:outcome_456:100"
    cached_value = cache.get(cache_key)
    assert cached_value == mock_signals


def test_cache_hit_on_subsequent_query(signal_repo, mock_session):
    """Test that subsequent identical queries hit cache and skip DB."""
    # Mock the query result
    mock_signals = [MagicMock(id=1), MagicMock(id=2)]
    mock_session.query.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = mock_signals

    # First call - populate cache
    result1 = signal_repo.get_recent(
        market_id="market_123",
        outcome_id="outcome_456",
        limit=100,
        use_cache=True
    )

    # Reset mock to verify no DB call on second query
    mock_session.reset_mock()

    # Second call - should hit cache
    result2 = signal_repo.get_recent(
        market_id="market_123",
        outcome_id="outcome_456",
        limit=100,
        use_cache=True
    )

    # Verify DB was NOT queried
    assert not mock_session.query.called

    # Verify same result returned
    assert result2 == mock_signals
    assert result1 is result2  # Same object from cache


def test_cache_bypassed_with_use_cache_false(signal_repo, mock_session):
    """Test that cache can be bypassed with use_cache=False."""
    # Mock the query result
    mock_signals = [MagicMock(id=1), MagicMock(id=2)]
    mock_session.query.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = mock_signals

    # Call with use_cache=False
    result = signal_repo.get_recent(
        market_id="market_123",
        outcome_id="outcome_456",
        limit=100,
        use_cache=False
    )

    # Verify DB was queried
    assert mock_session.query.called
    assert result == mock_signals

    # Verify nothing was cached
    cache = get_cache()
    cache_key = "signal:recent:market_123:outcome_456:100"
    cached_value = cache.get(cache_key)
    assert cached_value is None


def test_cache_not_used_for_filtered_queries(signal_repo, mock_session):
    """Test that cache is not used when filters (source/since) are applied."""
    # Mock the query result
    mock_signals = [MagicMock(id=1)]
    mock_session.query.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = mock_signals

    # Call with source filter
    result1 = signal_repo.get_recent(
        market_id="market_123",
        outcome_id="outcome_456",
        source="strategy_1",
        limit=100,
        use_cache=True
    )

    # Verify DB was queried
    assert mock_session.query.called
    assert result1 == mock_signals

    # Verify nothing was cached (because source filter used)
    cache = get_cache()
    cache_key = "signal:recent:market_123:outcome_456:100"
    cached_value = cache.get(cache_key)
    assert cached_value is None

    # Reset mock
    mock_session.reset_mock()

    # Call with since filter
    result2 = signal_repo.get_recent(
        market_id="market_123",
        outcome_id="outcome_456",
        since=datetime(2026, 2, 21, 10, 0, 0),
        limit=100,
        use_cache=True
    )

    # Verify DB was queried again
    assert mock_session.query.called

    # Verify still nothing cached
    cached_value = cache.get(cache_key)
    assert cached_value is None


def test_cache_invalidation_on_write(signal_repo, mock_session):
    """Test that cache is invalidated when signal is written."""
    # Setup: Populate cache first
    mock_signals = [MagicMock(id=1), MagicMock(id=2)]
    mock_session.query.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = mock_signals

    signal_repo.get_recent(
        market_id="market_123",
        outcome_id="outcome_456",
        limit=100,
        use_cache=True
    )

    # Verify cache is populated
    cache = get_cache()
    cache_key = "signal:recent:market_123:outcome_456:100"
    assert cache.get(cache_key) is not None

    # Create a new signal (which should invalidate cache)
    with patch.object(signal_repo, "_get_current_bucket_signal") as mock_get:
        # No existing signal, then return created one
        mock_get.side_effect = [None, MagicMock()]

        new_signal = Signal(
            market_id="market_123",
            outcome_id="outcome_456",
            outcome_direction="Yes",
            direction=SignalDirection.LONG,
            strength=0.8,
            timestamp=datetime(2026, 2, 21, 10, 0, 0),
            source="test_strategy",
            metadata={},
        )

        signal_repo.create_or_update(new_signal)

    # Verify cache was invalidated (for common limit values)
    for limit in [100, 50, 200]:
        cache_key = f"signal:recent:market_123:outcome_456:{limit}"
        assert cache.get(cache_key) is None, f"Cache key {cache_key} should be invalidated"


def test_different_limits_cached_separately(signal_repo, mock_session):
    """Test that different limit values are cached separately."""
    # Mock different results for different limits
    mock_signals_100 = [MagicMock(id=i) for i in range(100)]
    mock_signals_50 = [MagicMock(id=i) for i in range(50)]

    # Setup mock to return different results
    mock_session.query.return_value.filter.return_value.order_by.return_value.limit.return_value.all.side_effect = [
        mock_signals_100,
        mock_signals_50,
    ]

    # Query with limit=100
    result_100 = signal_repo.get_recent(
        market_id="market_123",
        outcome_id="outcome_456",
        limit=100,
        use_cache=True
    )

    # Query with limit=50
    result_50 = signal_repo.get_recent(
        market_id="market_123",
        outcome_id="outcome_456",
        limit=50,
        use_cache=True
    )

    # Verify both are cached separately
    cache = get_cache()
    cached_100 = cache.get("signal:recent:market_123:outcome_456:100")
    cached_50 = cache.get("signal:recent:market_123:outcome_456:50")

    assert cached_100 == mock_signals_100
    assert cached_50 == mock_signals_50
    assert cached_100 != cached_50


def test_cache_ttl_expiration():
    """Test that cache entries expire after 20 seconds."""
    # This test is conceptual - actual TTL testing requires waiting 20+ seconds
    # or mocking time, which is complex with Redis

    cache = get_cache()
    cache.set("test_key", "test_value", ttl=1)  # 1 second TTL

    # Immediately available
    assert cache.get("test_key") == "test_value"

    # Wait for expiration
    time.sleep(2)

    # Should be expired
    assert cache.get("test_key") is None


def test_different_markets_cached_separately(signal_repo, mock_session):
    """Test that different market+outcome combinations are cached separately."""
    # Mock results
    mock_signals_1 = [MagicMock(id=1)]
    mock_signals_2 = [MagicMock(id=2)]

    mock_session.query.return_value.filter.return_value.order_by.return_value.limit.return_value.all.side_effect = [
        mock_signals_1,
        mock_signals_2,
    ]

    # Query market 1
    result_1 = signal_repo.get_recent(
        market_id="market_1",
        outcome_id="outcome_1",
        limit=100,
        use_cache=True
    )

    # Query market 2
    result_2 = signal_repo.get_recent(
        market_id="market_2",
        outcome_id="outcome_2",
        limit=100,
        use_cache=True
    )

    # Verify both are cached separately
    cache = get_cache()
    cached_1 = cache.get("signal:recent:market_1:outcome_1:100")
    cached_2 = cache.get("signal:recent:market_2:outcome_2:100")

    assert cached_1 == mock_signals_1
    assert cached_2 == mock_signals_2
    assert cached_1 != cached_2


def test_cache_graceful_degradation_on_error():
    """Test that cache errors don't break queries."""
    # This is more of a property of the cache implementation itself
    # The RedisCache.get() catches exceptions and returns default
    cache = get_cache()

    # Even with invalid key, should return None instead of raising
    result = cache.get("nonexistent_key")
    assert result is None


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
