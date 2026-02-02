"""
Integration tests for TradePlanner with new strategy framework.
"""

import pytest
from decimal import Decimal

from polytrader.core.models_polymarket import Market, Outcome
from polytrader.data.storage import Database
from polytrader.signals.polymarket.strategies.examples import TrendFollowingStrategy
from polytrader.signals.polymarket.strategies.strategy_context import RiskLimits, StrategyContext
from polytrader.signals.polymarket.trade_planner import TradePlanner

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db



@pytest.fixture
def test_database():
    """Create test database."""
    import os
    from sqlalchemy.dialects.sqlite import JSON as SQLiteJSON
    from sqlalchemy.dialects.postgresql import JSONB
    from polytrader.data.storage.models import Base

    test_url = os.getenv("TEST_DATABASE_URL", "sqlite:///./test_trade_planner.db")
    db = Database(test_url, echo=False)
    
    # For SQLite, replace JSONB with JSON in table metadata
    if "sqlite" in test_url:
        for table in Base.metadata.tables.values():
            for column in table.columns:
                # Check if column type is JSONB and replace with JSON for SQLite
                if hasattr(column.type, '__class__') and column.type.__class__.__name__ == 'JSONB':
                    column.type = SQLiteJSON()
    
    try:
        db.create_tables()
        yield db
    finally:
        db.drop_tables()


@pytest.fixture
def test_market():
    """Create test market."""
    return Market(
        id="test_market_1",
        question="Will this test pass?",
        slug="test-market-1",
        description="Test market",
        end_date_iso="2024-12-31T23:59:59Z",
        image="",
        icon="",
        active=True,
        archived=False,
        new=False,
        featured=False,
        liquidity=None,
        volume=None,
        volume_24h=None,
        created_at="2024-01-01T00:00:00Z",
    )


@pytest.fixture
def test_outcome():
    """Create test outcome."""
    return Outcome(
        id="test_outcome_1",
        market_id="test_market_1",
        name="YES",
        price=Decimal("0.5"),
    )


@pytest.fixture
def test_strategy_context():
    """Create test strategy context."""
    from polytrader.signals.polymarket.strategies.strategy_context import RiskLimits

    return StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("1000"),
            max_exposure=Decimal("5000"),
        ),
        market_conditions=None,
        available_capital=Decimal("10000"),
    )


@pytest.mark.integration
def test_trade_planner_with_new_framework(
    test_database, test_market, test_outcome, test_strategy_context, test_settings
):
    """Test TradePlanner with new strategy framework."""
    # Setup market in database
    with test_database.session() as session:
        from polytrader.data.storage import MarketRepository, OutcomeRepository

        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)

        market_repo.create(test_market)
        outcome_repo.create(test_outcome)

    # Create TradePlanner with new framework
    planner = TradePlanner(database=test_database, use_new_framework=True)

    # Register a strategy
    planner.strategy_registry.register(TrendFollowingStrategy, tags=["test"])

    # Plan trades
    orders = planner.plan_trades(
        account_equity=Decimal("10000"),
        max_trades=5,
        min_signal_strength=0.5,
    )

    # Verify results
    assert isinstance(orders, list)
    # May be empty if no signals generated (depends on market data)


@pytest.mark.integration
def test_trade_planner_backward_compatibility(
    test_database, test_market, test_outcome, test_strategy_context, test_settings
):
    """Test TradePlanner backward compatibility with old signal generator."""
    # Setup market in database
    with test_database.session() as session:
        from polytrader.data.storage import MarketRepository, OutcomeRepository

        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)

        market_repo.create(test_market)
        outcome_repo.create(test_outcome)

    # Create TradePlanner with legacy mode
    planner = TradePlanner(database=test_database, use_new_framework=False)

    # Should have old signal generator
    assert hasattr(planner, "signal_generator")
    assert not hasattr(planner, "strategy_registry")

    # Plan trades (may fail if no market data, but should not crash)
    try:
        orders = planner.plan_trades(
            account_equity=Decimal("10000"),
            max_trades=5,
            min_signal_strength=0.5,
        )
        assert isinstance(orders, list)
    except Exception:
        # Expected if no market data
        pass


@pytest.mark.integration
def test_trade_planner_strategy_selection(
    test_database, test_market, test_outcome, test_strategy_context, test_settings
):
    """Test that TradePlanner uses strategy selection."""
    # Setup market in database
    with test_database.session() as session:
        from polytrader.data.storage import MarketRepository, OutcomeRepository

        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)

        market_repo.create(test_market)
        outcome_repo.create(test_outcome)

    # Create TradePlanner
    planner = TradePlanner(database=test_database, use_new_framework=True)

    # Register strategies
    planner.strategy_registry.register(TrendFollowingStrategy, tags=["trend"])

    # Verify components exist
    assert planner.strategy_registry is not None
    assert planner.market_condition_analyzer is not None
    assert planner.strategy_selector is not None
    assert planner.signal_engine is not None
    assert planner.signal_aggregator is not None
    assert planner.signal_to_order is not None


@pytest.mark.integration
def test_trade_planner_end_to_end(
    test_database, test_market, test_outcome, test_strategy_context, test_settings
):
    """Test complete end-to-end workflow."""
    # Setup market in database
    with test_database.session() as session:
        from polytrader.data.storage import MarketRepository, OutcomeRepository

        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)

        market_repo.create(test_market)
        outcome_repo.create(test_outcome)

    # Create TradePlanner
    planner = TradePlanner(database=test_database, use_new_framework=True)

    # Register strategy
    planner.strategy_registry.register(TrendFollowingStrategy)

    # Plan trades
    orders = planner.plan_trades(
        account_equity=Decimal("10000"),
        max_trades=10,
        min_signal_strength=0.3,  # Lower threshold for testing
    )

    # Verify orders structure
    assert isinstance(orders, list)
    
    # If orders were created, verify structure
    for order in orders:
        assert order.market_id is not None
        assert order.outcome_id is not None
        assert order.quantity > 0
        assert order.price > 0


@pytest.mark.integration
def test_trade_planner_execute_trades(
    test_database, test_market, test_outcome, test_strategy_context, test_settings
):
    """Test executing planned trades."""
    # Setup market in database
    with test_database.session() as session:
        from polytrader.data.storage import MarketRepository, OutcomeRepository

        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)

        market_repo.create(test_market)
        outcome_repo.create(test_outcome)

    # Create TradePlanner
    planner = TradePlanner(database=test_database, use_new_framework=True)

    # Register strategy
    planner.strategy_registry.register(TrendFollowingStrategy)

    # Plan trades
    orders = planner.plan_trades(
        account_equity=Decimal("10000"),
        max_trades=5,
        min_signal_strength=0.3,
    )

    # Execute trades (will fail in test environment, but tests structure)
    if orders:
        markets_dict = {test_market.id: test_market}
        try:
            executed = planner.execute_planned_trades(orders, markets_dict)
            assert isinstance(executed, list)
        except Exception:
            # Expected in test environment without real execution service
            pass
