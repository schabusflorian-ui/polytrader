"""
Unit tests for CachedFactorRepository.

Tests cache-aside pattern for factor score lookups including:
- Cache hits and misses
- Batch operations
- Cache warming
- Fallback to database on cache failure
"""

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, MagicMock, patch


class TestCachedFactorRepository:
    """Tests for CachedFactorRepository with mocked cache and DB."""

    @pytest.fixture
    def mock_session(self):
        """Create a mock database session."""
        return Mock()

    @pytest.fixture
    def mock_cache(self):
        """Create a mock Redis cache with get_many/set_many."""
        cache = Mock()
        cache.get = Mock(return_value=None)
        cache.set = Mock()
        cache.get_many = Mock(return_value={})
        cache.set_many = Mock()
        return cache

    @pytest.fixture
    def mock_factor_model(self):
        """Create a mock MarketFactorScoreModel."""
        model = Mock()
        model.market_id = "test_market_1"
        model.score_date = datetime.now(timezone.utc) - timedelta(hours=0.5)
        model.composite_score = 75.0
        model.liquidity_factor = 0.8
        model.momentum_factor = 0.6
        return model

    @pytest.fixture
    def repo(self, mock_session, mock_cache):
        """Create CachedFactorRepository with mocks."""
        with patch(
            "polytrader.data.storage.repositories.cached_factor_repository.is_redis_cache",
            return_value=True,
        ):
            from polytrader.data.storage.repositories.cached_factor_repository import (
                CachedFactorRepository,
            )

            return CachedFactorRepository(
                session=mock_session,
                cache=mock_cache,
                enabled=True,
            )

    def test_single_lookup_cache_hit(self, repo, mock_cache, mock_factor_model):
        """When cache has fresh data, should return it without DB query."""
        # Setup cache hit
        cache_key = "factors:market:test_market_1"
        mock_cache.get.return_value = mock_factor_model

        # Mock the underlying repo to verify it's not called
        repo._repo = Mock()
        repo._repo.get_latest_market_factors = Mock(return_value=None)

        # Execute
        result = repo.get_latest_market_factors("test_market_1")

        # Verify
        assert result == mock_factor_model
        mock_cache.get.assert_called_once_with(cache_key)
        # Should not query DB on cache hit
        repo._repo.get_latest_market_factors.assert_not_called()

    def test_single_lookup_cache_miss(self, repo, mock_cache, mock_factor_model, mock_session):
        """When cache misses, should query DB and backfill cache."""
        # Setup cache miss
        mock_cache.get.return_value = None

        # Mock DB response
        repo._repo = Mock()
        repo._repo.get_latest_market_factors.return_value = mock_factor_model

        # Execute
        result = repo.get_latest_market_factors("test_market_1")

        # Verify DB was queried
        repo._repo.get_latest_market_factors.assert_called_once_with(
            "test_market_1", 2.0
        )
        assert result == mock_factor_model

        # Verify cache was backfilled
        mock_cache.set.assert_called_once()
        call_args = mock_cache.set.call_args
        assert "factors:market:test_market_1" in call_args[0][0]

    def test_batch_lookup_all_cache_hits(self, repo, mock_cache, mock_factor_model):
        """When all items in cache, should not query DB."""
        market_ids = ["market_1", "market_2", "market_3"]

        # Create models for each market
        models = {}
        for mid in market_ids:
            model = Mock()
            model.market_id = mid
            model.score_date = datetime.now(timezone.utc) - timedelta(hours=0.5)
            models[f"factors:market:{mid}"] = model

        mock_cache.get_many.return_value = models

        # Mock DB to verify it's not called
        repo._repo = Mock()
        repo._repo.get_latest_market_factors_batch.return_value = {}

        # Execute
        result = repo.get_latest_market_factors_batch(market_ids)

        # Verify all returned
        assert len(result) == 3

        # Verify DB not called (cache hit)
        repo._repo.get_latest_market_factors_batch.assert_not_called()

    def test_batch_lookup_partial_cache_hits(self, repo, mock_cache, mock_factor_model):
        """When some items in cache, should query DB only for misses."""
        market_ids = ["market_1", "market_2", "market_3"]

        # Only market_1 in cache
        model_1 = Mock()
        model_1.market_id = "market_1"
        model_1.score_date = datetime.now(timezone.utc) - timedelta(hours=0.5)
        mock_cache.get_many.return_value = {"factors:market:market_1": model_1}

        # DB returns missing markets
        model_2 = Mock()
        model_2.market_id = "market_2"
        model_2.score_date = datetime.now(timezone.utc) - timedelta(hours=0.5)
        model_3 = Mock()
        model_3.market_id = "market_3"
        model_3.score_date = datetime.now(timezone.utc) - timedelta(hours=0.5)

        repo._repo = Mock()
        repo._repo.get_latest_market_factors_batch.return_value = {
            "market_2": model_2,
            "market_3": model_3,
        }

        # Execute
        result = repo.get_latest_market_factors_batch(market_ids)

        # Verify all returned
        assert len(result) == 3
        assert "market_1" in result
        assert "market_2" in result
        assert "market_3" in result

        # Verify DB called only for misses
        repo._repo.get_latest_market_factors_batch.assert_called_once()
        call_args = repo._repo.get_latest_market_factors_batch.call_args
        queried_markets = call_args[0][0]
        assert "market_1" not in queried_markets
        assert "market_2" in queried_markets
        assert "market_3" in queried_markets

        # Verify cache backfill
        mock_cache.set_many.assert_called_once()

    def test_batch_lookup_cache_disabled(self, mock_session, mock_factor_model):
        """When caching is disabled, should query DB directly."""
        with patch(
            "polytrader.data.storage.repositories.cached_factor_repository.is_redis_cache",
            return_value=False,
        ):
            from polytrader.data.storage.repositories.cached_factor_repository import (
                CachedFactorRepository,
            )

            repo = CachedFactorRepository(session=mock_session, enabled=False)
            repo._repo = Mock()
            repo._repo.get_latest_market_factors_batch.return_value = {
                "market_1": mock_factor_model
            }

            result = repo.get_latest_market_factors_batch(["market_1"])

            # Should go directly to DB
            repo._repo.get_latest_market_factors_batch.assert_called_once()
            assert len(result) == 1

    def test_warm_cache(self, mock_cache):
        """Test bulk cache warming after Tier 2 completion."""
        from polytrader.analytics.factors.factor_calculator import MarketFactors

        factors_dict = {
            "market_1": MarketFactors(market_id="market_1"),
            "market_2": MarketFactors(market_id="market_2"),
        }

        with patch(
            "polytrader.data.storage.repositories.cached_factor_repository.is_redis_cache",
            return_value=True,
        ), patch(
            "polytrader.data.storage.repositories.cached_factor_repository.get_cache",
            return_value=mock_cache,
        ):
            from polytrader.data.storage.repositories.cached_factor_repository import (
                CachedFactorRepository,
            )

            warmed = CachedFactorRepository.warm_cache(factors_dict, mock_cache)

            assert warmed == 2
            mock_cache.set_many.assert_called_once()
            call_args = mock_cache.set_many.call_args
            cached_items = call_args[0][0]
            assert "factors:market:market_1" in cached_items
            assert "factors:market:market_2" in cached_items

    def test_warm_cache_not_redis(self, mock_session):
        """When not using Redis, cache warming should be skipped."""
        with patch(
            "polytrader.data.storage.repositories.cached_factor_repository.is_redis_cache",
            return_value=False,
        ):
            from polytrader.data.storage.repositories.cached_factor_repository import (
                CachedFactorRepository,
            )

            warmed = CachedFactorRepository.warm_cache({"market_1": Mock()})
            assert warmed == 0

    def test_stale_data_in_cache_triggers_db_query(self, repo, mock_cache):
        """When cached data is stale, should query DB for fresh data."""
        # Setup stale cache entry (older than max_age_hours)
        stale_model = Mock()
        stale_model.market_id = "test_market_1"
        stale_model.score_date = datetime.now(timezone.utc) - timedelta(hours=5)  # 5 hours old
        mock_cache.get.return_value = stale_model

        # Fresh data from DB
        fresh_model = Mock()
        fresh_model.market_id = "test_market_1"
        fresh_model.score_date = datetime.now(timezone.utc) - timedelta(hours=0.5)
        repo._repo = Mock()
        repo._repo.get_latest_market_factors.return_value = fresh_model

        # Execute with 2 hour max age
        result = repo.get_latest_market_factors("test_market_1", max_age_hours=2.0)

        # Should query DB because cache was stale
        repo._repo.get_latest_market_factors.assert_called_once()
        assert result == fresh_model

    def test_cache_error_falls_back_to_db(self, repo, mock_cache, mock_factor_model):
        """When cache fails, should fallback to DB."""
        # Cache throws exception
        mock_cache.get.side_effect = Exception("Redis connection failed")

        # DB returns data
        repo._repo = Mock()
        repo._repo.get_latest_market_factors.return_value = mock_factor_model

        # Execute
        result = repo.get_latest_market_factors("test_market_1")

        # Should still get result from DB
        assert result == mock_factor_model
        repo._repo.get_latest_market_factors.assert_called_once()

    def test_empty_market_ids_returns_empty_dict(self, repo):
        """Empty market_ids list should return empty dict without queries."""
        repo._repo = Mock()

        result = repo.get_latest_market_factors_batch([])

        assert result == {}
        repo._repo.get_latest_market_factors_batch.assert_not_called()


