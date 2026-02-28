"""
Unit tests for OrderbookSnapshotRepository.

Covers the condition_id guard: create() must reject snapshots with market_id
in condition_id format (0x...) so FK violations are prevented at the repository layer.
"""

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.data.storage.repositories.market_repository import OrderbookSnapshotRepository


def test_create_rejects_condition_id_market_id():
    """create() raises ValueError when snapshot.market_id looks like condition_id (0x...)."""
    session = MagicMock()
    repo = OrderbookSnapshotRepository(session)

    snapshot = OrderbookSnapshot(
        market_id="0x19da64a3f1b53b26b99bee3bb130d763e92e9f5f78436cb914b40f476665842d",
        outcome_id="outcome-db-id",
        timestamp=datetime.now(timezone.utc),
        best_bid_price=Decimal("0.5"),
        best_bid_size=Decimal("100"),
        best_ask_price=Decimal("0.52"),
        best_ask_size=Decimal("50"),
    )

    with pytest.raises(ValueError) as exc_info:
        repo.create(snapshot)

    assert "condition_id" in str(exc_info.value).lower()
    assert "get_by_condition_id" in str(exc_info.value)
    session.add.assert_not_called()


def test_create_accepts_db_market_id():
    """create() accepts snapshot with non-0x market_id and adds to session."""
    session = MagicMock()
    repo = OrderbookSnapshotRepository(session)

    snapshot = OrderbookSnapshot(
        market_id="12345",
        outcome_id="outcome-db-id",
        timestamp=datetime.now(timezone.utc),
        best_bid_price=Decimal("0.5"),
        best_bid_size=Decimal("100"),
        best_ask_price=Decimal("0.52"),
        best_ask_size=Decimal("50"),
    )

    result = repo.create(snapshot)

    session.add.assert_called_once()
    assert result is not None
