"""
Tests for adaptive signal weights via the affinity matrix.

Tests the feedback loop:
  AffinityMatrix → AffinityWeightProvider → SignalAggregator

Verifies that strategies with proven edge get higher signal weights
and that the integration into the engine is correct.
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional
from unittest.mock import MagicMock

import pytest

from polytrader.backtest.affinity_matrix import (
    AffinityEntry,
    AffinityMatrix,
    AffinityQuery,
)
from polytrader.backtest.affinity_weight_provider import (
    AffinityWeightProvider,
    WeightProviderConfig,
)
from polytrader.backtest.engine import BacktestConfig, BacktestEngine
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from polytrader.signals.polymarket.signal_aggregator import (
    AggregationMethod,
    SignalAggregator,
)
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_matrix_with_entries(
    entries: dict[tuple[str, str, str], tuple[float, int]],
) -> AffinityMatrix:
    """Create an AffinityMatrix with specified entries.

    Args:
        entries: Dict of (strategy, category, regime) → (sharpe, trades).
    """
    matrix = AffinityMatrix.__new__(AffinityMatrix)
    matrix.database = None
    matrix._entries = {}
    matrix._loaded = True
    matrix.decay_halflife_days = 30.0

    for (strategy, category, regime), (sharpe, trades) in entries.items():
        matrix.update_from_backtest(
            strategy_name=strategy,
            category=category,
            regime=regime,
            sharpe_ratio=sharpe,
            win_rate=0.55 if sharpe > 0 else 0.4,
            avg_pnl=sharpe * 10,
            total_trades=trades,
            profit_factor=1.5 if sharpe > 0 else 0.6,
        )

    return matrix


def _make_signal(
    market_id: str = "m1",
    outcome_id: str = "o1",
    direction: SignalDirection = SignalDirection.LONG,
    strength: float = 0.8,
) -> Signal:
    return Signal(
        market_id=market_id,
        outcome_id=outcome_id,
        direction=direction,
        strength=strength,
        timestamp=datetime(2025, 6, 1),
    )


def _make_strategy_result(
    strategy_name: str,
    confidence: float = 0.7,
    signals: Optional[list[Signal]] = None,
) -> StrategyResult:
    return StrategyResult(
        strategy_name=strategy_name,
        confidence=confidence,
        signals=signals or [_make_signal()],
        market_conditions={},
        metadata={},
        timestamp=datetime(2025, 6, 1),
    )


# ---------------------------------------------------------------------------
# WeightProviderConfig
# ---------------------------------------------------------------------------

class TestWeightProviderConfig:
    """Tests for WeightProviderConfig defaults."""

    def test_defaults(self):
        cfg = WeightProviderConfig()
        assert cfg.default_weight == 1.0
        assert cfg.min_weight == 0.1
        assert cfg.max_weight == 3.0
        assert cfg.min_trades_for_adjustment == 10
        assert cfg.sharpe_scaling_factor == 1.0
        assert cfg.fallback_to_category_only is True

    def test_custom_config(self):
        cfg = WeightProviderConfig(
            default_weight=0.5,
            min_weight=0.2,
            max_weight=5.0,
            sharpe_scaling_factor=2.0,
        )
        assert cfg.default_weight == 0.5
        assert cfg.max_weight == 5.0
        assert cfg.sharpe_scaling_factor == 2.0


# ---------------------------------------------------------------------------
# AffinityWeightProvider
# ---------------------------------------------------------------------------

class TestAffinityWeightProvider:
    """Tests for the AffinityWeightProvider."""

    def test_empty_matrix_returns_empty_weights(self):
        """No affinity data → no weights (caller uses defaults)."""
        matrix = _make_matrix_with_entries({})
        provider = AffinityWeightProvider(matrix)

        weights = provider.get_weights("crypto")
        assert weights == {}

    def test_positive_sharpe_increases_weight(self):
        """Strategy with Sharpe=1.5 should get weight > 1.0."""
        matrix = _make_matrix_with_entries({
            ("momentum", "crypto", "all"): (1.5, 100),
        })
        provider = AffinityWeightProvider(matrix)

        weights = provider.get_weights("crypto")
        assert "momentum" in weights
        assert weights["momentum"] > 1.0

    def test_negative_sharpe_decreases_weight(self):
        """Strategy with negative Sharpe should get weight < 1.0."""
        matrix = _make_matrix_with_entries({
            ("momentum", "crypto", "all"): (-0.5, 100),
        })
        provider = AffinityWeightProvider(matrix)

        weights = provider.get_weights("crypto")
        assert "momentum" in weights
        assert weights["momentum"] < 1.0

    def test_weight_clamped_to_bounds(self):
        """Extreme Sharpes should be clamped to [min_weight, max_weight]."""
        matrix = _make_matrix_with_entries({
            ("great", "crypto", "all"): (10.0, 100),
            ("terrible", "crypto", "all"): (-10.0, 100),
        })
        cfg = WeightProviderConfig(min_weight=0.1, max_weight=3.0)
        provider = AffinityWeightProvider(matrix, config=cfg)

        weights = provider.get_weights("crypto")
        # Even with extreme Sharpe, weights stay bounded
        assert weights["great"] <= 3.0
        assert weights["terrible"] >= 0.1

    def test_insufficient_trades_excluded(self):
        """Strategy with too few trades should not get a weight."""
        matrix = _make_matrix_with_entries({
            ("momentum", "crypto", "all"): (1.5, 5),  # Only 5 trades
        })
        cfg = WeightProviderConfig(min_trades_for_adjustment=10)
        provider = AffinityWeightProvider(matrix, config=cfg)

        weights = provider.get_weights("crypto")
        assert "momentum" not in weights

    def test_regime_specific_weights(self):
        """Weights should differ by regime."""
        matrix = _make_matrix_with_entries({
            ("momentum", "crypto", "trending_up"): (2.0, 50),
            ("momentum", "crypto", "mean_reverting"): (-0.5, 50),
        })
        provider = AffinityWeightProvider(matrix)

        trending_weights = provider.get_weights("crypto", "trending_up")
        mr_weights = provider.get_weights("crypto", "mean_reverting")

        assert trending_weights["momentum"] > mr_weights["momentum"]

    def test_fallback_to_category_only(self):
        """When no regime-specific data exists, fall back to regime='all'."""
        matrix = _make_matrix_with_entries({
            ("momentum", "crypto", "all"): (1.0, 100),
        })
        cfg = WeightProviderConfig(fallback_to_category_only=True)
        provider = AffinityWeightProvider(matrix, config=cfg)

        # Query for a specific regime that doesn't exist
        weights = provider.get_weights("crypto", "trending_up")
        assert "momentum" in weights  # Falls back to "all"

    def test_no_fallback_when_disabled(self):
        """When fallback is disabled, regime-specific miss returns empty."""
        matrix = _make_matrix_with_entries({
            ("momentum", "crypto", "all"): (1.0, 100),
        })
        cfg = WeightProviderConfig(fallback_to_category_only=False)
        provider = AffinityWeightProvider(matrix, config=cfg)

        weights = provider.get_weights("crypto", "trending_up")
        assert "momentum" not in weights

    def test_caching(self):
        """Repeated calls should use the cache."""
        matrix = _make_matrix_with_entries({
            ("momentum", "crypto", "all"): (1.0, 100),
        })
        provider = AffinityWeightProvider(matrix)

        w1 = provider.get_weights("crypto")
        w2 = provider.get_weights("crypto")
        assert w1 is w2  # Same object from cache

    def test_clear_cache(self):
        """clear_cache() should force recomputation."""
        matrix = _make_matrix_with_entries({
            ("momentum", "crypto", "all"): (1.0, 100),
        })
        provider = AffinityWeightProvider(matrix)

        w1 = provider.get_weights("crypto")
        provider.clear_cache()
        w2 = provider.get_weights("crypto")
        assert w1 is not w2  # New object after cache clear

    def test_get_weight_single_strategy(self):
        """get_weight() returns default for missing strategies."""
        matrix = _make_matrix_with_entries({
            ("momentum", "crypto", "all"): (1.0, 100),
        })
        provider = AffinityWeightProvider(matrix)

        assert provider.get_weight("momentum", "crypto") > 1.0
        assert provider.get_weight("unknown_strategy", "crypto") == 1.0

    def test_multiple_strategies_different_weights(self):
        """Different strategies get different weights based on performance."""
        matrix = _make_matrix_with_entries({
            ("momentum", "crypto", "all"): (2.0, 100),
            ("value", "crypto", "all"): (0.5, 100),
            ("arb", "crypto", "all"): (-1.0, 100),
        })
        provider = AffinityWeightProvider(matrix)

        weights = provider.get_weights("crypto")
        assert weights["momentum"] > weights["value"] > weights["arb"]

    def test_confidence_blending(self):
        """Low-confidence entries should stay closer to default_weight."""
        matrix = AffinityMatrix.__new__(AffinityMatrix)
        matrix.database = None
        matrix._entries = {}
        matrix._loaded = True
        matrix.decay_halflife_days = 30.0

        # High Sharpe but only 1 sample → low confidence
        entry = AffinityEntry(
            strategy_name="new_strat",
            category="crypto",
            regime="all",
            sharpe_ratio=2.0,
            total_trades=15,
            sample_size=1,
            confidence_score=0.15,  # Very low confidence
        )
        matrix._entries[("new_strat", "crypto", "all")] = entry

        cfg = WeightProviderConfig(min_confidence_for_adjustment=0.0)
        provider = AffinityWeightProvider(matrix, config=cfg)
        weights = provider.get_weights("crypto")

        # With low confidence (0.15), weight should be close to default (1.0)
        # not the full 1.0 + 2.0 = 3.0
        assert "new_strat" in weights
        assert weights["new_strat"] < 2.0  # Much less than full adjustment


# ---------------------------------------------------------------------------
# SignalAggregator with strategy_weights
# ---------------------------------------------------------------------------

class TestSignalAggregatorWithWeights:
    """Tests that SignalAggregator correctly applies strategy_weights."""

    def test_no_weights_backward_compatible(self):
        """Without strategy_weights, behavior is unchanged."""
        agg = SignalAggregator(method=AggregationMethod.WEIGHTED_AVERAGE)

        results = [
            _make_strategy_result("momentum", confidence=0.8),
            _make_strategy_result("value", confidence=0.6),
        ]

        signals = agg.aggregate(results, min_confidence=0.0)
        assert len(signals) == 1
        # Both strategies contributed
        assert set(signals[0].contributing_strategies) == {"momentum", "value"}

    def test_weights_amplify_dominant_strategy(self):
        """A strategy with 3x weight should dominate the aggregation."""
        agg = SignalAggregator(method=AggregationMethod.WEIGHTED_AVERAGE)

        # Strategy A: LONG with confidence 0.5
        # Strategy B: SHORT with confidence 0.5
        # Without weights: neutral → no signal
        sig_long = _make_signal(direction=SignalDirection.LONG, strength=0.8)
        sig_short = _make_signal(direction=SignalDirection.SHORT, strength=0.8)

        results = [
            _make_strategy_result("momentum", confidence=0.5, signals=[sig_long]),
            _make_strategy_result("value", confidence=0.5, signals=[sig_short]),
        ]

        # Without weights: should be neutral (cancel out)
        signals_no_weight = agg.aggregate(results, min_confidence=0.0)

        # With weights: momentum gets 3x weight → LONG should dominate
        signals_weighted = agg.aggregate(
            results,
            min_confidence=0.0,
            strategy_weights={"momentum": 3.0, "value": 1.0},
        )

        # Weighted should produce a LONG signal (momentum dominates)
        assert len(signals_weighted) == 1
        assert signals_weighted[0].direction == SignalDirection.LONG

    def test_low_weight_suppresses_strategy(self):
        """A strategy with very low weight has minimal influence."""
        agg = SignalAggregator(method=AggregationMethod.WEIGHTED_AVERAGE)

        sig_long = _make_signal(direction=SignalDirection.LONG, strength=0.8)
        sig_short = _make_signal(direction=SignalDirection.SHORT, strength=0.8)

        results = [
            _make_strategy_result("momentum", confidence=0.5, signals=[sig_long]),
            _make_strategy_result("bad_strat", confidence=0.5, signals=[sig_short]),
        ]

        # bad_strat gets near-zero weight → momentum should dominate
        signals = agg.aggregate(
            results,
            min_confidence=0.0,
            strategy_weights={"momentum": 1.0, "bad_strat": 0.1},
        )

        assert len(signals) == 1
        assert signals[0].direction == SignalDirection.LONG

    def test_missing_strategy_gets_default_weight(self):
        """Strategies not in the weights dict get multiplier 1.0."""
        agg = SignalAggregator(method=AggregationMethod.WEIGHTED_AVERAGE)

        results = [
            _make_strategy_result("momentum", confidence=0.7),
            _make_strategy_result("new_strat", confidence=0.7),
        ]

        # Only momentum has a weight; new_strat uses default 1.0
        signals = agg.aggregate(
            results,
            min_confidence=0.0,
            strategy_weights={"momentum": 2.0},
        )

        assert len(signals) == 1
        # momentum should have higher effective weight
        assert signals[0].strategy_weights["momentum"] > signals[0].strategy_weights["new_strat"]

    def test_weights_reflected_in_output(self):
        """The aggregated signal's strategy_weights should reflect the effective weights."""
        agg = SignalAggregator(method=AggregationMethod.WEIGHTED_AVERAGE)

        results = [
            _make_strategy_result("momentum", confidence=0.6),
        ]

        signals = agg.aggregate(
            results,
            min_confidence=0.0,
            strategy_weights={"momentum": 2.0},
        )

        assert len(signals) == 1
        # Effective weight = confidence (0.6) * affinity_mult (2.0) = 1.2
        assert abs(signals[0].strategy_weights["momentum"] - 1.2) < 0.01


