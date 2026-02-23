"""
Unit tests for MarketDiscoveryService.sync_market upsert behavior (slug/ID reconciliation).

When the same slug exists with a different id, sync_market uses upsert so the existing
row is updated and outcomes are synced with the canonical market id.
"""

from unittest.mock import Mock, MagicMock, patch

import pytest

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.data.ingestion.market_discovery import MarketDiscoveryService


def test_sync_market_calls_upsert_and_uses_canonical_id_for_outcomes():
    """sync_market uses market_repo.upsert(market) and syncs outcomes with db_market.id."""
    mock_db = Mock()
    mock_session = MagicMock()
    mock_db.session.return_value.__enter__ = Mock(return_value=mock_session)
    mock_db.session.return_value.__exit__ = Mock(return_value=None)

    mock_market_repo = Mock()
    mock_outcome_repo = Mock()
    canonical_market = Mock()
    canonical_market.id = "111"

    mock_session.commit = Mock()
    mock_market_repo.upsert.return_value = canonical_market

    mock_gamma = Mock()
    mock_gamma.get_market.return_value = {
        "id": "222",
        "event_id": "111",
        "slug": "recon-slug",
        "question": "Updated?",
        "status": "open",
    }
    mock_gamma.get_market_outcomes.return_value = [
        {"id": "out_1", "name": "YES"},
    ]
    mock_gamma.parse_market.side_effect = lambda data: Market(
        id=data.get("id") or data.get("event_id"),
        slug=data.get("slug"),
        question=data.get("question") or "",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
    )
    mock_gamma.parse_outcome.side_effect = lambda data, market_id: Outcome(
        id=data.get("id", ""),
        market_id=market_id,
        name=data.get("name", ""),
    )

    service = MarketDiscoveryService(database=mock_db, gamma_client=mock_gamma)

    with patch(
        "polytrader.data.ingestion.market_discovery.MarketRepository",
        return_value=mock_market_repo,
    ), patch(
        "polytrader.data.ingestion.market_discovery.OutcomeRepository",
        return_value=mock_outcome_repo,
    ):
        result = service.sync_market("222")

    assert result is True
    mock_market_repo.upsert.assert_called_once()
    call_market = mock_market_repo.upsert.call_args[0][0]
    assert call_market.slug == "recon-slug"
    assert call_market.id == "222"
    mock_gamma.parse_outcome.assert_called()
    for call in mock_gamma.parse_outcome.call_args_list:
        args = call[0]
        assert len(args) >= 2, "parse_outcome(data, market_id)"
        assert args[1] == "111", "Outcomes must be synced with canonical market id 111"