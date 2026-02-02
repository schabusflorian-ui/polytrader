"""
Integration tests for paper trading with Agent 08 (time decay) and strategy registration.

Validates that TradePlanner with entry_timing_optimizer and time_decay_strategy
runs without error and returns a list of orders (possibly empty).
"""

from __future__ import annotations

import asyncio
import os
from decimal import Decimal

import pytest

from polytrader.data.storage import Database
from polytrader.signals.polymarket.entry_timing_optimizer import EntryTimingOptimizer
from polytrader.signals.polymarket.trade_planner import TradePlanner

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db



@pytest.fixture
def test_db():
    """In-memory SQLite database for tests. Skips if aiosqlite not installed."""
    pytest.importorskip("aiosqlite")
    from sqlalchemy.dialects.sqlite import JSON as SQLiteJSON
    from polytrader.data.storage.models import Base

    test_url = os.getenv("TEST_DATABASE_URL", "sqlite:///:memory:")
    db = Database(test_url, echo=False)
    if "sqlite" in test_url:
        for table in Base.metadata.tables.values():
            for column in table.columns:
                if hasattr(column.type, "__class__") and column.type.__class__.__name__ == "JSONB":
                    column.type = SQLiteJSON()
    try:
        db.create_tables()
        yield db
    finally:
        db.drop_tables()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_plan_trades_with_entry_timing_optimizer(test_db):
    """TradePlanner with entry_timing_optimizer runs plan_trades without error."""
    planner = TradePlanner(
        database=test_db,
        use_new_framework=True,
        entry_timing_optimizer=EntryTimingOptimizer(),
    )
    assert planner.entry_timing_optimizer is not None

    orders = await planner.plan_trades(
        account_equity=Decimal("10000"),
        max_trades=5,
        min_signal_strength=0.5,
    )
    assert isinstance(orders, list)
    # May be empty if no markets or no signals


@pytest.mark.integration
@pytest.mark.asyncio
async def test_plan_trades_has_time_decay_strategy_registered(test_db):
    """TradePlanner (new framework) has time_decay_strategy in registry for paper trading."""
    planner = TradePlanner(database=test_db, use_new_framework=True)
    metadata = planner.strategy_registry.get("time_decay_strategy")
    assert metadata is not None, "time_decay_strategy should be registered for paper trading"
    assert metadata.name == "time_decay_strategy"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_plan_trades_has_technical_pattern_strategy_registered(test_db):
    """TradePlanner (new framework) has technical_pattern_recognition in registry for paper trading."""
    planner = TradePlanner(database=test_db, use_new_framework=True)
    metadata = planner.strategy_registry.get("technical_pattern_recognition")
    assert metadata is not None, "technical_pattern_recognition should be registered for paper trading"
    assert metadata.name == "technical_pattern_recognition"
    assert "agent10" in (metadata.tags or []) or "technical-execution" in (metadata.tags or [])


@pytest.mark.integration
@pytest.mark.asyncio
async def test_plan_trades_has_market_efficiency_strategy_registered(test_db):
    """TradePlanner (new framework) has market_efficiency_strategy (Agent 07) in registry for paper trading."""
    planner = TradePlanner(database=test_db, use_new_framework=True)
    metadata = planner.strategy_registry.get("market_efficiency_strategy")
    assert metadata is not None, "market_efficiency_strategy (Agent 07) should be registered for paper trading"
    assert metadata.name == "market_efficiency_strategy"
    assert "agent07" in (metadata.tags or []) or "market-efficiency" in (metadata.tags or [])


@pytest.mark.integration
@pytest.mark.asyncio
async def test_plan_trades_without_entry_timing_optimizer(test_db):
    """TradePlanner without entry_timing_optimizer still runs (no timing gate)."""
    planner = TradePlanner(database=test_db, use_new_framework=True)
    assert planner.entry_timing_optimizer is None

    orders = await planner.plan_trades(
        account_equity=Decimal("10000"),
        max_trades=3,
        min_signal_strength=0.5,
    )
    assert isinstance(orders, list)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_hrp_planner_with_agent08_and_time_decay_registered(test_db):
    """HRPTradePlanner with entry_timing_optimizer has time_decay_strategy and runs plan_trades (paper trading path)."""
    from polytrader.portfolio import HRPTradePlanner

    hrp_planner = HRPTradePlanner(
        database=test_db,
        enable_hrp=False,
        entry_timing_optimizer=EntryTimingOptimizer(),
    )
    base = hrp_planner.base_planner
    assert base.entry_timing_optimizer is not None
    metadata = base.strategy_registry.get("time_decay_strategy")
    assert metadata is not None, "time_decay_strategy should be registered when using HRP planner"
    assert metadata.name == "time_decay_strategy"

    orders = await hrp_planner.plan_trades(
        account_equity=Decimal("10000"),
        max_trades=5,
        min_signal_strength=0.5,
    )
    assert isinstance(orders, list)
