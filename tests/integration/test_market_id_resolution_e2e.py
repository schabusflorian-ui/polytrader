"""
End-to-end integration tests for market ID resolution and FK-safe writes.

Exercises: (1) orderbook ingestion with condition_id resolving to numeric before insert,
(2) position sync with broker returning condition_id (0x) resolved to numeric.
Requires PostgreSQL with schema (markets, outcomes, orderbook_snapshots, positions).
"""

import uuid
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import text

from polytrader.core.models_polymarket import Market, OrderbookSnapshot, Outcome
from polytrader.core.models_polymarket import MarketStatus, MarketType
from polytrader.data.ingestion.orderbook_ingestion import OrderbookIngestionService
from polytrader.data.storage import (
    Database,
    MarketRepository,
    OutcomeRepository,
    get_database,
)
from polytrader.execution.polymarket.position_sync import PositionSyncService

from tests.integration.conftest import requires_postgres_compatible_db


pytestmark = requires_postgres_compatible_db


def _schema_has_market_aliases(db: Database) -> bool:
    try:
        with db.session() as session:
            session.execute(text("SELECT 1 FROM market_aliases LIMIT 0"))
        return True
    except Exception:
        return False


def _ensure_market_alias(
    db: Database,
    canonical_market_id: str,
    condition_id: str,
) -> None:
    """Ensure market_aliases exists and has condition_id -> canonical mapping (E2E self-contained)."""
    with db.session() as session:
        # Create table if missing (matches migration 076; FK optional for test DBs)
        session.execute(
            text("""
            CREATE TABLE IF NOT EXISTS market_aliases (
                canonical_market_id VARCHAR(255) NOT NULL,
                alias_id VARCHAR(255) NOT NULL,
                alias_type VARCHAR(32),
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (alias_id)
            )
            """)
        )
        session.execute(
            text("""
            INSERT INTO market_aliases (canonical_market_id, alias_id, alias_type)
            VALUES (:canonical, :alias, 'condition_id')
            ON CONFLICT (alias_id) DO NOTHING
            """),
            {"canonical": canonical_market_id, "alias": condition_id},
        )
        session.commit()


@pytest.fixture
def e2e_market_numeric_id():
    """Numeric market id (Market model requires numeric or alphanumeric without special chars)."""
    import random
    return "99999" + "".join(str(random.randint(0, 9)) for _ in range(6))


@pytest.fixture
def e2e_condition_id():
    return "0xe2e_cond_" + uuid.uuid4().hex


@pytest.mark.integration
def test_orderbook_ingestion_condition_id_resolves_to_numeric_e2e(
    test_database,
    e2e_market_numeric_id,
    e2e_condition_id,
):
    """
    E2E: ingest_snapshot(condition_id, clob_token_id) resolves condition_id to DB market_id,
    writes orderbook_snapshot with numeric market_id (no FK violation).
    """
    clob_token_id = "e2e_clob_" + uuid.uuid4().hex[:8]
    outcome_id = "e2e_out_" + uuid.uuid4().hex[:8]

    with test_database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        market = Market(
            id=e2e_market_numeric_id,
            slug=f"e2e-slug-{uuid.uuid4().hex[:8]}",
            question="E2E orderbook?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
        )
        market_repo.create(market)
        session.flush()  # ensure market row exists before UPDATE and outcome FK
        session.execute(
            text("UPDATE markets SET condition_id = :cid WHERE id = :id"),
            {"cid": e2e_condition_id, "id": e2e_market_numeric_id},
        )
        outcome = Outcome(
            id=outcome_id,
            market_id=e2e_market_numeric_id,
            name="YES",
            price=Decimal("0.5"),
            clob_token_id=clob_token_id,
        )
        outcome_repo.create(outcome)
        session.commit()

    _ensure_market_alias(test_database, e2e_market_numeric_id, e2e_condition_id)

    mock_snapshot = OrderbookSnapshot(
        market_id="will_be_overwritten",
        outcome_id="will_be_overwritten",
        best_bid_price=Decimal("0.48"),
        best_ask_price=Decimal("0.52"),
        midpoint=Decimal("0.50"),
        bids=[{"price": "0.48", "size": "100"}],
        asks=[{"price": "0.52", "size": "100"}],
    )
    mock_clob = MagicMock()
    mock_clob.get_orderbook.return_value = mock_snapshot

    service = OrderbookIngestionService(database=test_database, clob_client=mock_clob)
    result = service.ingest_snapshot(e2e_condition_id, clob_token_id)

    assert result == "ok"
    mock_clob.get_orderbook.assert_called_once_with(e2e_condition_id, clob_token_id)

    with test_database.session() as session:
        row = session.execute(
            text(
                "SELECT market_id, outcome_id FROM orderbook_snapshots "
                "WHERE market_id = :mid AND outcome_id = :oid"
            ),
            {"mid": e2e_market_numeric_id, "oid": outcome_id},
        ).fetchone()
        assert row is not None
        assert row[0] == e2e_market_numeric_id
        assert row[1] == outcome_id

    with test_database.session() as session:
        session.execute(text("DELETE FROM orderbook_snapshots WHERE market_id = :id"), {"id": e2e_market_numeric_id})
        session.execute(text("DELETE FROM outcomes WHERE market_id = :id"), {"id": e2e_market_numeric_id})
        session.execute(text("DELETE FROM markets WHERE id = :id"), {"id": e2e_market_numeric_id})
        session.commit()


