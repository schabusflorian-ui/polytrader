"""
Shared pytest fixtures for polytrader tests.
"""

from __future__ import annotations

import os
from decimal import Decimal
from typing import Generator

import pytest

from polytrader.core.config import Settings, reload_settings
from polytrader.core.models import OHLCVBar, Order, Position, Signal, Trade
from polytrader.core.types import OrderSide, OrderType, OrderStatus, Timeframe


@pytest.fixture
def sample_ohlcv_bar() -> OHLCVBar:
    """Create a sample OHLCV bar for testing."""
    from datetime import datetime

    return OHLCVBar(
        symbol="BTCUSD",
        timestamp=datetime(2024, 1, 1, 12, 0, 0),
        timeframe=Timeframe.HOUR_1,
        open=Decimal("50000"),
        high=Decimal("51000"),
        low=Decimal("49000"),
        close=Decimal("50500"),
        volume=Decimal("100"),
    )


@pytest.fixture
def sample_order() -> Order:
    """Create a sample order for testing."""
    from datetime import datetime

    return Order(
        id="order-123",
        symbol="BTCUSD",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("1.0"),
        status=OrderStatus.PENDING,
        created_at=datetime(2024, 1, 1, 12, 0, 0),
    )


@pytest.fixture
def sample_position() -> Position:
    """Create a sample position for testing."""
    from datetime import datetime

    return Position(
        symbol="BTCUSD",
        quantity=Decimal("1.0"),
        entry_price=Decimal("50000"),
        current_price=Decimal("50500"),
        updated_at=datetime(2024, 1, 1, 12, 0, 0),
    )


@pytest.fixture
def sample_signal() -> Signal:
    """Create a sample signal for testing."""
    from datetime import datetime

    return Signal(
        symbol="BTCUSD",
        direction=1,  # LONG
        strength=0.8,
        timestamp=datetime(2024, 1, 1, 12, 0, 0),
        source="test_strategy",
    )


@pytest.fixture
def test_settings() -> Generator[Settings, None, None]:
    """Create test settings with isolated environment variables."""
    # Save original environment
    original_env = os.environ.copy()

    # Set test environment variables
    os.environ["ENVIRONMENT"] = "development"
    os.environ["LOG_LEVEL"] = "DEBUG"
    os.environ["DATABASE_URL"] = "postgresql://test:test@localhost:5432/test_db"
    os.environ["ENABLE_LIVE_TRADING"] = "false"
    os.environ["PAPER_TRADING"] = "true"

    # Reload settings
    settings = reload_settings()

    yield settings

    # Restore original environment
    os.environ.clear()
    os.environ.update(original_env)
    reload_settings()
