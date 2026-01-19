"""
Tests for tail risk analysis.
"""

import pytest
from datetime import datetime, timedelta
from decimal import Decimal

from polytrader.backtest.tail_risk import TailRiskAnalyzer, TailRiskMetrics
from polytrader.backtest.results import BacktestResult


@pytest.fixture
def sample_equity_curve():
    """Create sample equity curve with some volatility."""
    base_time = datetime(2024, 1, 1)
    initial = Decimal("10000")
    
    # Create equity curve with some drawdowns
    curve = [(base_time, initial)]
    equity = initial
    
    for i in range(100):
        # Add some volatility
        change = Decimal(str(100 * (i % 10 - 5) / 100))  # Oscillating
        equity += change
        if equity < Decimal("5000"):  # Cap minimum
            equity = Decimal("5000")
        curve.append((base_time + timedelta(days=i), equity))
    
    return curve


@pytest.fixture
def sample_backtest_result(sample_equity_curve):
    """Create sample backtest result."""
    return BacktestResult(
        initial_capital=Decimal("10000"),
        final_equity=sample_equity_curve[-1][1],
        total_return=sample_equity_curve[-1][1] - Decimal("10000"),
        total_return_pct=0.0,
        total_trades=0,
        winning_trades=0,
        losing_trades=0,
        win_rate=0.0,
        total_pnl=Decimal("0"),
        realized_pnl=Decimal("0"),
        unrealized_pnl=Decimal("0"),
        total_fees=Decimal("0"),
        sharpe_ratio=0.0,
        sortino_ratio=0.0,
        max_drawdown=Decimal("0"),
        max_drawdown_pct=0.0,
        profit_factor=0.0,
        average_win=Decimal("0"),
        average_loss=Decimal("0"),
        equity_curve=sample_equity_curve,
    )


def test_tail_risk_analyzer(sample_backtest_result):
    """Test tail risk analyzer."""
    analyzer = TailRiskAnalyzer()
    
    metrics = analyzer.calculate_tail_risk_metrics(sample_backtest_result)
    
    assert isinstance(metrics, TailRiskMetrics)
    assert metrics.tail_index >= 0
    assert metrics.var_999 >= Decimal("0")
    assert metrics.cvar_999 >= Decimal("0")
    assert 0 <= metrics.extreme_drawdown_probability <= 1
    assert metrics.black_swan_exposure >= Decimal("0")
    assert metrics.tail_ratio >= 0


def test_tail_risk_empty_result():
    """Test tail risk with empty result."""
    empty_result = BacktestResult(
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
        sharpe_ratio=0.0,
        sortino_ratio=0.0,
        max_drawdown=Decimal("0"),
        max_drawdown_pct=0.0,
        profit_factor=0.0,
        average_win=Decimal("0"),
        average_loss=Decimal("0"),
        equity_curve=[],
    )
    
    analyzer = TailRiskAnalyzer()
    metrics = analyzer.calculate_tail_risk_metrics(empty_result)
    
    # Should return default values
    assert metrics.tail_index == 0.0
    assert metrics.var_999 == Decimal("0")
