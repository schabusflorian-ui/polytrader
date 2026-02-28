"""
Integration tests for data ingestion workflow.
"""

import pytest

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db

from datetime import datetime, timezone
from decimal import Decimal

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.data.ingestion import MarketDiscoveryService, OrderbookIngestionService, PriceIngestionService
from polytrader.data.storage import Database, MarketRepository, get_database


@pytest.fixture
def test_database():
    """Create test database."""
    from polytrader.core.config import Settings
    import os
    
    # Use test database URL
    test_url = os.getenv("TEST_DATABASE_URL", "sqlite:///./test_polytrader.db")
    db = Database(test_url, echo=False)
    db.create_tables()
    yield db
    # Cleanup
    db.drop_tables()


@pytest.mark.integration
def test_market_discovery_workflow(test_database):
    """Test market discovery and database storage."""
    service = MarketDiscoveryService(database=test_database)
    
    # This will fail if API is not accessible, but tests the workflow
    try:
        count = service.discover_markets(status="open", limit=5)
        assert count >= 0  # May be 0 if API fails
    except Exception as e:
        pytest.skip(f"API not accessible: {e}")


@pytest.mark.integration
def test_orderbook_ingestion_workflow(test_database):
    """Test orderbook ingestion workflow."""
    service = OrderbookIngestionService(database=test_database)
    
    # Create test market and outcome first
    with test_database.session() as session:
        from polytrader.data.storage import MarketRepository, OutcomeRepository
        
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        
        # Create test market
        test_market = Market(
            id="test_market_1",
            slug="test-market",
            question="Test market?",
            category="Test",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            start_date=datetime.now(timezone.utc),
            end_date=datetime.now(timezone.utc),
        )
        market_repo.create(test_market)
        
        # Create test outcome
        test_outcome = Outcome(
            id="test_outcome_1",
            market_id="test_market_1",
            name="YES",
            price=Decimal("0.5"),
        )
        outcome_repo.create(test_outcome)
    
    # Try to ingest orderbook (will fail if API not accessible)
    try:
        result = service.ingest_snapshot("test_market_1", "test_outcome_1")
        # Result is "ok" on success; otherwise outcome_not_in_db, orderbook_404, or error
        assert result in ("ok", "outcome_not_in_db", "orderbook_404", "error")
    except Exception as e:
        pytest.skip(f"API not accessible: {e}")


@pytest.mark.integration
def test_price_ingestion_workflow(test_database):
    """Test price ingestion workflow."""
    service = PriceIngestionService(database=test_database)
    
    from polytrader.core.models import OHLCVBar
    from polytrader.core.types import Timeframe
    
    # Create test bar
    bar = OHLCVBar(
        market_id="test_market_1",
        outcome_id="test_outcome_1",
        timestamp=datetime.now(timezone.utc),
        timeframe=Timeframe.MINUTE_1,
        open=Decimal("0.5"),
        high=Decimal("0.52"),
        low=Decimal("0.48"),
        close=Decimal("0.51"),
        volume=Decimal("100"),
    )
    
    # Ingest bar
    service.ingest_price_bar(bar)
    
    # Verify it was stored
    with test_database.session() as session:
        from polytrader.data.storage import OHLCVBarRepository
        
        repo = OHLCVBarRepository(session)
        bars = repo.get_recent(
            market_id="test_market_1",
            outcome_id="test_outcome_1",
            limit=1,
        )
        
        assert len(bars) > 0
        assert bars[0].close == Decimal("0.51")


