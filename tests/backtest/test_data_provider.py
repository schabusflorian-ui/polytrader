"""
Tests for DataProvider.
"""

import pytest

from tests.backtest.conftest import requires_postgres_compatible_db

# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db
from datetime import datetime, timedelta
from decimal import Decimal

from polytrader.backtest.data_provider import DataProvider
from polytrader.core.types import Timeframe


@pytest.mark.integration
def test_load_ohlcv_bars(test_database, test_market, test_outcome):
    """Test loading OHLCV bars with time boundaries."""
    provider = DataProvider(test_database, enable_caching=True)

    # Create some test OHLCV data
    from polytrader.core.models import OHLCVBar
    from polytrader.data.storage import OHLCVBarRepository

    with test_database.session() as session:
        repo = OHLCVBarRepository(session)

        # Create bars at different times
        base_time = datetime(2024, 1, 1, 12, 0, 0)
        for i in range(10):
            bar = OHLCVBar(
                market_id=test_market.id,
                outcome_id=test_outcome.id,
                timestamp=base_time + timedelta(minutes=i),
                timeframe=Timeframe.MINUTE_1,
                open=Decimal("0.5"),
                high=Decimal("0.55"),
                low=Decimal("0.45"),
                close=Decimal("0.52"),
                volume=Decimal("100"),
            )
            repo.create(bar)

    # Load bars with time boundaries
    start_date = base_time
    end_date = base_time + timedelta(minutes=10)
    max_timestamp = base_time + timedelta(minutes=5)  # Only up to minute 5

    bars = provider.load_ohlcv_bars(
        test_market.id,
        test_outcome.id,
        start_date,
        end_date,
        Timeframe.MINUTE_1,
        max_timestamp=max_timestamp,
    )

    # Should only have bars up to max_timestamp
    assert len(bars) == 6  # Minutes 0-5
    assert all(bar.timestamp <= max_timestamp for bar in bars)
    assert all(bar.timestamp >= start_date for bar in bars)


@pytest.mark.integration
def test_load_orderbook_snapshots(test_database, test_market, test_outcome):
    """Test loading orderbook snapshots with time boundaries."""
    provider = DataProvider(test_database, enable_caching=True)

    # Create some test orderbook data
    from polytrader.core.models_polymarket import OrderbookSnapshot
    from polytrader.data.storage import OrderbookSnapshotRepository

    with test_database.session() as session:
        repo = OrderbookSnapshotRepository(session)

        base_time = datetime(2024, 1, 1, 12, 0, 0)
        for i in range(5):
            snapshot = OrderbookSnapshot(
                market_id=test_market.id,
                outcome_id=test_outcome.id,
                timestamp=base_time + timedelta(minutes=i),
                best_bid_price=Decimal("0.49"),
                best_bid_size=Decimal("100"),
                best_ask_price=Decimal("0.51"),
                best_ask_size=Decimal("100"),
                midpoint=Decimal("0.50"),
                spread=Decimal("0.02"),
            )
            repo.create(snapshot)

    # Load snapshots with time boundaries
    start_date = base_time
    end_date = base_time + timedelta(minutes=10)
    max_timestamp = base_time + timedelta(minutes=3)

    snapshots = provider.load_orderbook_snapshots(
        test_market.id,
        test_outcome.id,
        start_date,
        end_date,
        max_timestamp=max_timestamp,
    )

    # Should only have snapshots up to max_timestamp
    assert len(snapshots) == 4  # Minutes 0-3
    assert all(s.timestamp <= max_timestamp for s in snapshots)


@pytest.mark.integration
def test_get_market_state_at_timestamp(test_database, test_market, test_outcome):
    """Test getting market state at specific timestamp."""
    provider = DataProvider(test_database, enable_caching=True)

    # Create test data
    from polytrader.core.models import OHLCVBar
    from polytrader.core.models_polymarket import OrderbookSnapshot
    from polytrader.data.storage import (
        MarketRepository,
        OutcomeRepository,
        OHLCVBarRepository,
        OrderbookSnapshotRepository,
    )

    base_time = datetime(2024, 1, 1, 12, 0, 0)

    with test_database.session() as session:
        # Create market and outcome in database
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        market_repo.create(test_market)
        outcome_repo.create(test_outcome)
        
        bar_repo = OHLCVBarRepository(session)
        orderbook_repo = OrderbookSnapshotRepository(session)

        # Create bars
        for i in range(10):
            bar = OHLCVBar(
                market_id=test_market.id,
                outcome_id=test_outcome.id,
                timestamp=base_time + timedelta(minutes=i),
                timeframe=Timeframe.MINUTE_1,
                open=Decimal("0.5"),
                high=Decimal("0.55"),
                low=Decimal("0.45"),
                close=Decimal("0.52"),
                volume=Decimal("100"),
            )
            bar_repo.create(bar)

        # Create orderbook snapshot
        snapshot = OrderbookSnapshot(
            market_id=test_market.id,
            outcome_id=test_outcome.id,
            timestamp=base_time + timedelta(minutes=5),
            best_bid_price=Decimal("0.49"),
            best_ask_price=Decimal("0.51"),
        )
        orderbook_repo.create(snapshot)

    # Get state at timestamp (minute 5)
    timestamp = base_time + timedelta(minutes=5)
    state = provider.get_market_state_at_timestamp(
        test_market.id, timestamp, Timeframe.MINUTE_1
    )

    assert state is not None
    assert state["market"].id == test_market.id
    assert len(state["ohlcv_bars"]) == 6  # Minutes 0-5
    assert all(bar.timestamp <= timestamp for bar in state["ohlcv_bars"])
    assert state["orderbook"] is not None
    assert state["orderbook"].timestamp <= timestamp
