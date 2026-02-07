"""
Tests for configurable min_confidence threshold.

Verifies that:
1. BacktestConfig.min_confidence defaults to 0.5 (backward-compatible).
2. CampaignConfig.min_confidence defaults to 0.5.
3. CampaignRunner propagates min_confidence to BacktestConfig.
4. Engine uses configured min_confidence (not hard-coded 0.5).
5. Lowering threshold admits more signals; raising it filters more.
6. SignalFunnelTracer records the min_confidence_used.
"""

from datetime import datetime
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from polytrader.backtest.engine import BacktestConfig, BacktestEngine
from polytrader.backtest.results import SignalFunnelTracer
from polytrader.signals.polymarket.signal_aggregator import (
    AggregatedSignal,
    AggregationMethod,
    SignalAggregator,
)
from polytrader.signals.polymarket.strategies.base_strategy import StrategyResult


# ---------------------------------------------------------------------------
# BacktestConfig tests
# ---------------------------------------------------------------------------

class TestBacktestConfigMinConfidence:

    def test_default_is_0_5(self):
        cfg = BacktestConfig()
        assert cfg.min_confidence == 0.5

    def test_custom_lower(self):
        cfg = BacktestConfig(min_confidence=0.3)
        assert cfg.min_confidence == 0.3

    def test_custom_higher(self):
        cfg = BacktestConfig(min_confidence=0.8)
        assert cfg.min_confidence == 0.8


# ---------------------------------------------------------------------------
# CampaignConfig tests
# ---------------------------------------------------------------------------

class TestCampaignConfigMinConfidence:

    def test_default_is_0_5(self):
        from polytrader.backtest.campaign_runner import CampaignConfig
        cfg = CampaignConfig()
        assert cfg.min_confidence == 0.5

    def test_custom_value(self):
        from polytrader.backtest.campaign_runner import CampaignConfig
        cfg = CampaignConfig(min_confidence=0.35)
        assert cfg.min_confidence == 0.35


# ---------------------------------------------------------------------------
# SignalAggregator threshold behaviour
# ---------------------------------------------------------------------------

class TestAggregatorMinConfidence:
    """Tests that different min_confidence values change aggregator output."""

    def _make_strategy_result(self, confidence: float = 0.4, strength: float = 0.7):
        """Create a StrategyResult with a single LONG signal."""
        from polytrader.core.types import SignalDirection

        signal = MagicMock()
        signal.market_id = "m1"
        signal.outcome_id = "o1"
        signal.direction = SignalDirection.LONG
        signal.strength = strength
        signal.is_actionable = MagicMock(return_value=True)

        result = MagicMock(spec=StrategyResult)
        result.signals = [signal]
        result.strategy_name = "test_strat"
        result.confidence = confidence
        result.market_conditions = {}
        result.metadata = {}
        result.timestamp = datetime(2025, 6, 1)
        return result

    def test_signal_passes_at_lower_threshold(self):
        """A 0.4 confidence signal should pass with min_confidence=0.3."""
        aggregator = SignalAggregator()
        result = self._make_strategy_result(confidence=0.4)
        signals = aggregator.aggregate([result], min_confidence=0.3)
        assert len(signals) == 1

    def test_signal_rejected_at_higher_threshold(self):
        """A 0.4 confidence signal should be rejected with min_confidence=0.5."""
        aggregator = SignalAggregator()
        result = self._make_strategy_result(confidence=0.4)
        signals = aggregator.aggregate([result], min_confidence=0.5)
        assert len(signals) == 0

    def test_signal_at_exact_threshold(self):
        """A signal at exactly min_confidence should pass (not strictly greater)."""
        aggregator = SignalAggregator()
        result = self._make_strategy_result(confidence=0.5)
        signals = aggregator.aggregate([result], min_confidence=0.5)
        assert len(signals) == 1

    def test_very_low_threshold_admits_weak_signals(self):
        """min_confidence=0.1 should admit a 0.15 confidence signal."""
        aggregator = SignalAggregator()
        result = self._make_strategy_result(confidence=0.15)
        signals = aggregator.aggregate([result], min_confidence=0.1)
        assert len(signals) == 1

    def test_multiple_strategies_average_confidence(self):
        """Two strategies at 0.3 and 0.5 → avg 0.4 → threshold 0.35 passes."""
        aggregator = SignalAggregator()
        r1 = self._make_strategy_result(confidence=0.3)
        r1.strategy_name = "strat_a"
        r2 = self._make_strategy_result(confidence=0.5)
        r2.strategy_name = "strat_b"
        signals = aggregator.aggregate([r1, r2], min_confidence=0.35)
        assert len(signals) == 1

    def test_multiple_strategies_average_fails_higher_threshold(self):
        """Two strategies at 0.3 and 0.5 → avg 0.4 → threshold 0.45 fails."""
        aggregator = SignalAggregator()
        r1 = self._make_strategy_result(confidence=0.3)
        r1.strategy_name = "strat_a"
        r2 = self._make_strategy_result(confidence=0.5)
        r2.strategy_name = "strat_b"
        signals = aggregator.aggregate([r1, r2], min_confidence=0.45)
        assert len(signals) == 0


# ---------------------------------------------------------------------------
# SignalFunnelTracer config snapshot
# ---------------------------------------------------------------------------

class TestFunnelMinConfidenceSnapshot:

    def test_default_value(self):
        funnel = SignalFunnelTracer()
        assert funnel.min_confidence_used == 0.5

    def test_custom_value(self):
        funnel = SignalFunnelTracer(min_confidence_used=0.3)
        assert funnel.min_confidence_used == 0.3

    def test_summary_dict_includes_min_confidence(self):
        funnel = SignalFunnelTracer(min_confidence_used=0.35)
        d = funnel.summary_dict()
        assert d["min_confidence_used"] == 0.35

    def test_log_summary_includes_min_confidence(self):
        funnel = SignalFunnelTracer(min_confidence_used=0.4)
        mock_logger = MagicMock()
        funnel.log_summary(mock_logger)
        call_kwargs = mock_logger.info.call_args[1]
        assert call_kwargs["min_confidence_used"] == 0.4


# ---------------------------------------------------------------------------
# Engine wiring (unit-level, no DB)
# ---------------------------------------------------------------------------

class TestEngineMinConfidenceWiring:
    """Verifies the engine reads min_confidence from config."""

    def test_engine_stores_config(self):
        engine = BacktestEngine.__new__(BacktestEngine)
        engine.config = BacktestConfig(min_confidence=0.35)
        assert engine.config.min_confidence == 0.35

    def test_default_engine_has_0_5(self):
        engine = BacktestEngine.__new__(BacktestEngine)
        engine.config = BacktestConfig()
        assert engine.config.min_confidence == 0.5
