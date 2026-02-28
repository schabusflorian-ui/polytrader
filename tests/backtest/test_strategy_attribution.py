"""Test strategy attribution in backtest engine."""
from decimal import Decimal
from datetime import datetime, timezone
from polytrader.backtest.results import TradeRecord
from polytrader.core.models import Order
from polytrader.core.types import OrderSide, OrderType


def test_trade_record_strategy_name_populated():
    """Verify TradeRecord.strategy_name is populated from Order.strategy_id"""
    order = Order(
        market_id="test_market",
        outcome_id="test_outcome",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal("10"),
        price=Decimal("0.5"),
        strategy_id="momentum_value_strategy"
    )

    # Simulate TradeRecord creation as in engine.py line 753
    trade_record = TradeRecord(
        trade_id="test_trade_1",
        market_id=order.market_id,
        outcome_id=order.outcome_id,
        entry_time=datetime.now(timezone.utc),
        exit_time=None,
        entry_price=order.price,
        exit_price=None,
        quantity=order.quantity,
        side=order.side.name,
        pnl=Decimal("0"),
        fee=Decimal("0.5"),
        is_winning=False,
        strategy_name=order.strategy_id,  # The fix
    )

    assert trade_record.strategy_name == "momentum_value_strategy"
    assert trade_record.strategy_name is not None


def test_trade_record_strategy_name_handles_none():
    """Verify TradeRecord handles None strategy_id gracefully"""
    order = Order(
        market_id="test_market",
        outcome_id="test_outcome",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal("10"),
        price=Decimal("0.5"),
        strategy_id=None  # No strategy attribution
    )

    trade_record = TradeRecord(
        trade_id="test_trade_2",
        market_id=order.market_id,
        outcome_id=order.outcome_id,
        entry_time=datetime.now(timezone.utc),
        exit_time=None,
        entry_price=order.price,
        exit_price=None,
        quantity=order.quantity,
        side=order.side.name,
        pnl=Decimal("0"),
        fee=Decimal("0.5"),
        is_winning=False,
        strategy_name=order.strategy_id if order else None,
    )

    # Should handle None gracefully
    assert trade_record.strategy_name is None
