"""
Tests for Closing Line Value (CLV) tracking.
"""

import pytest
from datetime import datetime, timedelta
from decimal import Decimal

from polytrader.backtest.clv_tracker import CLVTracker, CLVMetrics
from polytrader.backtest.results import BacktestResult, TradeRecord


@pytest.fixture
def sample_trades_with_clv():
    """Create sample trades with CLV."""
    base_time = datetime(2024, 1, 1)
    
    trades = [
        TradeRecord(
            trade_id="1",
            market_id="m1",
            outcome_id="o1",
            entry_time=base_time,
            exit_time=base_time + timedelta(days=1),
            entry_price=Decimal("0.5"),
            exit_price=Decimal("0.6"),  # LONG: CLV = (0.6 - 0.5) / 0.5 = 0.2
            quantity=Decimal("100"),
            side="BUY",
            pnl=Decimal("10"),
            fee=Decimal("1"),
            is_winning=True,
            clv=Decimal("0.2"),
        ),
        TradeRecord(
            trade_id="2",
            market_id="m2",
            outcome_id="o2",
            entry_time=base_time,
            exit_time=base_time + timedelta(days=1),
            entry_price=Decimal("0.6"),
            exit_price=Decimal("0.5"),  # LONG: CLV = (0.5 - 0.6) / 0.6 = -0.167
            quantity=Decimal("100"),
            side="BUY",
            pnl=Decimal("-10"),
            fee=Decimal("1"),
            is_winning=False,
            clv=Decimal("-0.167"),
        ),
    ]
    
    return trades


def test_clv_tracker_calculate_metrics(sample_trades_with_clv):
    """Test CLV tracker calculates metrics correctly."""
    result = BacktestResult(
        initial_capital=Decimal("10000"),
        final_equity=Decimal("10000"),
        total_return=Decimal("0"),
        total_return_pct=0.0,
        total_trades=2,
        winning_trades=1,
        losing_trades=1,
        win_rate=0.5,
        total_pnl=Decimal("0"),
        realized_pnl=Decimal("0"),
        unrealized_pnl=Decimal("0"),
        total_fees=Decimal("2"),
        total_gas_fees=Decimal("0"),
        sharpe_ratio=0.0,
        sortino_ratio=0.0,
        max_drawdown=Decimal("0"),
        max_drawdown_pct=0.0,
        profit_factor=1.0,
        average_win=Decimal("10"),
        average_loss=Decimal("-10"),
        trades=sample_trades_with_clv,
    )
    
    tracker = CLVTracker()
    metrics = tracker.calculate_clv_metrics(result)
    
    assert isinstance(metrics, CLVMetrics)
    assert metrics.avg_clv > 0  # Average of 0.2 and -0.167
    assert metrics.clv_win_rate == 0.5  # One positive, one negative
    assert len(metrics.clv_by_strategy) == 0  # No strategy names set


def test_clv_tracker_empty_trades():
    """Test CLV tracker with no trades."""
    result = BacktestResult(
        initial_capital=Decimal("10000"),
        final_equity=Decimal("10000"),
        total_return=Decimal("0"),
        total_return_pct=0.0,
        total_trades=0,
        winning_trades=0,
        losing_trades=0,
        win_rate=0.0,
        total_pnl=Decimal("0"),
        realized_pnl=Decimal("0"),
        unrealized_pnl=Decimal("0"),
        total_fees=Decimal("0"),
        total_gas_fees=Decimal("0"),
        sharpe_ratio=0.0,
        sortino_ratio=0.0,
        max_drawdown=Decimal("0"),
        max_drawdown_pct=0.0,
        profit_factor=0.0,
        average_win=Decimal("0"),
        average_loss=Decimal("0"),
        trades=[],
    )
    
    tracker = CLVTracker()
    metrics = tracker.calculate_clv_metrics(result)
    
    assert metrics.avg_clv == 0.0
    assert metrics.clv_win_rate == 0.0
    assert metrics.total_clv == Decimal("0")
