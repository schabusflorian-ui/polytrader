"""
Tests for tail risk analysis.

Includes:
- TailRiskAnalyzer (EVT metrics on equity curve)
- Strategy-level backtest: BacktestEngine + TailRiskOptionalityStrategy (signals -> positions -> PnL).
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
        total_gas_fees=Decimal("0"),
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
        total_gas_fees=Decimal("0"),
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


@pytest.mark.integration
@pytest.mark.skip(reason="Requires PostgreSQL database with ARRAY type support")
def test_tail_risk_optionality_strategy_backtest_wired(
    test_database,
):
    """BacktestEngine + TailRiskOptionalityStrategy: signals -> positions -> PnL (strategy wired end-to-end)."""
    from polytrader.backtest import BacktestEngine
    from polytrader.core.models import OHLCVBar
    from polytrader.core.models_polymarket import Market, Outcome, MarketStatus, MarketType
    from polytrader.core.types import Timeframe
    from polytrader.data.storage import OHLCVBarRepository, MarketRepository, OutcomeRepository
    from polytrader.signals.polymarket.strategies.tail_risk_strategy import TailRiskOptionalityStrategy

    market_id = "tail_risk_test_market"
    base_time = datetime(2024, 1, 1, 12, 0, 0)
    end_date = base_time + timedelta(days=7)

    market = Market(
        id=market_id,
        slug="tail-risk-test",
        question="Tail risk test?",
        category="Test",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        start_date=base_time,
        end_date=end_date,
        volume_total=Decimal("10000"),
        volume_24h=Decimal("2000"),
        liquidity=Decimal("10000"),
    )
    outcome_tail = Outcome(
        id=f"{market_id}-0",
        market_id=market_id,
        name="Yes",
        price=Decimal("0.05"),
    )
    outcome_other = Outcome(
        id=f"{market_id}-1",
        market_id=market_id,
        name="No",
        price=Decimal("0.95"),
    )

    with test_database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        bar_repo = OHLCVBarRepository(session)
        market_repo.create(market)
        outcome_repo.create(outcome_tail)
        outcome_repo.create(outcome_other)
        for i in range(10):
            bar = OHLCVBar(
                market_id=market_id,
                outcome_id=outcome_tail.id,
                timestamp=base_time + timedelta(minutes=i),
                timeframe=Timeframe.MINUTE_1,
                open=Decimal("0.05"),
                high=Decimal("0.06"),
                low=Decimal("0.04"),
                close=Decimal("0.05"),
                volume=Decimal("100"),
            )
            bar_repo.create(bar)

    engine = BacktestEngine(database=test_database)
    result = engine.run_backtest(
        strategies=[TailRiskOptionalityStrategy()],
        start_date=base_time,
        end_date=base_time + timedelta(minutes=10),
        initial_capital=Decimal("10000"),
    )

    assert result is not None
    assert result.initial_capital == Decimal("10000")
    assert result.start_date == base_time
    assert result.end_date == base_time + timedelta(minutes=10)
    assert result.total_trades >= 0
    assert result.final_equity >= Decimal("0")