class TestFactorCacheStats:
    """Tests for FactorCacheStats tracking."""

    @pytest.fixture(autouse=True)
    def reset_stats(self):
        """Reset stats before each test."""
        from polytrader.data.storage.repositories.cached_factor_repository import (
            _factor_cache_stats,
        )
        _factor_cache_stats.reset()
        yield
        _factor_cache_stats.reset()

    def test_stats_record_single_hit(self):
        """Test that single cache hit is recorded correctly."""
        from polytrader.data.storage.repositories.cached_factor_repository import (
            _factor_cache_stats,
            get_factor_cache_stats,
        )

        _factor_cache_stats.record_single(hit=True)

        stats = get_factor_cache_stats()
        assert stats["total_requests"] == 1
        assert stats["cache_hits"] == 1
        assert stats["cache_misses"] == 0
        assert stats["db_lookups"] == 0

    def test_stats_record_single_miss_with_db_found(self):
        """Test that single cache miss with DB hit is recorded correctly."""
        from polytrader.data.storage.repositories.cached_factor_repository import (
            _factor_cache_stats,
            get_factor_cache_stats,
        )

        _factor_cache_stats.record_single(hit=False, db_found=True)

        stats = get_factor_cache_stats()
        assert stats["total_requests"] == 1
        assert stats["cache_hits"] == 0
        assert stats["cache_misses"] == 1
        assert stats["db_lookups"] == 1
        assert stats["db_found"] == 1

    def test_stats_record_batch(self):
        """Test that batch lookup stats are recorded correctly."""
        from polytrader.data.storage.repositories.cached_factor_repository import (
            _factor_cache_stats,
            get_factor_cache_stats,
        )

        _factor_cache_stats.record_batch(requested=100, hits=90, db_found=8)

        stats = get_factor_cache_stats()
        assert stats["total_requests"] == 100
        assert stats["cache_hits"] == 90
        assert stats["cache_misses"] == 10
        assert stats["db_lookups"] == 10
        assert stats["db_found"] == 8
        assert stats["hit_rate"] == 0.9

    def test_stats_record_warm(self):
        """Test that cache warming is recorded correctly."""
        from polytrader.data.storage.repositories.cached_factor_repository import (
            _factor_cache_stats,
            get_factor_cache_stats,
        )

        _factor_cache_stats.record_warm(items=68000)

        stats = get_factor_cache_stats()
        assert stats["warm_cache_calls"] == 1
        assert stats["warm_cache_items"] == 68000

    def test_stats_accumulate_across_calls(self):
        """Test that stats accumulate correctly across multiple calls."""
        from polytrader.data.storage.repositories.cached_factor_repository import (
            _factor_cache_stats,
            get_factor_cache_stats,
        )

        _factor_cache_stats.record_batch(requested=50, hits=45, db_found=5)
        _factor_cache_stats.record_batch(requested=50, hits=48, db_found=2)

        stats = get_factor_cache_stats()
        assert stats["total_requests"] == 100
        assert stats["cache_hits"] == 93
        assert stats["cache_misses"] == 7
        assert stats["db_found"] == 7
        assert stats["hit_rate"] == 0.93

    def test_stats_hit_rate_zero_requests(self):
        """Test that hit rate is 0.0 when no requests have been made."""
        from polytrader.data.storage.repositories.cached_factor_repository import (
            get_factor_cache_stats,
        )

        stats = get_factor_cache_stats()
        assert stats["hit_rate"] == 0.0


class TestCachedFactorRepositoryIntegration:
    """Integration-style tests with real cache abstraction (mocked Redis)."""

    def test_cache_key_format(self):
        """Verify cache keys follow expected format."""
        from polytrader.data.storage.repositories.cached_factor_repository import (
            CachedFactorRepository,
        )

        repo = CachedFactorRepository.__new__(CachedFactorRepository)
        key = repo._make_cache_key("0x123abc")

        assert key == "factors:market:0x123abc"

    def test_extract_market_id(self):
        """Verify market ID extraction from cache key."""
        from polytrader.data.storage.repositories.cached_factor_repository import (
            CachedFactorRepository,
        )

        repo = CachedFactorRepository.__new__(CachedFactorRepository)
        market_id = repo._extract_market_id("factors:market:0x123abc")

        assert market_id == "0x123abc"
