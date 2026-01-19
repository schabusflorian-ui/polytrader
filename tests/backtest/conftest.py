"""
Pytest fixtures for backtest tests.
"""

import os
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.data.storage import Database


@pytest.fixture
def test_database():
    """Create test database."""
    import sqlite3
    from pathlib import Path
    
    # Use in-memory SQLite for faster tests
    test_url = os.getenv("TEST_DATABASE_URL", "sqlite:///:memory:")
    
    # If using file-based SQLite, remove old test file
    if ":memory:" not in test_url and "sqlite" in test_url:
        db_path = Path(test_url.replace("sqlite:///", ""))
        if db_path.exists():
            db_path.unlink()
    
    db = Database(test_url, echo=False)
    db.create_tables()
    yield db
    # Cleanup
    try:
        db.drop_tables()
    except Exception:
        pass  # Ignore cleanup errors


@pytest.fixture
def test_market():
    """Create test market."""
    return Market(
        id="test_market_1",
        slug="test-market",
        question="Test market?",
        category="Test",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        start_date=datetime.utcnow(),
        end_date=datetime.utcnow() + timedelta(days=7),
        volume_total=Decimal("10000"),
        volume_24h=Decimal("2000"),
        liquidity=Decimal("10000"),
    )


@pytest.fixture
def test_outcome():
    """Create test outcome."""
    return Outcome(
        id="test_outcome_yes",
        market_id="test_market_1",
        name="YES",
        price=Decimal("0.50"),
    )
