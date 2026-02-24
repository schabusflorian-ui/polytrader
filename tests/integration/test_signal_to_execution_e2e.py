"""
End-to-end test for signal generation → execution validator → order creation flow.

Tests the critical path:
1. Market + orderbook data in DB
2. TradePlanner.plan_trades() generates signals
3. ExecutionValidator validates against orderbook
4. Orders created for valid signals
5. Orders rejected for invalid signals

This test provides regression coverage for the trading loop core logic.
"""

import pytest
from decimal import Decimal
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock, patch

from polytrader.core.models_polymarket import Market, Outcome, OrderbookSnapshot
from polytrader.signals.polymarket.trade_planner import TradePlanner
from polytrader.data.storage import (
    Database,
    MarketRepository,
    OutcomeRepository,
)
from polytrader.data.storage.repositories.market_repository import OrderbookSnapshotRepository
from sqlalchemy import text

from tests.integration.conftest import requires_postgres_compatible_db


pytestmark = requires_postgres_compatible_db


@pytest.fixture
def e2e_database():
    """Use existing database for E2E testing.

    Uses the configured database (same as other integration tests).
    Cleans up test data before and after tests.
    """
    from polytrader.data.storage import get_database

    db = get_database()

    # Cleanup test data from previous runs (delete in FK dependency order)
    try:
        with db.session() as session:
            # Delete in order: snapshots -> outcomes -> markets
            session.execute(text("DELETE FROM orderbook_snapshots WHERE market_id LIKE '900%'"))
            session.commit()
            session.execute(text("DELETE FROM outcomes WHERE market_id LIKE '900%'"))
            session.commit()
            session.execute(text("DELETE FROM markets WHERE id LIKE '900%'"))
            session.commit()
    except Exception as e:
        # Ignore cleanup errors (e.g., if tables don't exist)
        import logging
        logging.warning(f"E2E test cleanup failed: {e}")

    yield db

    # Cleanup test data after test (delete in FK dependency order)
    try:
        with db.session() as session:
            session.execute(text("DELETE FROM orderbook_snapshots WHERE market_id LIKE '900%'"))
            session.commit()
            session.execute(text("DELETE FROM outcomes WHERE market_id LIKE '900%'"))
            session.commit()
            session.execute(text("DELETE FROM markets WHERE id LIKE '900%'"))
            session.commit()
    except Exception:
        pass


