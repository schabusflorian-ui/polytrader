"""Unit tests for OrderbookIngestionService resolver behavior.

When market_id is condition_id (0x...) and resolve_to_db_market_id returns None
(not found or not yet canonicalized), ingest_snapshot returns "error" and does not persist.
"""

from unittest.mock import MagicMock, patch

import pytest

from polytrader.data.ingestion.orderbook_ingestion import OrderbookIngestionService


def test_ingest_snapshot_returns_error_when_resolver_returns_none():
    """When resolve_to_db_market_id returns None (e.g. condition_id not canonicalized), return "error"."""
    database = MagicMock()
    session_ctx = MagicMock()
    session = MagicMock()
    session.__enter__ = MagicMock(return_value=session)
    session.__exit__ = MagicMock(return_value=None)
    database.session.return_value = session_ctx
    session_ctx.__enter__ = MagicMock(return_value=session)
    session_ctx.__exit__ = MagicMock(return_value=None)

    clob_client = MagicMock()
    gamma_client = MagicMock()

    market_repo = MagicMock()
    market_repo.resolve_to_db_market_id.return_value = None
    with patch(
        "polytrader.data.ingestion.orderbook_ingestion.MarketRepository",
        return_value=market_repo,
    ):
        service = OrderbookIngestionService(
            database=database, clob_client=clob_client, gamma_client=gamma_client
        )
        result = service.ingest_snapshot("0xabc123", "token_xyz")
    assert result == "error"
    market_repo.resolve_to_db_market_id.assert_called_once_with("0xabc123")
