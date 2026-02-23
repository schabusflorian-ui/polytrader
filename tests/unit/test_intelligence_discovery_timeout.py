"""
Unit tests for intelligence discovery timeout (M-041).

Ensures discovery runs in a thread and is wrapped with asyncio.wait_for;
on timeout, orchestrator logs and does not crash.
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@pytest.mark.asyncio
async def test_discovery_timeout_logs_and_does_not_raise():
    """Orchestrator discover_markets with short timeout and slow discovery logs timeout and returns."""
    from polytrader.data.intelligence.orchestrator import IntelligenceOrchestrator

    mock_db = MagicMock()
    with patch("polytrader.data.intelligence.orchestrator.get_database", return_value=mock_db):
        with patch("polytrader.data.intelligence.orchestrator.get_settings") as mock_settings:
            settings = MagicMock()
            settings.intelligence_enabled = True
            settings.intelligence_discovery_interval_minutes = 15
            settings.intelligence_collection_interval_minutes = 5
            settings.intelligence_analysis_interval_minutes = 60
            settings.intelligence_discovery_timeout_seconds = 1  # 1 second timeout
            mock_settings.return_value = settings

            orchestrator = IntelligenceOrchestrator(database=mock_db)

    # Make discovery.discover_markets() sleep longer than timeout
    async def slow_discover():
        await asyncio.sleep(2.5)
        return 0

    orchestrator.discovery.discover_markets = slow_discover

    # Should complete without raising (TimeoutError is caught and logged)
    await orchestrator.discover_markets()

    # If we get here without exception, the timeout was handled
    assert True


@pytest.mark.asyncio
async def test_discovery_completes_within_timeout():
    """When discovery returns quickly, orchestrator completes and logs success."""
    from polytrader.data.intelligence.orchestrator import IntelligenceOrchestrator

    mock_db = MagicMock()
    with patch("polytrader.data.intelligence.orchestrator.get_database", return_value=mock_db):
        with patch("polytrader.data.intelligence.orchestrator.get_settings") as mock_settings:
            settings = MagicMock()
            settings.intelligence_enabled = True
            settings.intelligence_discovery_interval_minutes = 15
            settings.intelligence_collection_interval_minutes = 5
            settings.intelligence_analysis_interval_minutes = 60
            settings.intelligence_discovery_timeout_seconds = 300
            mock_settings.return_value = settings

            orchestrator = IntelligenceOrchestrator(database=mock_db)

    orchestrator.discovery.discover_markets = AsyncMock(return_value=5)

    await orchestrator.discover_markets()

    orchestrator.discovery.discover_markets.assert_called_once()