def _create_market_with_orderbook(
    session,
    market_id: str,
    question: str,
    best_bid: Decimal,
    best_ask: Decimal,
    spread_pct: float,
    liquidity_depth: int = 1000,
) -> tuple[Market, Outcome]:
    """Create market, outcome, and orderbook snapshot for testing.

    Args:
        session: DB session
        market_id: Numeric market ID
        question: Market question
        best_bid: Best bid price (e.g., 0.45)
        best_ask: Best ask price (e.g., 0.55)
        spread_pct: Spread percentage for validation
        liquidity_depth: Total liquidity available

    Returns:
        (Market, Outcome) tuple
    """
    market_repo = MarketRepository(session)
    outcome_repo = OutcomeRepository(session)
    snapshot_repo = OrderbookSnapshotRepository(session)

    # Create market
    market = Market(
        id=market_id,
        question=question,
        slug=f"{market_id.replace('_', '-')}-test",
        description="E2E test market",
        end_date_iso=(datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
        image="",
        icon="",
        active=True,
        archived=False,
        new=False,
        featured=False,
        liquidity=Decimal(str(liquidity_depth)),
        volume=Decimal("10000"),
        volume_24h=Decimal("1000"),
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    market_repo.create(market)
    session.commit()

    # Create YES outcome
    outcome = Outcome(
        id=f"{market_id}_yes",
        market_id=market_id,
        name="YES",
        price=Decimal(str((best_bid + best_ask) / 2)),  # Mid price
        clob_token_id=f"token_{market_id}_yes",
    )
    outcome_repo.create(outcome)
    session.commit()

    # Create orderbook snapshot
    snapshot = OrderbookSnapshot(
        market_id=market_id,
        outcome_id=outcome.id,
        timestamp=datetime.now(timezone.utc),
        best_bid_price=best_bid,
        best_bid_size=Decimal("100"),
        best_ask_price=best_ask,
        best_ask_size=Decimal("100"),
        midpoint=(best_bid + best_ask) / 2,
        spread=best_ask - best_bid,
        bid_depth=Decimal(str(liquidity_depth / 2)),
        ask_depth=Decimal(str(liquidity_depth / 2)),
        total_depth=Decimal(str(liquidity_depth)),
        imbalance_ratio=1.0,  # Balanced
    )
    snapshot_repo.create(snapshot)
    session.commit()

    return market, outcome


@pytest.mark.integration
@pytest.mark.asyncio
async def test_e2e_signal_accepted_creates_order(e2e_database):
    """
    E2E test: Valid signal with good orderbook → order created.

    Flow:
    1. Create market with tight spread, good liquidity
    2. Mock signal generator to return strong signal
    3. Run TradePlanner.plan_trades()
    4. Verify ExecutionValidator accepts
    5. Verify order is created
    """
    with e2e_database.session() as session:
        # Setup: Create market with good orderbook
        market, outcome = _create_market_with_orderbook(
            session,
            market_id="9000001",
            question="Will test pass?",
            best_bid=Decimal("0.48"),
            best_ask=Decimal("0.52"),
            spread_pct=8.0,  # Under 10% default threshold
            liquidity_depth=5000,
        )
        session.commit()

    # Mock signal generator to return strong signal
    with patch("polytrader.signals.polymarket.trade_planner.SignalEngine") as mock_signal_engine_class:
        mock_signal_engine = MagicMock()
        mock_signal = MagicMock()
        mock_signal.market_id = "9000001"
        mock_signal.outcome_id = f"9000001_yes"
        mock_signal.direction = "BUY"
        mock_signal.strength = 0.8
        mock_signal.edge = 5.0  # 5% edge
        mock_signal.confidence = 0.85
        mock_signal.strategy_name = "test_strategy"

        mock_signal_engine.generate.return_value = [mock_signal]
        mock_signal_engine_class.return_value = mock_signal_engine

        # Create TradePlanner
        planner = TradePlanner(database=e2e_database, use_new_framework=True)

        # Execute: Plan trades
        orders = await planner.plan_trades(
            account_equity=Decimal("10000"),
            max_trades=5,
            min_signal_strength=0.5,
        )

    # Verify: Order was created
    assert len(orders) > 0, "Expected at least one order to be created"

    order = orders[0]
    assert order.market_id == "9000001"
    assert order.outcome_id == f"9000001_yes"
    assert order.direction == "BUY"
    assert order.quantity > 0
    assert order.price > 0


@pytest.mark.integration
@pytest.mark.asyncio
async def test_e2e_signal_rejected_spread_too_wide(e2e_database):
    """
    E2E test: Signal with wide spread → ExecutionValidator rejects.

    Flow:
    1. Create market with wide spread (>10%)
    2. Mock signal generator to return strong signal
    3. Run TradePlanner.plan_trades()
    4. Verify ExecutionValidator rejects (no orders)
    """
    with e2e_database.session() as session:
        # Setup: Create market with wide spread
        market, outcome = _create_market_with_orderbook(
            session,
            market_id="9000002",
            question="Will this be rejected?",
            best_bid=Decimal("0.40"),
            best_ask=Decimal("0.60"),
            spread_pct=50.0,  # Way over 10% threshold
            liquidity_depth=5000,
        )
        session.commit()

    # Mock signal generator
    with patch("polytrader.signals.polymarket.trade_planner.SignalEngine") as mock_signal_engine_class:
        mock_signal_engine = MagicMock()
        mock_signal = MagicMock()
        mock_signal.market_id = "9000002"
        mock_signal.outcome_id = f"9000002_yes"
        mock_signal.direction = "BUY"
        mock_signal.strength = 0.9  # Strong signal
        mock_signal.edge = 8.0
        mock_signal.confidence = 0.9
        mock_signal.strategy_name = "test_strategy"

        mock_signal_engine.generate.return_value = [mock_signal]
        mock_signal_engine_class.return_value = mock_signal_engine

        # Create TradePlanner
        planner = TradePlanner(database=e2e_database, use_new_framework=True)

        # Execute: Plan trades
        orders = await planner.plan_trades(
            account_equity=Decimal("10000"),
            max_trades=5,
            min_signal_strength=0.5,
        )

    # Verify: No orders created (rejected by ExecutionValidator)
    assert len(orders) == 0, "Expected no orders due to wide spread rejection"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_e2e_signal_rejected_price_too_extreme(e2e_database):
    """
    E2E test: Signal with extreme price → ExecutionValidator rejects.

    Flow:
    1. Create market with price > 0.97 (max_execution_price)
    2. Mock signal generator to return strong signal
    3. Run TradePlanner.plan_trades()
    4. Verify ExecutionValidator rejects (no orders)
    """
    with e2e_database.session() as session:
        # Setup: Create market with extreme price
        market, outcome = _create_market_with_orderbook(
            session,
            market_id="9000003",
            question="Will this price be too high?",
            best_bid=Decimal("0.97"),
            best_ask=Decimal("0.99"),
            spread_pct=2.0,  # Tight spread, but price too high
            liquidity_depth=5000,
        )
        session.commit()

    # Mock signal generator
    with patch("polytrader.signals.polymarket.trade_planner.SignalEngine") as mock_signal_engine_class:
        mock_signal_engine = MagicMock()
        mock_signal = MagicMock()
        mock_signal.market_id = "9000003"
        mock_signal.outcome_id = f"9000003_yes"
        mock_signal.direction = "BUY"
        mock_signal.strength = 0.85
        mock_signal.edge = 3.0
        mock_signal.confidence = 0.8
        mock_signal.strategy_name = "test_strategy"

        mock_signal_engine.generate.return_value = [mock_signal]
        mock_signal_engine_class.return_value = mock_signal_engine

        # Create TradePlanner
        planner = TradePlanner(database=e2e_database, use_new_framework=True)

        # Execute: Plan trades
        orders = await planner.plan_trades(
            account_equity=Decimal("10000"),
            max_trades=5,
            min_signal_strength=0.5,
        )

    # Verify: No orders created (rejected by ExecutionValidator)
    assert len(orders) == 0, "Expected no orders due to price_too_high rejection"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_e2e_signal_rejected_insufficient_net_edge(e2e_database):
    """
    E2E test: Signal with weak edge → ExecutionValidator rejects.

    Flow:
    1. Create market with good orderbook
    2. Mock signal with edge < 1.5% (min_net_edge_pct default)
    3. Run TradePlanner.plan_trades()
    4. Verify ExecutionValidator rejects (no orders)
    """
    with e2e_database.session() as session:
        # Setup: Create market with good orderbook
        market, outcome = _create_market_with_orderbook(
            session,
            market_id="9000004",
            question="Will weak edge be rejected?",
            best_bid=Decimal("0.48"),
            best_ask=Decimal("0.52"),
            spread_pct=8.0,
            liquidity_depth=5000,
        )
        session.commit()

    # Mock signal generator with weak edge
    with patch("polytrader.signals.polymarket.trade_planner.SignalEngine") as mock_signal_engine_class:
        mock_signal_engine = MagicMock()
        mock_signal = MagicMock()
        mock_signal.market_id = "9000004"
        mock_signal.outcome_id = f"9000004_yes"
        mock_signal.direction = "BUY"
        mock_signal.strength = 0.7
        mock_signal.edge = 1.0  # Below 1.5% threshold
        mock_signal.confidence = 0.7
        mock_signal.strategy_name = "test_strategy"

        mock_signal_engine.generate.return_value = [mock_signal]
        mock_signal_engine_class.return_value = mock_signal_engine

        # Create TradePlanner
        planner = TradePlanner(database=e2e_database, use_new_framework=True)

        # Execute: Plan trades
        orders = await planner.plan_trades(
            account_equity=Decimal("10000"),
            max_trades=5,
            min_signal_strength=0.5,
        )

    # Verify: No orders created (rejected by ExecutionValidator)
    assert len(orders) == 0, "Expected no orders due to insufficient_net_edge rejection"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_e2e_config_override_relaxes_thresholds(e2e_database):
    """
    E2E test: Config overrides allow previously-rejected signals.

    Flow:
    1. Create market with 15% spread (would normally reject)
    2. Override max_spread_pct to 20%
    3. Run TradePlanner.plan_trades()
    4. Verify order is created (accepted with relaxed threshold)
    """
    with e2e_database.session() as session:
        # Setup: Create market with moderate spread
        market, outcome = _create_market_with_orderbook(
            session,
            market_id="9000005",
            question="Will config override work?",
            best_bid=Decimal("0.425"),
            best_ask=Decimal("0.575"),
            spread_pct=15.0,  # Over default 10%, under override 20%
            liquidity_depth=5000,
        )
        session.commit()

    # Mock settings with relaxed thresholds
    mock_settings = MagicMock()
    mock_settings.execution_validator_max_spread_pct = 20.0  # Relaxed from 10%
    mock_settings.execution_validator_min_execution_price = 0.02
    mock_settings.execution_validator_max_execution_price = 0.98
    mock_settings.execution_validator_min_net_edge_pct = 1.0  # Relaxed from 1.5%

    # Mock signal generator
    with patch("polytrader.signals.polymarket.trade_planner.SignalEngine") as mock_signal_engine_class, \
         patch("polytrader.signals.polymarket.trade_planner.get_settings", return_value=mock_settings):

        mock_signal_engine = MagicMock()
        mock_signal = MagicMock()
        mock_signal.market_id = "9000005"
        mock_signal.outcome_id = f"9000005_yes"
        mock_signal.direction = "BUY"
        mock_signal.strength = 0.8
        mock_signal.edge = 4.0
        mock_signal.confidence = 0.8
        mock_signal.strategy_name = "test_strategy"

        mock_signal_engine.generate.return_value = [mock_signal]
        mock_signal_engine_class.return_value = mock_signal_engine

        # Create TradePlanner (will use mock_settings)
        planner = TradePlanner(database=e2e_database, use_new_framework=True)

        # Verify config was applied
        assert planner.execution_validator.max_spread_pct == 20.0

        # Execute: Plan trades
        orders = await planner.plan_trades(
            account_equity=Decimal("10000"),
            max_trades=5,
            min_signal_strength=0.5,
        )

    # Verify: Order was created (accepted with relaxed threshold)
    assert len(orders) > 0, "Expected order to be created with relaxed spread threshold"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_e2e_multiple_markets_mixed_results(e2e_database):
    """
    E2E test: Multiple markets, some pass validation, some fail.

    Flow:
    1. Create 3 markets: good, wide spread, extreme price
    2. Mock signals for all 3
    3. Run TradePlanner.plan_trades()
    4. Verify only the good market produces an order
    """
    with e2e_database.session() as session:
        # Market 1: Good (should accept)
        market1, outcome1 = _create_market_with_orderbook(
            session,
            market_id="9000011",
            question="Good market?",
            best_bid=Decimal("0.48"),
            best_ask=Decimal("0.52"),
            spread_pct=8.0,
            liquidity_depth=5000,
        )

        # Market 2: Wide spread (should reject)
        market2, outcome2 = _create_market_with_orderbook(
            session,
            market_id="9000012",
            question="Wide spread?",
            best_bid=Decimal("0.30"),
            best_ask=Decimal("0.70"),
            spread_pct=57.0,
            liquidity_depth=5000,
        )

        # Market 3: Extreme price (should reject)
        market3, outcome3 = _create_market_with_orderbook(
            session,
            market_id="9000013",
            question="Extreme price?",
            best_bid=Decimal("0.98"),
            best_ask=Decimal("0.99"),
            spread_pct=1.0,
            liquidity_depth=5000,
        )

        session.commit()

    # Mock signals for all 3 markets
    with patch("polytrader.signals.polymarket.trade_planner.SignalEngine") as mock_signal_engine_class:
        mock_signal_engine = MagicMock()

        # Create signals
        signals = []
        for market_id in ["9000011", "9000012", "9000013"]:
            signal = MagicMock()
            signal.market_id = market_id
            signal.outcome_id = f"{market_id}_yes"
            signal.direction = "BUY"
            signal.strength = 0.8
            signal.edge = 5.0
            signal.confidence = 0.8
            signal.strategy_name = "test_strategy"
            signals.append(signal)

        mock_signal_engine.generate.return_value = signals
        mock_signal_engine_class.return_value = mock_signal_engine

        # Create TradePlanner
        planner = TradePlanner(database=e2e_database, use_new_framework=True)

        # Execute: Plan trades
        orders = await planner.plan_trades(
            account_equity=Decimal("10000"),
            max_trades=10,
            min_signal_strength=0.5,
        )

    # Verify: Only market 1 produced an order
    assert len(orders) == 1, f"Expected 1 order (only good market), got {len(orders)}"
    assert orders[0].market_id == "9000011"
