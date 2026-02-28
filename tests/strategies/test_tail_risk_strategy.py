"""
Unit tests for Universa Tail Risk Optionality Strategy (Agent 8).

Tests tail detection, optionality threshold, ex-ante filters, and risk controls.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market, Outcome, MarketStatus, MarketType
from polytrader.core.types import SignalDirection, RiskControlType
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import RiskLimits, StrategyContext
from polytrader.signals.polymarket.strategies.tail_risk_strategy import TailRiskOptionalityStrategy


def _market(
    market_id: str = "test-market",
    end_date=None,
    liquidity: Decimal = Decimal("10000"),
    volume_24h: Decimal = Decimal("2000"),
) -> Market:
    if end_date is None:
        end_date = datetime.now(timezone.utc) + timedelta(days=7)
    return Market(
        id=market_id,
        slug="test",
        question="Test?",
        description="Test",
        category="politics",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        end_date=end_date,
        liquidity=liquidity,
        volume_total=Decimal("50000"),
        volume_24h=volume_24h,
    )


def _outcome(outcome_id: str, price: float) -> Outcome:
    return Outcome(
        id=outcome_id,
        market_id="test-market",
        name="Yes" if "0" in outcome_id else "No",
        price=Decimal(str(price)),
    )


def _market_data(market: Market, outcomes: list[Outcome], ohlcv=None) -> MarketData:
    return MarketData(
        market=market,
        all_outcomes=outcomes,
        ohlcv=ohlcv,
        timestamp=datetime.now(timezone.utc),
    )


def _context() -> StrategyContext:
    return StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("100000"),
            max_category_exposure=Decimal("500000"),
            risk_per_trade=Decimal("0.02"),
            max_drawdown=Decimal("0.20"),
        ),
        available_capital=Decimal("10000"),
    )


class TestTailRiskNoSignal:
    """No-signal cases: missing data, filters, or no tail outcome."""

    def test_no_outcomes_returns_no_signal(self):
        strategy = TailRiskOptionalityStrategy()
        market = _market()
        market_data = _market_data(market, outcomes=[])
        result = strategy.analyze(market, market_data, _context())
        assert len(result.signals) == 0
        assert result.confidence == 0.0
        assert "no_outcomes" in result.market_conditions.get("error", "")

    def test_insufficient_liquidity_returns_no_signal(self):
        strategy = TailRiskOptionalityStrategy(min_liquidity=Decimal("50000"))
        market = _market(liquidity=Decimal("1000"))
        market_data = _market_data(market, outcomes=[
            _outcome("o1", 0.05),
            _outcome("o2", 0.95),
        ])
        result = strategy.analyze(market, market_data, _context())
        assert len(result.signals) == 0
        assert "insufficient" in result.market_conditions.get("error", "").lower() or "liquidity" in str(result.metadata)

    def test_no_tail_outcome_returns_no_signal(self):
        """All outcomes above tail_probability_threshold -> no tail."""
        strategy = TailRiskOptionalityStrategy(tail_probability_threshold=0.10)
        market = _market()
        market_data = _market_data(market, outcomes=[
            _outcome("o1", 0.45),
            _outcome("o2", 0.55),
        ])
        result = strategy.analyze(market, market_data, _context())
        assert len(result.signals) == 0
        assert "no_tail" in result.market_conditions.get("error", "")

    def test_optionality_below_threshold_returns_no_signal(self):
        """Tail outcome exists but payoff multiplier below optionality_multiplier."""
        strategy = TailRiskOptionalityStrategy(
            tail_probability_threshold=0.20,
            optionality_multiplier=10.0,
        )
        market = _market()
        # price 0.15 -> payoff 1/0.15 ~ 6.67 < 10
        market_data = _market_data(market, outcomes=[
            _outcome("o1", 0.15),
            _outcome("o2", 0.85),
        ])
        result = strategy.analyze(market, market_data, _context())
        assert len(result.signals) == 0
        assert "optionality" in result.market_conditions.get("error", "").lower() or "optionality" in str(result.metadata)


class TestTailRiskSignal:
    """Signal generation when tail outcome and optionality pass."""

    def test_tail_outcome_generates_long_signal(self):
        strategy = TailRiskOptionalityStrategy(
            tail_probability_threshold=0.10,
            optionality_multiplier=10.0,
        )
        market = _market()
        market_data = _market_data(market, outcomes=[
            _outcome("tail-outcome-id", 0.05),  # 20x payoff
            _outcome("o2", 0.95),
        ])
        result = strategy.analyze(market, market_data, _context())
        assert len(result.signals) == 1
        signal = result.signals[0]
        assert signal.outcome_id == "tail-outcome-id"
        assert signal.market_id == market.id
        assert signal.direction == SignalDirection.LONG
        assert signal.strength > 0
        assert result.confidence > 0

    def test_signal_uses_outcome_id_not_market_id(self):
        strategy = TailRiskOptionalityStrategy()
        market = _market(market_id="m1")
        market_data = _market_data(market, outcomes=[
            _outcome("outcome-abc", 0.04),
            _outcome("outcome-xyz", 0.96),
        ])
        result = strategy.analyze(market, market_data, _context())
        assert len(result.signals) == 1
        assert result.signals[0].outcome_id == "outcome-abc"
        assert result.signals[0].market_id == "m1"


class TestTailRiskRiskControls:
    """Risk controls match tail profile: wide stop, large take-profit, time exit, no trailing."""

    def test_risk_controls_tail_profile(self):
        strategy = TailRiskOptionalityStrategy()
        signal = Signal(
            market_id="m1",
            outcome_id="o1",
            direction=SignalDirection.LONG,
            strength=0.5,
            timestamp=datetime.now(timezone.utc),
            source=strategy.name,
        )
        controls = strategy.get_risk_controls_for_signal(
            signal, position_id="pos1", entry_price=Decimal("0.05")
        )
        types = [c.control_type for c in controls]
        assert RiskControlType.STOP_LOSS in types
        assert RiskControlType.TAKE_PROFIT in types
        assert RiskControlType.TIME_BASED_EXIT in types
        assert RiskControlType.TRAILING_STOP not in types

        stop = next(c for c in controls if c.control_type == RiskControlType.STOP_LOSS)
        assert stop.trigger_pnl_pct <= -0.20
        take = next(c for c in controls if c.control_type == RiskControlType.TAKE_PROFIT)
        assert take.trigger_pnl_pct >= 1.0

    def test_time_exit_resolution_aware_when_metadata_has_end_date(self):
        """Time-based exit is min(60d, resolution - 1d) when signal has market_end_date_iso."""
        strategy = TailRiskOptionalityStrategy()
        resolution = datetime.now(timezone.utc) + timedelta(days=5)
        signal = Signal(
            market_id="m1",
            outcome_id="o1",
            direction=SignalDirection.LONG,
            strength=0.5,
            timestamp=datetime.now(timezone.utc),
            source=strategy.name,
            metadata={"market_end_date_iso": resolution.isoformat()},
        )
        controls = strategy.get_risk_controls_for_signal(
            signal, position_id="pos1", entry_price=Decimal("0.05")
        )
        time_exit = next(c for c in controls if c.control_type == RiskControlType.TIME_BASED_EXIT)
        # Should exit 1 day before resolution (within 5 days), not 60 days
        expected_max = resolution - timedelta(days=1)
        assert time_exit.time_based_exit_at <= expected_max + timedelta(seconds=10)

    def test_signal_includes_market_end_date_iso_for_resolution_aware_exit(self):
        """Generated signal includes market_end_date_iso so risk controls can set resolution-aware exit."""
        strategy = TailRiskOptionalityStrategy()
        end_date = datetime.now(timezone.utc) + timedelta(days=7)
        market = _market(end_date=end_date)
        market_data = _market_data(market, outcomes=[
            _outcome("o1", 0.05),
            _outcome("o2", 0.95),
        ])
        result = strategy.analyze(market, market_data, _context())
        assert len(result.signals) == 1
        assert "market_end_date_iso" in (result.signals[0].metadata or {})


class TestTailRiskParameters:
    """Parameter handling and optionality multiplier."""

    def test_optionality_multiplier_affects_signal(self):
        """Lower optionality threshold -> signal on smaller tail (higher price)."""
        strategy = TailRiskOptionalityStrategy(
            tail_probability_threshold=0.15,
            optionality_multiplier=5.0,
        )
        market = _market()
        # 1/0.12 ~ 8.33 >= 5
        market_data = _market_data(market, outcomes=[
            _outcome("o1", 0.12),
            _outcome("o2", 0.88),
        ])
        result = strategy.analyze(market, market_data, _context())
        assert len(result.signals) == 1
        assert result.signals[0].outcome_id == "o1"
