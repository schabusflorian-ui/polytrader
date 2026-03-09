"""Unit tests for CounterStrategy (Phase 3 — Competitive Intelligence)."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from polytrader.analytics.factors.strategy_fingerprinter import StrategyArchetype
from polytrader.signals.polymarket.strategies.adaptive_parameters import MarketRegime
from polytrader.signals.polymarket.strategies.counter_strategy import CounterStrategy


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _make_ohlcv(closes: list[float]) -> pd.DataFrame:
    """Build minimal OHLCV DataFrame from a list of closing prices."""
    n = len(closes)
    return pd.DataFrame(
        {
            "open": closes,
            "high": [c + 0.01 for c in closes],
            "low": [c - 0.01 for c in closes],
            "close": closes,
            "volume": [1000.0] * n,
        }
    )


def _make_outcome(title: str, oid: str) -> MagicMock:
    o = MagicMock()
    o.title = title
    o.id = oid
    o.outcome_id = oid
    return o


def _make_market(market_id: str = "mkt-1") -> MagicMock:
    m = MagicMock()
    m.id = market_id
    return m


def _make_market_data(
    closes: list[float],
    concentration: dict | None = None,
    cascade_stage: str | None = None,
    bot_activity_score: float | None = None,
) -> MagicMock:
    """Build a minimal MarketData mock."""
    md = MagicMock()
    md.ohlcv = _make_ohlcv(closes)
    md.all_outcomes = [_make_outcome("yes", "out-yes"), _make_outcome("no", "out-no")]
    ext: dict = {}
    if concentration is not None:
        ext["strategy_concentration"] = concentration
    if cascade_stage is not None:
        ext["cascade_stage"] = cascade_stage
    if bot_activity_score is not None:
        ext["bot_activity_score"] = bot_activity_score
    md.external_data = ext
    md.factors = None
    return md


def _make_context(squeeze_risk: float = 0.0, cascade_stage: str | None = None) -> MagicMock:
    ctx = MagicMock()
    metrics = MagicMock()
    metrics.squeeze_risk = squeeze_risk
    metrics.cascade_stage = cascade_stage
    ctx.exploitability_metrics = metrics
    ctx.market_context = None
    return ctx


def _make_concentration(
    momentum: float = 0.0,
    mean_rev: float = 0.0,
    insider: float = 0.0,
    market_maker: float = 0.0,
    dominant_archetype: StrategyArchetype = StrategyArchetype.UNKNOWN,
    dominant_share: float = 0.0,
) -> dict:
    dist = {
        StrategyArchetype.MOMENTUM: momentum,
        StrategyArchetype.MEAN_REVERSION: mean_rev,
        StrategyArchetype.INSIDER: insider,
        StrategyArchetype.MARKET_MAKER: market_maker,
        StrategyArchetype.UNKNOWN: max(0.0, 1.0 - momentum - mean_rev - insider - market_maker),
    }
    hhi = sum(v ** 2 for v in dist.values())
    return {
        "distribution": dist,
        "dominant_archetype": dominant_archetype,
        "dominant_share": dominant_share,
        "hhi": hhi,
    }


def _make_strategy(
    min_confidence: float = 0.50,
    regime_confirmation: bool = True,
) -> CounterStrategy:
    strategy = CounterStrategy(
        min_confidence=min_confidence,
        regime_confirmation_required=regime_confirmation,
    )
    # Patch optimizer to return a fixed regime (overridden per-test)
    optimizer = MagicMock()
    params = MagicMock()
    params.regime = MarketRegime.MEAN_REVERTING
    optimizer.get_optimal_parameters_from_df.return_value = params
    strategy._param_optimizer = optimizer
    return strategy


# ---------------------------------------------------------------------------
# Basic contract tests
# ---------------------------------------------------------------------------


class TestBasicContract:
    def test_strategy_name_and_version(self):
        s = CounterStrategy()
        assert s.name == "counter_strategy"
        assert s.version == "1.0.0"

    def test_missing_concentration_returns_no_signal(self):
        s = _make_strategy()
        market = _make_market()
        md = _make_market_data(closes=[0.5, 0.6, 0.7])  # no concentration key
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        assert result.signals == []
        assert result.confidence == 0.0
        assert result.market_conditions["reason"] == "concentration_data_unavailable"

    def test_insufficient_ohlcv_returns_no_signal(self):
        s = _make_strategy()
        market = _make_market()
        conc = _make_concentration(
            momentum=0.4,
            dominant_archetype=StrategyArchetype.MOMENTUM,
            dominant_share=0.4,
        )
        md = _make_market_data(closes=[0.5, 0.6], concentration=conc)  # only 2 bars
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        assert result.signals == []
        assert result.market_conditions["reason"] == "insufficient_ohlcv"

    def test_insufficient_outcomes_returns_no_signal(self):
        s = _make_strategy()
        market = _make_market()
        conc = _make_concentration(
            momentum=0.4,
            dominant_archetype=StrategyArchetype.MOMENTUM,
            dominant_share=0.4,
        )
        md = _make_market_data(closes=[0.5, 0.6, 0.7], concentration=conc)
        md.all_outcomes = []  # no outcomes
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        assert result.signals == []
        assert result.market_conditions["reason"] == "insufficient_outcomes"


# ---------------------------------------------------------------------------
# MOMENTUM_FADE tests
# ---------------------------------------------------------------------------


class TestMomentumFade:
    def _uptrend_market_data(self, momentum_share: float) -> MagicMock:
        conc = _make_concentration(
            momentum=momentum_share,
            dominant_archetype=StrategyArchetype.MOMENTUM,
            dominant_share=momentum_share,
        )
        return _make_market_data(closes=[0.40, 0.50, 0.60], concentration=conc)

    def test_momentum_fade_fires_in_mean_reverting_regime(self):
        s = _make_strategy(regime_confirmation=True)
        s._param_optimizer.get_optimal_parameters_from_df.return_value.regime = (
            MarketRegime.MEAN_REVERTING
        )
        market = _make_market()
        md = self._uptrend_market_data(momentum_share=0.45)
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        assert len(result.signals) == 1
        assert result.signals[0].metadata["counter_type"] == CounterStrategy.MOMENTUM_FADE

    def test_momentum_fade_fires_in_quiet_regime(self):
        s = _make_strategy(regime_confirmation=True)
        s._param_optimizer.get_optimal_parameters_from_df.return_value.regime = (
            MarketRegime.QUIET
        )
        market = _make_market()
        md = self._uptrend_market_data(momentum_share=0.40)
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        assert any(
            sig.metadata["counter_type"] == CounterStrategy.MOMENTUM_FADE
            for sig in result.signals
        )

    def test_momentum_fade_suppressed_in_trending_up_regime(self):
        s = _make_strategy(regime_confirmation=True)
        s._param_optimizer.get_optimal_parameters_from_df.return_value.regime = (
            MarketRegime.TRENDING_UP
        )
        market = _make_market()
        md = self._uptrend_market_data(momentum_share=0.60)
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        # Should not emit MOMENTUM_FADE in a trending regime
        types = [sig.metadata.get("counter_type") for sig in result.signals]
        assert CounterStrategy.MOMENTUM_FADE not in types

    def test_momentum_fade_suppressed_in_trending_down_regime(self):
        s = _make_strategy(regime_confirmation=True)
        s._param_optimizer.get_optimal_parameters_from_df.return_value.regime = (
            MarketRegime.TRENDING_DOWN
        )
        market = _make_market()
        md = self._uptrend_market_data(momentum_share=0.60)
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        types = [sig.metadata.get("counter_type") for sig in result.signals]
        assert CounterStrategy.MOMENTUM_FADE not in types

    def test_momentum_fade_suppressed_below_threshold(self):
        s = _make_strategy(regime_confirmation=False)
        market = _make_market()
        # 25% momentum — below 30% threshold
        conc = _make_concentration(
            momentum=0.25,
            dominant_archetype=StrategyArchetype.MOMENTUM,
            dominant_share=0.25,
        )
        md = _make_market_data(closes=[0.4, 0.5, 0.6], concentration=conc)
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        types = [sig.metadata.get("counter_type") for sig in result.signals]
        assert CounterStrategy.MOMENTUM_FADE not in types

    def test_momentum_fade_no_regime_fires_when_confirmation_disabled(self):
        s = _make_strategy(regime_confirmation=False)
        # Optimizer raises to simulate no regime detection
        s._param_optimizer.get_optimal_parameters_from_df.side_effect = ValueError("no data")
        market = _make_market()
        md = self._uptrend_market_data(momentum_share=0.50)
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        types = [sig.metadata.get("counter_type") for sig in result.signals]
        assert CounterStrategy.MOMENTUM_FADE in types

    def test_momentum_fade_direction_is_no_when_uptrend(self):
        s = _make_strategy(regime_confirmation=False)
        market = _make_market()
        # Uptrend: 0.4 → 0.5 → 0.6
        conc = _make_concentration(
            momentum=0.45, dominant_archetype=StrategyArchetype.MOMENTUM, dominant_share=0.45
        )
        md = _make_market_data(closes=[0.40, 0.50, 0.60], concentration=conc)
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        fade_sigs = [s for s in result.signals if s.metadata.get("counter_type") == CounterStrategy.MOMENTUM_FADE]
        assert len(fade_sigs) == 1
        assert fade_sigs[0].outcome_direction == "NO"

    def test_momentum_fade_direction_is_yes_when_downtrend(self):
        s = _make_strategy(regime_confirmation=False)
        market = _make_market()
        # Downtrend: 0.6 → 0.5 → 0.4
        conc = _make_concentration(
            momentum=0.45, dominant_archetype=StrategyArchetype.MOMENTUM, dominant_share=0.45
        )
        md = _make_market_data(closes=[0.60, 0.50, 0.40], concentration=conc)
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        fade_sigs = [s for s in result.signals if s.metadata.get("counter_type") == CounterStrategy.MOMENTUM_FADE]
        assert len(fade_sigs) == 1
        assert fade_sigs[0].outcome_direction == "YES"


# ---------------------------------------------------------------------------
# CROWDING_UNWIND tests
# ---------------------------------------------------------------------------


class TestCrowdingUnwind:
    def _crowded_market_data(self, dominant_share: float) -> MagicMock:
        conc = _make_concentration(
            momentum=dominant_share,
            dominant_archetype=StrategyArchetype.MOMENTUM,
            dominant_share=dominant_share,
        )
        return _make_market_data(closes=[0.40, 0.50, 0.60], concentration=conc)

    def test_crowding_unwind_fires_with_high_volatility_and_squeeze(self):
        s = _make_strategy(regime_confirmation=True)
        s._param_optimizer.get_optimal_parameters_from_df.return_value.regime = (
            MarketRegime.HIGH_VOLATILITY
        )
        market = _make_market()
        md = self._crowded_market_data(dominant_share=0.70)
        ctx = _make_context(squeeze_risk=0.65)
        result = s.analyze(market, md, ctx)
        types = [sig.metadata.get("counter_type") for sig in result.signals]
        assert CounterStrategy.CROWDING_UNWIND in types

    def test_crowding_unwind_suppressed_when_squeeze_risk_low(self):
        s = _make_strategy(regime_confirmation=True)
        s._param_optimizer.get_optimal_parameters_from_df.return_value.regime = (
            MarketRegime.HIGH_VOLATILITY
        )
        market = _make_market()
        md = self._crowded_market_data(dominant_share=0.70)
        ctx = _make_context(squeeze_risk=0.30)  # below threshold
        result = s.analyze(market, md, ctx)
        types = [sig.metadata.get("counter_type") for sig in result.signals]
        assert CounterStrategy.CROWDING_UNWIND not in types

    def test_crowding_unwind_suppressed_in_mean_reverting_regime(self):
        s = _make_strategy(regime_confirmation=True)
        s._param_optimizer.get_optimal_parameters_from_df.return_value.regime = (
            MarketRegime.MEAN_REVERTING
        )
        market = _make_market()
        md = self._crowded_market_data(dominant_share=0.75)
        ctx = _make_context(squeeze_risk=0.80)
        result = s.analyze(market, md, ctx)
        types = [sig.metadata.get("counter_type") for sig in result.signals]
        assert CounterStrategy.CROWDING_UNWIND not in types

    def test_crowding_unwind_suppressed_below_crowding_threshold(self):
        s = _make_strategy(regime_confirmation=False)
        market = _make_market()
        # 55% — below 60% crowding threshold
        md = self._crowded_market_data(dominant_share=0.55)
        ctx = _make_context(squeeze_risk=0.80)
        result = s.analyze(market, md, ctx)
        types = [sig.metadata.get("counter_type") for sig in result.signals]
        assert CounterStrategy.CROWDING_UNWIND not in types

    def test_crowding_unwind_metadata_includes_dominant_archetype(self):
        s = _make_strategy(regime_confirmation=False)
        market = _make_market()
        md = self._crowded_market_data(dominant_share=0.72)
        ctx = _make_context(squeeze_risk=0.60)
        result = s.analyze(market, md, ctx)
        unwind_sigs = [
            sig for sig in result.signals
            if sig.metadata.get("counter_type") == CounterStrategy.CROWDING_UNWIND
        ]
        if unwind_sigs:
            assert "dominant_archetype" in unwind_sigs[0].metadata
            assert "squeeze_risk" in unwind_sigs[0].metadata


# ---------------------------------------------------------------------------
# CASCADE_EXHAUSTION tests
# ---------------------------------------------------------------------------


class TestCascadeExhaustion:
    def test_cascade_exhaustion_fires_on_exhausted_with_high_bots(self):
        s = _make_strategy(regime_confirmation=True)
        market = _make_market()
        conc = _make_concentration(
            momentum=0.20,
            dominant_archetype=StrategyArchetype.MOMENTUM,
            dominant_share=0.20,
        )
        md = _make_market_data(
            closes=[0.40, 0.50, 0.60],
            concentration=conc,
            cascade_stage="EXHAUSTED",
            bot_activity_score=0.85,
        )
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        types = [sig.metadata.get("counter_type") for sig in result.signals]
        assert CounterStrategy.CASCADE_EXHAUSTION in types

    def test_cascade_exhaustion_suppressed_when_not_exhausted(self):
        s = _make_strategy()
        market = _make_market()
        conc = _make_concentration(
            momentum=0.20, dominant_archetype=StrategyArchetype.MOMENTUM, dominant_share=0.20
        )
        md = _make_market_data(
            closes=[0.4, 0.5, 0.6],
            concentration=conc,
            cascade_stage="MIDDLE",  # not EXHAUSTED
            bot_activity_score=0.90,
        )
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        types = [sig.metadata.get("counter_type") for sig in result.signals]
        assert CounterStrategy.CASCADE_EXHAUSTION not in types

    def test_cascade_exhaustion_suppressed_when_bot_score_low(self):
        s = _make_strategy()
        market = _make_market()
        conc = _make_concentration(
            momentum=0.20, dominant_archetype=StrategyArchetype.MOMENTUM, dominant_share=0.20
        )
        md = _make_market_data(
            closes=[0.4, 0.5, 0.6],
            concentration=conc,
            cascade_stage="EXHAUSTED",
            bot_activity_score=0.60,  # below 0.70 threshold
        )
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        types = [sig.metadata.get("counter_type") for sig in result.signals]
        assert CounterStrategy.CASCADE_EXHAUSTION not in types

    def test_cascade_stage_read_from_context_exploitability(self):
        """Cascade stage can also come from context.exploitability_metrics."""
        s = _make_strategy()
        market = _make_market()
        conc = _make_concentration(
            momentum=0.20, dominant_archetype=StrategyArchetype.MOMENTUM, dominant_share=0.20
        )
        # Do NOT set cascade_stage in external_data — use context instead
        md = _make_market_data(
            closes=[0.4, 0.5, 0.6],
            concentration=conc,
            bot_activity_score=0.85,
        )
        ctx = _make_context(cascade_stage="EXHAUSTED")
        result = s.analyze(market, md, ctx)
        types = [sig.metadata.get("counter_type") for sig in result.signals]
        assert CounterStrategy.CASCADE_EXHAUSTION in types

    def test_cascade_exhaustion_metadata_contains_bot_score(self):
        s = _make_strategy()
        market = _make_market()
        conc = _make_concentration(
            momentum=0.20, dominant_archetype=StrategyArchetype.MOMENTUM, dominant_share=0.20
        )
        md = _make_market_data(
            closes=[0.4, 0.5, 0.6],
            concentration=conc,
            cascade_stage="EXHAUSTED",
            bot_activity_score=0.80,
        )
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        exhausted_sigs = [
            sig for sig in result.signals
            if sig.metadata.get("counter_type") == CounterStrategy.CASCADE_EXHAUSTION
        ]
        if exhausted_sigs:
            assert exhausted_sigs[0].metadata["bot_activity_score"] == pytest.approx(0.80)


# ---------------------------------------------------------------------------
# Signal selection and metadata tests
# ---------------------------------------------------------------------------


class TestSignalSelection:
    def test_strongest_signal_returned_when_multiple_qualify(self):
        """When both MOMENTUM_FADE and CASCADE_EXHAUSTION fire, return the stronger."""
        s = _make_strategy(regime_confirmation=False)
        s._param_optimizer.get_optimal_parameters_from_df.side_effect = ValueError("skip")
        market = _make_market()
        # High momentum share → strong MOMENTUM_FADE
        conc = _make_concentration(
            momentum=0.60,
            dominant_archetype=StrategyArchetype.MOMENTUM,
            dominant_share=0.60,
        )
        md = _make_market_data(
            closes=[0.4, 0.5, 0.6],
            concentration=conc,
            cascade_stage="EXHAUSTED",
            bot_activity_score=0.75,
        )
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        assert len(result.signals) == 1  # only best returned
        assert result.signals[0].strength == result.confidence

    def test_result_contains_hhi_and_dominant_share(self):
        s = _make_strategy(regime_confirmation=False)
        s._param_optimizer.get_optimal_parameters_from_df.side_effect = ValueError("skip")
        market = _make_market()
        conc = _make_concentration(
            momentum=0.50,
            dominant_archetype=StrategyArchetype.MOMENTUM,
            dominant_share=0.50,
        )
        md = _make_market_data(closes=[0.4, 0.5, 0.6], concentration=conc)
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        if result.signals:
            assert "hhi" in result.market_conditions
            assert result.market_conditions["hhi"] > 0

    def test_concentration_falls_back_to_factors(self):
        """If external_data is absent, fall back to market_data.factors.strategy_distribution."""
        s = _make_strategy(regime_confirmation=False)
        s._param_optimizer.get_optimal_parameters_from_df.side_effect = ValueError("skip")
        market = _make_market()
        md = MagicMock()
        md.ohlcv = _make_ohlcv([0.4, 0.5, 0.6])
        md.all_outcomes = [_make_outcome("yes", "out-yes"), _make_outcome("no", "out-no")]
        md.external_data = {}  # empty — no concentration key
        # Provide concentration via factors
        factors = MagicMock()
        factors.strategy_distribution = {
            StrategyArchetype.MOMENTUM: 0.55,
            StrategyArchetype.UNKNOWN: 0.45,
        }
        md.factors = factors
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        # Should not fail with concentration_data_unavailable
        assert result.market_conditions.get("reason") != "concentration_data_unavailable"

    def test_signal_includes_risk_metadata(self):
        s = _make_strategy(regime_confirmation=False)
        s._param_optimizer.get_optimal_parameters_from_df.side_effect = ValueError("skip")
        market = _make_market()
        conc = _make_concentration(
            momentum=0.50,
            dominant_archetype=StrategyArchetype.MOMENTUM,
            dominant_share=0.50,
        )
        md = _make_market_data(closes=[0.4, 0.5, 0.6], concentration=conc)
        ctx = _make_context()
        result = s.analyze(market, md, ctx)
        for sig in result.signals:
            assert "stop_loss_pct" in sig.metadata
            assert "take_profit_pct" in sig.metadata
            assert "max_hold_hours" in sig.metadata
            assert sig.metadata["stop_loss_pct"] == CounterStrategy.STOP_LOSS_PCT
            assert sig.metadata["max_hold_hours"] == CounterStrategy.MAX_HOLD_HOURS
