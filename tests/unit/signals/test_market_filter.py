"""
Unit tests for MarketFilter.

Tests hex-id handling: when alias points to non-existent canonical row, skip market
and do not raise ValidationError (signal_generation_failed).
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from polytrader.signals.polymarket.market_filter import MarketFilter


def test_filter_markets_skips_hex_id_when_canonical_row_missing():
    """When db_market has hex id and alias points to non-existent canonical id, skip market and do not raise."""
    hex_id = "0xabc123def456"
    canonical_id = "999"

    mock_db_market = MagicMock()
    mock_db_market.id = hex_id
    mock_db_market.slug = "test-slug"
    mock_db_market.question = "Test?"
    mock_db_market.status = "open"
    mock_db_market.volume_24h = 10000
    mock_db_market.liquidity = 20000
    mock_db_market.category = "politics"
    mock_db_market.end_date = None
    mock_db_market.start_date = None
    mock_db_market.resolution_date = None
    mock_db_market.condition_id = None
    mock_db_market.market_type = "binary"
    mock_db_market.volume_total = 50000
    mock_db_market.resolved_outcome_id = None
    mock_db_market.description = None

    mock_session = MagicMock()
    mock_execute = MagicMock()
    mock_execute.__enter__ = MagicMock(return_value=MagicMock(scalar=MagicMock(return_value=canonical_id)))
    mock_execute.__exit__ = MagicMock(return_value=False)
    mock_session.execute.return_value = mock_execute.return_value
    mock_result = MagicMock()
    mock_result.scalar.return_value = canonical_id
    mock_session.execute.return_value = mock_result

    mock_repo = MagicMock()
    mock_repo.list_open.return_value = [mock_db_market]
    mock_repo.get.return_value = None  # canonical row not found

    mock_database = MagicMock()
    mock_context = MagicMock()
    mock_context.__enter__ = MagicMock(return_value=mock_session)
    mock_context.__exit__ = MagicMock(return_value=False)
    mock_database.session.return_value = mock_context

    filter_service = MarketFilter(database=mock_database, use_efficiency_filter=False)

    with patch("polytrader.signals.polymarket.market_filter.MarketRepository", return_value=mock_repo):
        result = filter_service.filter_markets(limit=10)

    # Market skipped (hex id, canonical_id set but canonical_row None) -> not in result, no ValidationError
    assert result == []
    mock_repo.get.assert_called_once_with(canonical_id)
