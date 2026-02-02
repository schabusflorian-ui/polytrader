"""
Tests for data caching in DataProvider.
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
def test_data_provider_caching(test_database, test_market, test_outcome):
    """Test that DataProvider caches data correctly."""
    from polytrader.core.models import OHLCVBar
    from polytrader.data.storage import OHLCVBarRepository, MarketRepository, OutcomeRepository

    # Create test data
    with test_database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        bar_repo = OHLCVBarRepository(session)

        market_repo.create(test_market)
        outcome_repo.create(test_outcome)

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
            bar_repo.create(bar)

    # Create provider with caching enabled
    provider = DataProvider(test_database, enable_caching=True)

    start_date = base_time
    end_date = base_time + timedelta(minutes=10)

    # First load - should populate cache
    bars1 = provider.load_ohlcv_bars(
        test_market.id,
        test_outcome.id,
        start_date,
        end_date,
        Timeframe.MINUTE_1,
    )

    # Second load - should use cache
    bars2 = provider.load_ohlcv_bars(
        test_market.id,
        test_outcome.id,
        start_date,
        end_date,
        Timeframe.MINUTE_1,
    )

    # Results should be the same
    assert len(bars1) == len(bars2)
    assert len(bars1) == 10


@pytest.mark.integration
def test_data_provider_caching_disabled(test_database, test_market, test_outcome):
    """Test DataProvider without caching."""
    from polytrader.core.models import OHLCVBar
    from polytrader.data.storage import OHLCVBarRepository, MarketRepository, OutcomeRepository

    # Create test data
    with test_database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        bar_repo = OHLCVBarRepository(session)

        market_repo.create(test_market)
        outcome_repo.create(test_outcome)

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
            bar_repo.create(bar)

    # Create provider with caching disabled
    provider = DataProvider(test_database, enable_caching=False)

    start_date = base_time
    end_date = base_time + timedelta(minutes=10)

    # Should still work without caching
    bars = provider.load_ohlcv_bars(
        test_market.id,
        test_outcome.id,
        start_date,
        end_date,
        Timeframe.MINUTE_1,
    )

    assert len(bars) == 10
