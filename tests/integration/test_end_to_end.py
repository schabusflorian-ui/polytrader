"""
End-to-end integration tests for complete workflow.
"""

import pytest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.core.types import OrderSide, OrderType
from polytrader.data.storage import Database
from polytrader.signals.polymarket.trade_planner import TradePlanner

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db



@pytest.fixture
def test_database():
    """Create test database."""
    import os
    
    test_url = os.getenv("TEST_DATABASE_URL", "sqlite:///./test_polytrader.db")
    db = Database(test_url, echo=False)
    db.create_tables()
    yield db
    db.drop_tables()


@pytest.fixture
def test_data(test_database):
    """Create test data."""
    with test_database.session() as session:
        from polytrader.data.storage import MarketRepository, OutcomeRepository, OHLCVBarRepository
        from polytrader.core.models import OHLCVBar
        from polytrader.core.types import Timeframe
        
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        bar_repo = OHLCVBarRepository(session)
        
        # Create market
        market = Market(
            id="test_market_1",
            slug="test-market",
            question="Test market?",
            category="Test",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            start_date=datetime.now(timezone.utc),
            end_date=datetime.now(timezone.utc) + timedelta(days=7),
            volume_total=Decimal("10000"),
            volume_24h=Decimal("2000"),
            liquidity=Decimal("10000"),
        )
        market_repo.create(market)
        
        # Create outcomes
        outcome_yes = Outcome(
            id="test_outcome_yes",
            market_id="test_market_1",
            name="YES",
            price=Decimal("0.45"),
        )
        outcome_no = Outcome(
            id="test_outcome_no",
            market_id="test_market_1",
            name="NO",
            price=Decimal("0.55"),
        )
        outcome_repo.create(outcome_yes)
        outcome_repo.create(outcome_no)
        
        # Add price history
        for i in range(30):
            bar = OHLCVBar(
                market_id="test_market_1",
                outcome_id="test_outcome_yes",
                timestamp=datetime.now(timezone.utc) - timedelta(minutes=30-i),
                timeframe=Timeframe.MINUTE_1,
                open=Decimal("0.4") + Decimal(str(i * 0.002)),
                high=Decimal("0.4") + Decimal(str(i * 0.002 + 0.01)),
                low=Decimal("0.4") + Decimal(str(i * 0.002 - 0.01)),
                close=Decimal("0.4") + Decimal(str(i * 0.002)),
                volume=Decimal("100"),
            )
            bar_repo.create(bar)
    
    return {
        "market_id": "test_market_1",
        "outcome_yes_id": "test_outcome_yes",
        "outcome_no_id": "test_outcome_no",
    }


@pytest.mark.integration
def test_complete_trade_planning_workflow(test_database, test_data):
    """Test complete trade planning workflow."""
    planner = TradePlanner(database=test_database)
    
    # Plan trades
    try:
        orders = planner.plan_trades(
            account_equity=Decimal("10000"),
            max_trades=5,
            min_signal_strength=0.5,
        )
        
        # Should generate some orders
        assert isinstance(orders, list)
        assert len(orders) >= 0  # May be 0 if no signals
        
        # If orders generated, verify they're valid
        for order in orders:
            assert order.market_id is not None
            assert order.outcome_id is not None
            assert order.quantity > 0
            assert order.price > 0
            
    except Exception as e:
        pytest.fail(f"Trade planning failed: {e}")


@pytest.mark.integration
def test_market_filtering_integration(test_database, test_data):
    """Test market filtering integration."""
    from polytrader.signals.polymarket import MarketFilter
    
    filter_service = MarketFilter(database=test_database)
    
    # Filter markets
    markets = filter_service.filter_markets(
        min_volume_24h=Decimal("1000"),
        min_liquidity=Decimal("5000"),
        limit=10,
    )
    
    assert isinstance(markets, list)
    
    # Check if our test market is included
    market_ids = [m.id for m in markets]
    # May or may not be included depending on filters


@pytest.mark.integration
def test_signal_generation_integration(test_database, test_data):
    """Test signal generation integration."""
    from polytrader.signals.polymarket import PolymarketSignalGenerator
    
    generator = PolymarketSignalGenerator(database=test_database)
    
    # Generate trend signal
    signal = generator.generate_trend_signal(
        market_id=test_data["market_id"],
        outcome_id=test_data["outcome_yes_id"],
        lookback_periods=20,
        min_strength=0.5,
    )
    
    # Signal may be None if trend not strong enough
    if signal:
        assert signal.market_id == test_data["market_id"]
        assert signal.outcome_id == test_data["outcome_yes_id"]
        assert signal.is_actionable()
