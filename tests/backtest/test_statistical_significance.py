"""
Tests for statistical significance in walk-forward analysis.
"""

import pytest
from datetime import datetime, timedelta
from decimal import Decimal

from polytrader.backtest.walk_forward import WalkForwardAnalyzer, WalkForwardResult
from polytrader.backtest import BacktestEngine
from polytrader.backtest.results import BacktestResult
from polytrader.core.types import Timeframe
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult


class MockStrategy(BaseStrategy):
    """Mock strategy for testing."""

    @property
    def name(self) -> str:
        return "mock_strategy"

    @property
    def version(self) -> str:
        return "1.0.0"

    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Generate mock signals."""
        from polytrader.core.models import Signal
        from polytrader.core.types import SignalDirection

        signals = []
        if market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
            signal = Signal(
                market_id=market.id,
                outcome_id="test_outcome",
                direction=SignalDirection.LONG,
                strength=0.7,
                source=self.name,
            )
            signals.append(signal)

        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=0.7 if signals else 0.0,
            market_conditions={},
            metadata={},
        )


def test_walk_forward_statistical_significance():
    """Test statistical significance calculations in walk-forward."""
    from polytrader.backtest.walk_forward import WalkForwardAnalyzer
    
    analyzer = WalkForwardAnalyzer(BacktestEngine())
    
    # Create mock results
    train_results = [
        BacktestResult(
            initial_capital=Decimal("10000"),
            final_equity=Decimal("11000"),
            total_return=Decimal("1000"),
            total_return_pct=10.0,
            total_trades=10,
            winning_trades=6,
            losing_trades=4,
            win_rate=0.6,
            total_pnl=Decimal("1000"),
            realized_pnl=Decimal("1000"),
            unrealized_pnl=Decimal("0"),
            total_fees=Decimal("100"),
            total_gas_fees=Decimal("0"),
            sharpe_ratio=1.5,
            sortino_ratio=1.8,
            max_drawdown=Decimal("500"),
            max_drawdown_pct=5.0,
            profit_factor=1.5,
            average_win=Decimal("200"),
            average_loss=Decimal("-100"),
        ),
        BacktestResult(
            initial_capital=Decimal("10000"),
            final_equity=Decimal("10500"),
            total_return=Decimal("500"),
            total_return_pct=5.0,
            total_trades=10,
            winning_trades=5,
            losing_trades=5,
            win_rate=0.5,
            total_pnl=Decimal("500"),
            realized_pnl=Decimal("500"),
            unrealized_pnl=Decimal("0"),
            total_fees=Decimal("100"),
            total_gas_fees=Decimal("0"),
            sharpe_ratio=1.0,
            sortino_ratio=1.2,
            max_drawdown=Decimal("300"),
            max_drawdown_pct=3.0,
            profit_factor=1.2,
            average_win=Decimal("150"),
            average_loss=Decimal("-100"),
        ),
    ]
    
    test_results = [
        BacktestResult(
            initial_capital=Decimal("10000"),
            final_equity=Decimal("10200"),
            total_return=Decimal("200"),
            total_return_pct=2.0,
            total_trades=10,
            winning_trades=5,
            losing_trades=5,
            win_rate=0.5,
            total_pnl=Decimal("200"),
            realized_pnl=Decimal("200"),
            unrealized_pnl=Decimal("0"),
            total_fees=Decimal("100"),
            total_gas_fees=Decimal("0"),
            sharpe_ratio=0.5,
            sortino_ratio=0.6,
            max_drawdown=Decimal("200"),
            max_drawdown_pct=2.0,
            profit_factor=1.1,
            average_win=Decimal("100"),
            average_loss=Decimal("-80"),
        ),
        BacktestResult(
            initial_capital=Decimal("10000"),
            final_equity=Decimal("10100"),
            total_return=Decimal("100"),
            total_return_pct=1.0,
            total_trades=10,
            winning_trades=5,
            losing_trades=5,
            win_rate=0.5,
            total_pnl=Decimal("100"),
            realized_pnl=Decimal("100"),
            unrealized_pnl=Decimal("0"),
            total_fees=Decimal("100"),
            total_gas_fees=Decimal("0"),
            sharpe_ratio=0.3,
            sortino_ratio=0.4,
            max_drawdown=Decimal("150"),
            max_drawdown_pct=1.5,
            profit_factor=1.05,
            average_win=Decimal("90"),
            average_loss=Decimal("-80"),
        ),
    ]
    
    # Test p-value calculation
    pvalue = analyzer._calculate_train_test_pvalue(train_results, test_results)
    assert 0 <= pvalue <= 1
    
    # Test confidence intervals
    intervals = analyzer._calculate_confidence_intervals(train_results, test_results)
    assert isinstance(intervals, dict)
    assert "train_return" in intervals or "test_return" in intervals
    
    # Test permutation test
    perm_pvalue = analyzer._calculate_permutation_pvalue(train_results, test_results)
    assert 0 <= perm_pvalue <= 1


def test_walk_forward_statistical_significance_empty():
    """Test statistical significance with empty results."""
    from polytrader.backtest.walk_forward import WalkForwardAnalyzer
    
    analyzer = WalkForwardAnalyzer(BacktestEngine())
    
    # Empty results
    pvalue = analyzer._calculate_train_test_pvalue([], [])
    assert pvalue == 0.0
    
    intervals = analyzer._calculate_confidence_intervals([], [])
    assert intervals == {}
    
    perm_pvalue = analyzer._calculate_permutation_pvalue([], [])
    assert perm_pvalue == 0.0
