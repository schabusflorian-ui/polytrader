"""
Unit tests for CorrelationMonitorService.

Tests the background monitor's batch price loading and correlation
computation path (bypasses DB correlation cache).
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import numpy as np
import pytest

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.correlation_monitor import (
    CorrelationMonitorService,
)


def _make_market(market_id: str, question: str = "Test?", category: str = "politics") -> Market:
    """Helper to create a Market object for testing."""
    return Market(
        id=market_id,
        slug=f"test-{market_id}",
        question=question,
        category=category,
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        volume_total=Decimal("10000"),
        volume_24h=Decimal("1000"),
        liquidity=Decimal("5000"),
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )


def _make_trending_prices(
    base: datetime, n: int = 50, start: float = 0.5, noise_seed: int = 42
) -> list[tuple[datetime, Decimal]]:
    """Generate a price series with trend + noise for testing.

    Uses a random walk with drift so log-returns have variance (required
    for meaningful Pearson correlation).
    """
    rng = np.random.RandomState(noise_seed)
    returns = 0.01 + rng.randn(n) * 0.02  # positive drift + noise
    prices = np.cumprod(1 + returns) * start
    return [
        (base + timedelta(hours=i), Decimal(str(round(float(prices[i]), 6))))
        for i in range(n)
    ]


def _setup_monitor_with_mocks(config, markets, prices):
    """Create a monitor with mocked DB and market fetching."""
    mock_db = MagicMock()
    monitor = CorrelationMonitorService(config, database=mock_db)

    # Mock _get_active_markets as async
    monitor._get_active_markets = AsyncMock(return_value=markets)

    # Mock OHLCVBarRepository via the database session context manager
    mock_repo = MagicMock()
    mock_repo.get_recent_prices_for_markets.return_value = prices

    mock_session = MagicMock()
    mock_db.session.return_value.__enter__ = Mock(return_value=mock_session)
    mock_db.session.return_value.__exit__ = Mock(return_value=False)

    return monitor, mock_db, mock_repo, mock_session


class TestCorrelationMonitorUpdate:
    """Test the monitor's _update_correlations method."""

    @pytest.mark.asyncio
    async def test_update_uses_batch_price_loading(self):
        """Verify that _update_correlations batch-loads prices in one query."""
        config = KellyConfig()
        config.correlation_min_observations = 5

        markets = [_make_market("m1"), _make_market("m2"), _make_market("m3")]
        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        prices = {
            "m1": _make_trending_prices(base, noise_seed=10),
            "m2": _make_trending_prices(base, noise_seed=20),
            "m3": _make_trending_prices(base, start=0.3, noise_seed=30),
        }

        monitor, mock_db, mock_repo, mock_session = _setup_monitor_with_mocks(config, markets, prices)

        with patch(
            "polytrader.data.storage.OHLCVBarRepository",
            return_value=mock_repo,
        ):
            await monitor._update_correlations()

        # Verify batch loading was called with ALL market IDs
        mock_repo.get_recent_prices_for_markets.assert_called_once()
        call_kwargs = mock_repo.get_recent_prices_for_markets.call_args
        market_ids_arg = call_kwargs.kwargs.get("market_ids", [])
        assert set(market_ids_arg) == {"m1", "m2", "m3"}

    @pytest.mark.asyncio
    async def test_update_produces_nonzero_correlations(self):
        """Verify that correlated markets produce non-zero off-diagonal values."""
        config = KellyConfig()
        config.correlation_min_observations = 5

        markets = [_make_market("m1"), _make_market("m2")]
        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        n = 50
        rng = np.random.RandomState(42)

        # Both series share a common noise driver => correlated
        common_noise = rng.randn(n) * 0.02
        m1_prices = np.cumprod(1 + common_noise + rng.randn(n) * 0.005) * 0.5
        m2_prices = np.cumprod(1 + common_noise * 0.8 + rng.randn(n) * 0.005) * 0.3

        prices = {
            "m1": [(base + timedelta(hours=i), Decimal(str(round(float(m1_prices[i]), 6)))) for i in range(n)],
            "m2": [(base + timedelta(hours=i), Decimal(str(round(float(m2_prices[i]), 6)))) for i in range(n)],
        }

        monitor, mock_db, mock_repo, mock_session = _setup_monitor_with_mocks(config, markets, prices)

        with patch(
            "polytrader.data.storage.OHLCVBarRepository",
            return_value=mock_repo,
        ):
            await monitor._update_correlations()

        cached = monitor.get_cached_correlations()
        assert cached is not None
        assert cached.matrix.shape == (2, 2)
        assert cached.matrix[0, 1] > 0.5, f"Expected positive correlation, got {cached.matrix[0, 1]}"

    @pytest.mark.asyncio
    async def test_update_skips_markets_without_price_data(self):
        """Markets without OHLCV data should be excluded from the matrix."""
        config = KellyConfig()
        config.correlation_min_observations = 5

        markets = [_make_market("m1"), _make_market("m2"), _make_market("m3")]
        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        # Only m1 and m2 have price data; m3 is empty
        prices = {
            "m1": _make_trending_prices(base, noise_seed=10),
            "m2": _make_trending_prices(base, noise_seed=20),
            "m3": [],
        }

        monitor, mock_db, mock_repo, mock_session = _setup_monitor_with_mocks(config, markets, prices)

        with patch(
            "polytrader.data.storage.OHLCVBarRepository",
            return_value=mock_repo,
        ):
            await monitor._update_correlations()

        cached = monitor.get_cached_correlations()
        assert cached is not None
        # Should only include m1 and m2 (m3 excluded for no data)
        assert len(cached.bet_ids) == 2
        assert "m3" not in cached.bet_ids

    @pytest.mark.asyncio
    async def test_update_handles_fewer_than_two_markets(self):
        """Should gracefully handle less than 2 active markets."""
        config = KellyConfig()
        mock_db = MagicMock()
        monitor = CorrelationMonitorService(config, database=mock_db)
        monitor._get_active_markets = AsyncMock(return_value=[_make_market("m1")])

        await monitor._update_correlations()

        # Cache should not be populated
        assert monitor.get_cached_correlations() is None

    @pytest.mark.asyncio
    async def test_update_handles_insufficient_price_data(self):
        """Should not crash when no markets have sufficient price data."""
        config = KellyConfig()

        markets = [_make_market("m1"), _make_market("m2")]
        # All markets have empty price data
        prices = {"m1": [], "m2": []}

        monitor, mock_db, mock_repo, mock_session = _setup_monitor_with_mocks(config, markets, prices)

        with patch(
            "polytrader.data.storage.OHLCVBarRepository",
            return_value=mock_repo,
        ):
            await monitor._update_correlations()

        # Cache should not be populated (insufficient data)
        assert monitor.get_cached_correlations() is None

    @pytest.mark.asyncio
    async def test_update_sets_last_update_time(self):
        """After a successful update, last_update should be set."""
        config = KellyConfig()
        config.correlation_min_observations = 5

        markets = [_make_market("m1"), _make_market("m2")]
        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        prices = {
            "m1": _make_trending_prices(base, noise_seed=10),
            "m2": _make_trending_prices(base, noise_seed=20),
        }

        monitor, mock_db, mock_repo, mock_session = _setup_monitor_with_mocks(config, markets, prices)

        assert monitor.get_last_update_time() is None

        with patch(
            "polytrader.data.storage.OHLCVBarRepository",
            return_value=mock_repo,
        ):
            await monitor._update_correlations()

        assert monitor.get_last_update_time() is not None