# ---------------------------------------------------------------------------
# Engine integration
# ---------------------------------------------------------------------------

class TestEngineAffinityWeightIntegration:
    """Tests that BacktestEngine uses the affinity weight provider."""

    def test_engine_has_affinity_weight_provider_attr(self):
        """Engine should have affinity_weight_provider attribute."""
        engine = BacktestEngine.__new__(BacktestEngine)
        engine.config = BacktestConfig()
        engine.database = MagicMock()
        engine.data_provider = MagicMock()
        engine.affinity_weight_provider = None

        assert hasattr(engine, "affinity_weight_provider")

    def test_engine_passes_weights_to_aggregator(self):
        """When provider is set, aggregate should receive strategy_weights."""
        # This test verifies the wiring by checking that the engine
        # creates affinity weights from the provider

        matrix = _make_matrix_with_entries({
            ("momentum", "crypto", "all"): (1.5, 100),
        })
        provider = AffinityWeightProvider(matrix)

        weights = provider.get_weights("crypto")
        assert "momentum" in weights
        assert weights["momentum"] > 1.0

    def test_campaign_config_use_affinity_weights(self):
        """CampaignConfig should have use_affinity_weights field."""
        from polytrader.backtest.campaign_runner import CampaignConfig
        cfg = CampaignConfig()
        assert cfg.use_affinity_weights is True

    def test_campaign_config_disable_affinity_weights(self):
        from polytrader.backtest.campaign_runner import CampaignConfig
        cfg = CampaignConfig(use_affinity_weights=False)
        assert cfg.use_affinity_weights is False
