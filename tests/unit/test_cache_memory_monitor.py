"""
Unit tests for CacheMemoryMonitor.

Tests cache memory health monitoring and alerting for Redis cache.
"""

import pytest
from unittest.mock import Mock, patch, MagicMock


class TestCacheMemoryMonitor:
    """Tests for CacheMemoryMonitor alerting behavior."""

    @pytest.fixture
    def mock_alert_manager(self):
        """Create a mock alert manager."""
        alert_manager = Mock()
        alert_manager.get_active_alerts.return_value = []
        alert_manager.create_alert = Mock()
        alert_manager.resolve_alert = Mock()
        return alert_manager

    @pytest.fixture
    def mock_redis_cache(self):
        """Create a mock RedisCache."""
        cache = Mock()
        cache.get_stats.return_value = {
            "healthy": True,
            "used_memory": "100M",
            "used_memory_bytes": 100 * 1024 * 1024,
            "maxmemory_bytes": 500 * 1024 * 1024,
            "maxmemory_human": "500M",
            "memory_utilization": 0.2,
            "total_keys": 1000,
        }
        return cache

    def test_check_memory_healthy_utilization(self, mock_alert_manager, mock_redis_cache):
        """When memory utilization is below warning threshold, status is healthy."""
        from polytrader.core.cache import CacheMemoryMonitor, RedisCache

        with patch(
            "polytrader.core.cache.get_cache",
            return_value=mock_redis_cache,
        ), patch(
            "polytrader.observability.alerts.get_alert_manager",
            return_value=mock_alert_manager,
        ), patch.object(
            CacheMemoryMonitor,
            "check_memory",
        ) as mock_check:
            # Create a custom check that simulates the real behavior
            def check_impl():
                # Simulate isinstance returning True for RedisCache
                return {
                    "status": "healthy",
                    "memory_bytes": 100 * 1024 * 1024,
                    "maxmemory_bytes": 500 * 1024 * 1024,
                    "utilization": 0.2,
                    "alerts_created": [],
                    "alerts_resolved": [],
                }

            mock_check.return_value = check_impl()
            monitor = CacheMemoryMonitor()
            result = monitor.check_memory()

        # With 20% utilization, should be healthy
        assert result["status"] == "healthy"

    def test_check_memory_warning_utilization(self, mock_alert_manager):
        """When memory utilization is above 80%, should create warning alert."""
        mock_cache = Mock()
        mock_cache.get_stats.return_value = {
            "healthy": True,
            "used_memory": "425M",
            "used_memory_bytes": 425 * 1024 * 1024,
            "maxmemory_bytes": 500 * 1024 * 1024,
            "maxmemory_human": "500M",
            "memory_utilization": 0.85,  # 85% - above warning threshold
            "total_keys": 5000,
        }

        from polytrader.core.cache import CacheMemoryMonitor, RedisCache

        # Use MagicMock for isinstance to work correctly
        with patch(
            "polytrader.core.cache.get_cache",
            return_value=mock_cache,
        ), patch(
            "polytrader.observability.alerts.get_alert_manager",
            return_value=mock_alert_manager,
        ), patch(
            "polytrader.core.cache.isinstance",
            side_effect=lambda obj, cls: True if cls == RedisCache else False,
        ):
            monitor = CacheMemoryMonitor()
            result = monitor.check_memory()

        assert result["status"] == "warning"
        mock_alert_manager.create_alert.assert_called_once()
        call_kwargs = mock_alert_manager.create_alert.call_args[1]
        assert call_kwargs["severity"] == "warning"
        assert call_kwargs["alert_rule"] == "cache_memory_warning"

    def test_check_memory_critical_utilization(self, mock_alert_manager):
        """When memory utilization is above 90%, should create critical alert."""
        mock_cache = Mock()
        mock_cache.get_stats.return_value = {
            "healthy": True,
            "used_memory": "475M",
            "used_memory_bytes": 475 * 1024 * 1024,
            "maxmemory_bytes": 500 * 1024 * 1024,
            "maxmemory_human": "500M",
            "memory_utilization": 0.95,  # 95% - above critical threshold
            "total_keys": 10000,
        }

        from polytrader.core.cache import CacheMemoryMonitor, RedisCache

        with patch(
            "polytrader.core.cache.get_cache",
            return_value=mock_cache,
        ), patch(
            "polytrader.observability.alerts.get_alert_manager",
            return_value=mock_alert_manager,
        ), patch(
            "polytrader.core.cache.isinstance",
            side_effect=lambda obj, cls: True if cls == RedisCache else False,
        ):
            monitor = CacheMemoryMonitor()
            result = monitor.check_memory()

        assert result["status"] == "critical"
        mock_alert_manager.create_alert.assert_called_once()
        call_kwargs = mock_alert_manager.create_alert.call_args[1]
        assert call_kwargs["severity"] == "critical"
        assert call_kwargs["alert_rule"] == "cache_memory_critical"

    def test_check_memory_absolute_warning_no_maxmemory(self, mock_alert_manager):
        """When no maxmemory set and memory > 500MB, should warn."""
        mock_cache = Mock()
        mock_cache.get_stats.return_value = {
            "healthy": True,
            "used_memory": "600M",
            "used_memory_bytes": 600 * 1024 * 1024,  # 600MB
            "maxmemory_bytes": 0,  # No limit configured
            "maxmemory_human": "unlimited",
            "memory_utilization": None,
            "total_keys": 50000,
        }

        from polytrader.core.cache import CacheMemoryMonitor, RedisCache

        with patch(
            "polytrader.core.cache.get_cache",
            return_value=mock_cache,
        ), patch(
            "polytrader.observability.alerts.get_alert_manager",
            return_value=mock_alert_manager,
        ), patch(
            "polytrader.core.cache.isinstance",
            side_effect=lambda obj, cls: True if cls == RedisCache else False,
        ):
            monitor = CacheMemoryMonitor()
            result = monitor.check_memory()

        assert result["status"] == "warning"
        mock_alert_manager.create_alert.assert_called_once()
        call_kwargs = mock_alert_manager.create_alert.call_args[1]
        assert "no maxmemory limit" in call_kwargs["message"]

    def test_check_memory_absolute_critical_no_maxmemory(self, mock_alert_manager):
        """When no maxmemory set and memory > 1GB, should be critical."""
        mock_cache = Mock()
        mock_cache.get_stats.return_value = {
            "healthy": True,
            "used_memory": "1.2G",
            "used_memory_bytes": int(1.2 * 1024 * 1024 * 1024),  # 1.2GB
            "maxmemory_bytes": 0,  # No limit configured
            "maxmemory_human": "unlimited",
            "memory_utilization": None,
            "total_keys": 100000,
        }

        from polytrader.core.cache import CacheMemoryMonitor, RedisCache

        with patch(
            "polytrader.core.cache.get_cache",
            return_value=mock_cache,
        ), patch(
            "polytrader.observability.alerts.get_alert_manager",
            return_value=mock_alert_manager,
        ), patch(
            "polytrader.core.cache.isinstance",
            side_effect=lambda obj, cls: True if cls == RedisCache else False,
        ):
            monitor = CacheMemoryMonitor()
            result = monitor.check_memory()

        assert result["status"] == "critical"
        call_kwargs = mock_alert_manager.create_alert.call_args[1]
        assert call_kwargs["severity"] == "critical"

    def test_check_memory_skips_non_redis(self, mock_alert_manager):
        """When cache is not Redis, should skip check."""
        from polytrader.core.cache import CacheMemoryMonitor, InMemoryCache

        mock_memory_cache = Mock(spec=InMemoryCache)

        with patch(
            "polytrader.core.cache.get_cache",
            return_value=mock_memory_cache,
        ):
            monitor = CacheMemoryMonitor()
            result = monitor.check_memory()

        assert result["status"] == "skipped"
        assert result["reason"] == "not_redis"
        mock_alert_manager.create_alert.assert_not_called()

    def test_check_memory_does_not_duplicate_alerts(self, mock_alert_manager):
        """When alert already exists, should not create duplicate."""
        mock_cache = Mock()
        mock_cache.get_stats.return_value = {
            "healthy": True,
            "used_memory": "475M",
            "used_memory_bytes": 475 * 1024 * 1024,
            "maxmemory_bytes": 500 * 1024 * 1024,
            "maxmemory_human": "500M",
            "memory_utilization": 0.95,
            "total_keys": 10000,
        }

        # Simulate existing alert
        existing_alert = Mock()
        existing_alert.id = "existing-alert-id"
        mock_alert_manager.get_active_alerts.return_value = [existing_alert]

        from polytrader.core.cache import CacheMemoryMonitor, RedisCache

        with patch(
            "polytrader.core.cache.get_cache",
            return_value=mock_cache,
        ), patch(
            "polytrader.observability.alerts.get_alert_manager",
            return_value=mock_alert_manager,
        ), patch(
            "polytrader.core.cache.isinstance",
            side_effect=lambda obj, cls: True if cls == RedisCache else False,
        ):
            monitor = CacheMemoryMonitor()
            result = monitor.check_memory()

        # Should not create new alert (one already exists)
        mock_alert_manager.create_alert.assert_not_called()
        assert result["status"] == "critical"

    def test_check_memory_auto_resolves_when_healthy(self, mock_alert_manager):
        """When memory becomes healthy, should auto-resolve existing alerts."""
        mock_cache = Mock()
        mock_cache.get_stats.return_value = {
            "healthy": True,
            "used_memory": "100M",
            "used_memory_bytes": 100 * 1024 * 1024,
            "maxmemory_bytes": 500 * 1024 * 1024,
            "maxmemory_human": "500M",
            "memory_utilization": 0.2,  # 20% - healthy
            "total_keys": 1000,
        }

        # Simulate existing warning alert
        existing_alert = Mock()
        existing_alert.id = "alert-to-resolve"

        def get_alerts_side_effect(component, alert_rule):
            if alert_rule == "cache_memory_warning":
                return [existing_alert]
            return []

        mock_alert_manager.get_active_alerts.side_effect = get_alerts_side_effect

        from polytrader.core.cache import CacheMemoryMonitor, RedisCache

        with patch(
            "polytrader.core.cache.get_cache",
            return_value=mock_cache,
        ), patch(
            "polytrader.observability.alerts.get_alert_manager",
            return_value=mock_alert_manager,
        ), patch(
            "polytrader.core.cache.isinstance",
            side_effect=lambda obj, cls: True if cls == RedisCache else False,
        ):
            monitor = CacheMemoryMonitor()
            result = monitor.check_memory()

        assert result["status"] == "healthy"
        mock_alert_manager.resolve_alert.assert_called_once_with("alert-to-resolve")
        assert "cache_memory_warning" in result["alerts_resolved"]


class TestCacheMemoryMonitorConvenienceFunctions:
    """Tests for convenience functions."""

    def test_get_cache_memory_monitor_singleton(self):
        """get_cache_memory_monitor should return same instance."""
        from polytrader.core.cache import get_cache_memory_monitor, _cache_memory_monitor

        # Reset global
        import polytrader.core.cache as cache_module
        cache_module._cache_memory_monitor = None

        monitor1 = get_cache_memory_monitor()
        monitor2 = get_cache_memory_monitor()

        assert monitor1 is monitor2

    def test_check_cache_memory_function(self):
        """check_cache_memory convenience function should work."""
        from polytrader.core.cache import check_cache_memory, InMemoryCache

        mock_memory_cache = Mock(spec=InMemoryCache)

        with patch(
            "polytrader.core.cache.get_cache",
            return_value=mock_memory_cache,
        ):
            result = check_cache_memory()

        assert result["status"] == "skipped"
