"""
Smoke integration tests for the execution package.

Exercises PaperExecutionService with a real database so execution code gets
non-zero coverage when the test suite runs with PostgreSQL. Marked with
requires_postgres_compatible_db so it is skipped when only SQLite is available.
"""

from __future__ import annotations

from decimal import Decimal
from datetime import datetime, timezone, timedelta
from sqlalchemy import text

import pytest

from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome, OrderbookSnapshot
from polytrader.core.types import OrderSide, OrderStatus, OrderType
from polytrader.core.account_service import AccountService
from polytrader.execution.polymarket.paper_execution import PaperExecutionService
from polytrader.data.storage import MarketRepository, OutcomeRepository
from polytrader.data.storage.repositories import PositionRepository

from tests.integration.conftest import requires_postgres_compatible_db


pytestmark = [requires_postgres_compatible_db, pytest.mark.integration]

EXEC_SMOKE_MARKET_ID = "999999002"
EXEC_SMOKE_OUTCOME_YES = "exec_smoke_yes"


def _create_market_and_outcome(db):
    """Create market and outcome in DB so order FK is satisfied."""
    with db.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        market = Market(
            id=EXEC_SMOKE_MARKET_ID,
            slug="exec-smoke-1",
            question="Execution smoke test?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            liquidity=Decimal("50000"),
            volume_24h=Decimal("10000"),
        )
        market_repo.create(market)
        session.flush()
        outcome = Outcome(
            id=EXEC_SMOKE_OUTCOME_YES,
            market_id=EXEC_SMOKE_MARKET_ID,
            name="Yes",
            price=Decimal("0.5"),
        )
        outcome_repo.create(outcome)
        session.commit()


def _teardown_market_and_outcome(db):
    """Remove test market and outcome."""
    try:
        with db.session() as session:
            session.execute(text("DELETE FROM positions WHERE market_id = :id"), {"id": EXEC_SMOKE_MARKET_ID})
            session.execute(text("DELETE FROM trades WHERE order_id = :oid"), {"oid": "exec_smoke_order_1"})
            session.execute(text("DELETE FROM orders WHERE id = :id"), {"id": "exec_smoke_order_1"})
            session.execute(text("DELETE FROM outcomes WHERE market_id = :id"), {"id": EXEC_SMOKE_MARKET_ID})
            session.execute(text("DELETE FROM markets WHERE id = :id"), {"id": EXEC_SMOKE_MARKET_ID})
            session.commit()
    except Exception:
        pass


@pytest.fixture
def execution_smoke_account(test_database):
    """Ensure default account and market/outcome exist for execution smoke tests."""
    svc = AccountService(database=test_database)
    svc.initialize_account("default", Decimal("10000.00"))
    _create_market_and_outcome(test_database)
    yield test_database
    _teardown_market_and_outcome(test_database)


def test_paper_execution_execute_order_smoke(execution_smoke_account):
    """Execute one paper order so execution package (paper_execution, repos) is exercised."""
    db = execution_smoke_account
    market = Market(
        id=EXEC_SMOKE_MARKET_ID,
        slug="exec-smoke-1",
        question="Execution smoke test?",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        liquidity=Decimal("50000"),
        volume_24h=Decimal("10000"),
    )
    # Orderbook with asks so paper execution passes liquidity check
    orderbook = OrderbookSnapshot(
        market_id=market.id,
        outcome_id=EXEC_SMOKE_OUTCOME_YES,
        timestamp=datetime.now(timezone.utc),
        best_bid_price=Decimal("0.48"),
        best_ask_price=Decimal("0.52"),
        midpoint=Decimal("0.50"),
        spread_bps=400,
        asks=[{"price": "0.52", "size": 500}],
        bids=[{"price": "0.48", "size": 500}],
    )
    order = Order(
        id="exec_smoke_order_1",
        market_id=market.id,
        outcome_id=EXEC_SMOKE_OUTCOME_YES,
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("50"),
        status=OrderStatus.PENDING,
    )

    service = PaperExecutionService(database=db)
    result = service.execute_order(order, market, orderbook)

    assert result.status == OrderStatus.FILLED
    assert result.filled_quantity == Decimal("50")

    with db.session() as session:
        position = PositionRepository(session).get(market_id=market.id, outcome_id=EXEC_SMOKE_OUTCOME_YES)
        assert position is not None
        assert position.quantity == Decimal("50")