@pytest.mark.integration
def test_position_sync_resolves_condition_id_to_numeric_e2e(
    test_database,
    e2e_market_numeric_id,
    e2e_condition_id,
):
    """
    E2E: sync_positions_from_broker with broker returning market_id=condition_id (0x)
    resolves to DB market_id and creates position with numeric market_id (FK satisfied).
    """
    outcome_id = "e2e_pos_out_" + uuid.uuid4().hex[:8]

    with test_database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        market = Market(
            id=e2e_market_numeric_id,
            slug=f"e2e-pos-{uuid.uuid4().hex[:8]}",
            question="E2E position?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
        )
        market_repo.create(market)
        session.flush()  # ensure market row exists before UPDATE and outcome FK
        session.execute(
            text("UPDATE markets SET condition_id = :cid WHERE id = :id"),
            {"cid": e2e_condition_id, "id": e2e_market_numeric_id},
        )
        outcome = Outcome(
            id=outcome_id,
            market_id=e2e_market_numeric_id,
            name="YES",
            price=Decimal("0.5"),
        )
        outcome_repo.create(outcome)
        session.commit()

    _ensure_market_alias(test_database, e2e_market_numeric_id, e2e_condition_id)

    broker_positions = [
        {
            "market_id": e2e_condition_id,
            "outcome_id": outcome_id,
            "quantity": 10,
            "outcome_token_quantity": 10,
            "price": 0.5,
            "current_price": 0.5,
        }
    ]

    service = PositionSyncService(database=test_database)
    with patch.object(service, "_get_positions_with_retry", return_value=broker_positions):
        stats = service.sync_positions_from_broker()

    assert stats.get("created", 0) >= 1 or stats.get("synced", 0) >= 1

    with test_database.session() as session:
        row = session.execute(
            text("SELECT market_id, outcome_id FROM positions WHERE market_id = :mid AND outcome_id = :oid"),
            {"mid": e2e_market_numeric_id, "oid": outcome_id},
        ).fetchone()
        assert row is not None
        assert row[0] == e2e_market_numeric_id
        assert row[1] == outcome_id

    with test_database.session() as session:
        session.execute(text("DELETE FROM positions WHERE market_id = :id"), {"id": e2e_market_numeric_id})
        session.execute(text("DELETE FROM outcomes WHERE market_id = :id"), {"id": e2e_market_numeric_id})
        session.execute(text("DELETE FROM markets WHERE id = :id"), {"id": e2e_market_numeric_id})
        session.commit()
