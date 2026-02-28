"""
Unit tests for alert delivery service.

Tests:
- Alert delivery configuration
- Rate limiting
- Deduplication
- Channel routing
- Slack message formatting
- Email message formatting
"""

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from polytrader.data.storage.models import AlertModel
from polytrader.monitoring.alert_delivery import (
    AlertDeliveryConfig,
    AlertDeliveryService,
)


@pytest.fixture
def mock_database():
    """Mock database."""
    return MagicMock()


@pytest.fixture
def alert_delivery_config():
    """Alert delivery configuration for testing."""
    return AlertDeliveryConfig(
        slack_enabled=True,
        slack_webhook_url="https://hooks.slack.com/services/TEST/WEBHOOK",
        email_enabled=True,
        email_provider="sendgrid",
        email_api_key="TEST_API_KEY",
        email_to=["test@example.com"],
        pagerduty_enabled=False,
        max_alerts_per_minute=5,
        deduplication_window_seconds=300,
    )


@pytest.fixture
def alert_delivery_service(mock_database, alert_delivery_config):
    """Alert delivery service instance."""
    return AlertDeliveryService(
        database=mock_database,
        config=alert_delivery_config,
    )


@pytest.fixture
def sample_alert():
    """Sample alert for testing."""
    return AlertModel(
        id=1,
        severity="critical",
        title="Test Alert",
        message="This is a test alert message",
        strategy_name="test_strategy",
        component="test_component",
        alert_rule="test_rule",
        created_at=datetime.now(timezone.utc),
        resolved=False,
        acknowledged=False,
    )


def test_alert_delivery_config_defaults():
    """Test alert delivery config defaults."""
    config = AlertDeliveryConfig()

    assert config.slack_enabled is False
    assert config.email_enabled is False
    assert config.pagerduty_enabled is False
    assert config.max_alerts_per_minute == 10
    assert config.deduplication_window_seconds == 300


def test_alert_delivery_initialization(mock_database, alert_delivery_config):
    """Test alert delivery service initialization."""
    service = AlertDeliveryService(
        database=mock_database,
        config=alert_delivery_config,
    )

    assert service.database == mock_database
    assert service.config == alert_delivery_config
    assert service._alert_timestamps == []
    assert service._deduplication_cache == {}


def test_rate_limiting(alert_delivery_service):
    """Test rate limiting functionality."""
    # Should allow first 5 alerts
    for i in range(5):
        assert alert_delivery_service._check_rate_limit() is True

    # Should block 6th alert (limit is 5/minute)
    assert alert_delivery_service._check_rate_limit() is False


def test_deduplication(alert_delivery_service, sample_alert):
    """Test alert deduplication."""
    # First alert should not be duplicate
    assert alert_delivery_service._is_duplicate(sample_alert) is False

    # Same alert should be duplicate
    assert alert_delivery_service._is_duplicate(sample_alert) is True

    # Different alert (different title) should not be duplicate
    different_alert = AlertModel(
        id=2,
        severity="critical",
        title="Different Alert",
        message="Different message",
        strategy_name="test_strategy",
        component="test_component",
        created_at=datetime.now(timezone.utc),
        resolved=False,
        acknowledged=False,
    )
    assert alert_delivery_service._is_duplicate(different_alert) is False


def test_channel_routing_critical(alert_delivery_service):
    """Test channel routing for critical alerts."""
    channels = alert_delivery_service._get_target_channels("critical")

    assert "slack" in channels
    assert "email" in channels


def test_channel_routing_warning(alert_delivery_service):
    """Test channel routing for warning alerts."""
    channels = alert_delivery_service._get_target_channels("warning")

    assert "slack" in channels
    assert "email" not in channels


def test_channel_routing_info(alert_delivery_service):
    """Test channel routing for info alerts."""
    channels = alert_delivery_service._get_target_channels("info")

    # Info alerts go nowhere by default
    assert len(channels) == 0


@pytest.mark.asyncio
async def test_deliver_to_slack_success(alert_delivery_service, sample_alert):
    """Test successful Slack delivery."""
    mock_response = AsyncMock()
    mock_response.status = 200

    with patch("aiohttp.ClientSession.post") as mock_post:
        mock_post.return_value.__aenter__.return_value = mock_response

        result = await alert_delivery_service._deliver_to_slack(sample_alert)

        assert result is True
        assert mock_post.called


@pytest.mark.asyncio
async def test_deliver_to_slack_failure(alert_delivery_service, sample_alert):
    """Test failed Slack delivery."""
    mock_response = AsyncMock()
    mock_response.status = 400
    mock_response.text = AsyncMock(return_value="Bad request")

    with patch("aiohttp.ClientSession.post") as mock_post:
        mock_post.return_value.__aenter__.return_value = mock_response

        result = await alert_delivery_service._deliver_to_slack(sample_alert)

        assert result is False


@pytest.mark.asyncio
async def test_deliver_to_email_sendgrid_success(alert_delivery_service, sample_alert):
    """Test successful SendGrid email delivery."""
    mock_response = AsyncMock()
    mock_response.status = 202

    with patch("aiohttp.ClientSession.post") as mock_post:
        mock_post.return_value.__aenter__.return_value = mock_response

        result = await alert_delivery_service._deliver_via_sendgrid(
            subject="Test Alert",
            html_content="<p>Test</p>",
        )

        assert result is True
        assert mock_post.called


@pytest.mark.asyncio
async def test_deliver_alert_rate_limited(alert_delivery_service, sample_alert):
    """Test alert delivery when rate limited."""
    # Fill rate limit
    for _ in range(5):
        alert_delivery_service._check_rate_limit()

    # Next delivery should be blocked
    result = await alert_delivery_service.deliver_alert(sample_alert)

    assert result == {}
    assert alert_delivery_service._stats["rate_limited"] == 1


@pytest.mark.asyncio
async def test_deliver_alert_deduplicated(alert_delivery_service, sample_alert):
    """Test alert delivery when deduplicated."""
    # First delivery
    with patch.object(alert_delivery_service, "_deliver_to_slack", return_value=True):
        with patch.object(alert_delivery_service, "_deliver_to_email", return_value=True):
            await alert_delivery_service.deliver_alert(sample_alert)

    # Second delivery should be deduplicated
    result = await alert_delivery_service.deliver_alert(sample_alert)

    assert result == {}
    assert alert_delivery_service._stats["deduplicated"] == 1


def test_delivery_stats(alert_delivery_service):
    """Test delivery statistics tracking."""
    stats = alert_delivery_service.get_stats()

    assert isinstance(stats, dict)
    assert stats.get("delivered", 0) == 0
    assert stats.get("rate_limited", 0) == 0
    assert stats.get("deduplicated", 0) == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
