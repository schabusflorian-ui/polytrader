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
from polytrader.core.rate_limiter import clear_rate_limiter_registry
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


@pytest.fixture(autouse=True)
def reset_rate_limiters() -> Generator[None, None, None]:
    """Reset rate limiter registry before and after each test.

    This prevents test failures caused by shared global state in the
    rate limiter registry. Each test gets a clean slate.

    autouse=True means this runs automatically for every test.
    """
    # Clear registry before test
    clear_rate_limiter_registry()

    yield

    # Clear registry after test
    clear_rate_limiter_registry()


def pytest_configure(config):
    """Configure pytest markers."""
    config.addinivalue_line(
        "markers", "network: marks tests as requiring network access (deselect with '-m \"not network\"')"
    )
    config.addinivalue_line(
        "markers", "kelly: marks tests that use kelly engine (may segfault on macOS, skip with '-m \"not kelly\"')"
    )
    config.addinivalue_line(
        "markers", "integration: marks tests as integration tests"
    )


def pytest_collection_modifyitems(config, items):
    """Automatically mark tests based on their location and imports."""
    # Check if network access is disabled
    skip_network = os.getenv("SKIP_NETWORK_TESTS", "false").lower() == "true"
    skip_kelly = os.getenv("SKIP_KELLY_TESTS", "false").lower() == "true"
    
    for item in items:
        # Mark integration tests
        if "integration" in str(item.fspath):
            item.add_marker(pytest.mark.integration)
        
        # Mark network tests (tests that import API clients)
        if any(keyword in str(item.fspath) for keyword in ["ingestion", "api", "websocket", "clob", "gamma", "data"]):
            if "integration" in str(item.fspath):
                item.add_marker(pytest.mark.network)
        
        # Mark kelly tests
        if "kelly" in str(item.fspath) or "kelly" in str(item.name):
            item.add_marker(pytest.mark.kelly)
        
        # Skip network tests if SKIP_NETWORK_TESTS is set
        if skip_network and "network" in [mark.name for mark in item.iter_markers()]:
            skip_marker = pytest.mark.skip(reason="Network tests disabled via SKIP_NETWORK_TESTS")
            item.add_marker(skip_marker)
        
        # Skip kelly tests if SKIP_KELLY_TESTS is set
        if skip_kelly and "kelly" in [mark.name for mark in item.iter_markers()]:
            skip_marker = pytest.mark.skip(reason="Kelly tests disabled via SKIP_KELLY_TESTS")
            item.add_marker(skip_marker)