class TestCorrelationMonitorCache:
    """Test the monitor's caching behavior."""

    def test_cache_stale_when_never_updated(self):
        """Cache should be stale when never updated."""
        config = KellyConfig()
        monitor = CorrelationMonitorService(config)
        assert monitor.is_cache_stale() is True

    def test_cache_fresh_after_update(self):
        """Cache should not be stale right after update."""
        config = KellyConfig()
        config.correlation_cache_ttl_seconds = 3600
        monitor = CorrelationMonitorService(config)

        # Simulate an update
        monitor._last_update = datetime.now(timezone.utc)

        assert monitor.is_cache_stale() is False

    def test_cache_stale_after_ttl(self):
        """Cache should be stale after TTL expires."""
        config = KellyConfig()
        config.correlation_cache_ttl_seconds = 3600  # 1 hour
        monitor = CorrelationMonitorService(config)

        # Simulate an update 3 hours ago (stale threshold = 2 * TTL = 2 hours)
        monitor._last_update = datetime.now(timezone.utc) - timedelta(hours=3)

        assert monitor.is_cache_stale() is True

    def test_get_cached_correlations_returns_none_initially(self):
        """Should return None before first update."""
        config = KellyConfig()
        monitor = CorrelationMonitorService(config)
        assert monitor.get_cached_correlations() is None

    def test_get_last_update_time_returns_none_initially(self):
        """Should return None before first update."""
        config = KellyConfig()
        monitor = CorrelationMonitorService(config)
        assert monitor.get_last_update_time() is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
