"""
Stress tests for Self-Learning Phase 1 integrations.

Tests edge cases and stress scenarios for:
- Project 1.1: Signal Decay Tracker integration
- Project 1.2: Capacity Analyzer integration
- Project 1.3: Unified RegimeService

These tests focus on boundary conditions, failure modes, and real-world stress scenarios.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict
from unittest.mock import AsyncMock, Mock, patch

import numpy as np
import pandas as pd
import pytest

from polytrader.core.types import MarketRegime, RiskRegime, KellyRegime


# =============================================================================
# Project 1.1: Signal Decay Tracker Stress Tests
# =============================================================================


class TestDecayTrackerStress:
    """Stress tests for signal decay tracker integration."""

    @pytest.fixture
    def orchestrator(self):
        """Create RecalibrationOrchestrator with mocked dependencies."""
        from polytrader.orchestration.recalibration_orchestrator import (
            RecalibrationOrchestrator,
        )

        db_mock = Mock()
        db_mock.execute = AsyncMock()
        db_mock.fetch_all = AsyncMock(return_value=[])

        return RecalibrationOrchestrator(database=db_mock)

    def test_all_signals_dead_returns_minimal_weights(self, orchestrator):
        """When all signals are dead, decay-adjusted ICs should be near zero."""
        from polytrader.backtest.signal_decay_tracker import DecayMetrics

        # All factors have dead signals
        for factor in ["momentum", "liquidity", "volatility", "value", "quality"]:
            orchestrator.factor_decay_metrics[factor] = DecayMetrics(
                half_life_days=0.5,  # Extremely short half-life
                decay_rate=0.9,  # 90% decay per day
                initial_ic=0.10,
                current_ic=0.0,
                ic_decay_pct=100.0,
                estimated_death_date=datetime.now(timezone.utc),
                r_squared=0.95,
                decay_status="dead",
            )

        raw_ics = {
            "momentum": 0.15,
            "liquidity": 0.12,
            "volatility": 0.10,
            "value": 0.08,
            "quality": 0.05,
        }

        adjusted = orchestrator.compute_decay_adjusted_ics(raw_ics)

        # All should be penalized by 0.1 factor (dead penalty)
        for factor, adj_ic in adjusted.items():
            assert adj_ic == pytest.approx(raw_ics[factor] * 0.1, rel=0.01)

    def test_mixed_healthy_and_dead_signals(self, orchestrator):
        """Mix of healthy and dead signals should apply correct penalties."""
        from polytrader.backtest.signal_decay_tracker import DecayMetrics

        # Healthy momentum signal
        orchestrator.factor_decay_metrics["momentum"] = DecayMetrics(
            half_life_days=180.0,  # Very long half-life (healthy)
            decay_rate=0.004,
            initial_ic=0.15,
            current_ic=0.12,
            ic_decay_pct=20.0,
            estimated_death_date=None,
            r_squared=0.85,
            decay_status="healthy",
        )

        # Dead liquidity signal
        orchestrator.factor_decay_metrics["liquidity"] = DecayMetrics(
            half_life_days=1.0,
            decay_rate=0.7,
            initial_ic=0.10,
            current_ic=0.0,
            ic_decay_pct=100.0,
            estimated_death_date=datetime.now(timezone.utc),
            r_squared=0.95,
            decay_status="dead",
        )

        raw_ics = {"momentum": 0.10, "liquidity": 0.10}
        adjusted = orchestrator.compute_decay_adjusted_ics(raw_ics)

        # Momentum: min(1.0, 180/90) = 1.0 → no penalty
        assert adjusted["momentum"] == pytest.approx(0.10, rel=0.01)

        # Liquidity: dead → 0.1 penalty
        assert adjusted["liquidity"] == pytest.approx(0.01, rel=0.01)

    def test_empty_decay_metrics_uses_raw_ics(self, orchestrator):
        """No decay data available should use raw ICs unchanged."""
        # No decay metrics set (empty dict)
        assert len(orchestrator.factor_decay_metrics) == 0

        raw_ics = {"momentum": 0.15, "liquidity": 0.12}
        adjusted = orchestrator.compute_decay_adjusted_ics(raw_ics)

        assert adjusted == raw_ics

    def test_critical_signal_penalty(self, orchestrator):
        """Critical signals should also receive 0.1 penalty."""
        from polytrader.backtest.signal_decay_tracker import DecayMetrics

        orchestrator.factor_decay_metrics["momentum"] = DecayMetrics(
            half_life_days=5.0,
            decay_rate=0.14,
            initial_ic=0.10,
            current_ic=0.02,
            ic_decay_pct=80.0,
            estimated_death_date=datetime.now(timezone.utc) + timedelta(days=2),
            r_squared=0.80,
            decay_status="critical",  # Critical status
        )

        raw_ics = {"momentum": 0.20}
        adjusted = orchestrator.compute_decay_adjusted_ics(raw_ics)

        assert adjusted["momentum"] == pytest.approx(0.02, rel=0.01)

    def test_rapid_decay_status_transitions(self, orchestrator):
        """Simulate rapid transitions between decay statuses."""
        from polytrader.backtest.signal_decay_tracker import DecayMetrics

        raw_ics = {"momentum": 0.10}
        results = []

        # Simulate status transitions over time
        statuses = ["healthy", "decaying", "critical", "dead", "healthy"]
        half_lives = [120.0, 45.0, 10.0, 1.0, 150.0]

        for status, half_life in zip(statuses, half_lives):
            orchestrator.factor_decay_metrics["momentum"] = DecayMetrics(
                half_life_days=half_life,
                decay_rate=0.693 / half_life if half_life > 0 else 0.99,
                initial_ic=0.10,
                current_ic=0.05 if status == "healthy" else 0.01,
                ic_decay_pct=50.0 if status == "healthy" else 90.0,
                estimated_death_date=None if status == "healthy" else datetime.now(timezone.utc),
                r_squared=0.85,
                decay_status=status,
            )
            adjusted = orchestrator.compute_decay_adjusted_ics(raw_ics)
            results.append(adjusted["momentum"])

        # Verify transitions make sense
        assert results[0] > results[2]  # Stable > Critical
        assert results[3] < results[0]  # Dead < Stable
        assert results[4] > results[3]  # Recovery > Dead

    def test_negative_ic_handling(self, orchestrator):
        """Negative IC values should be handled correctly."""
        from polytrader.backtest.signal_decay_tracker import DecayMetrics

        orchestrator.factor_decay_metrics["momentum"] = DecayMetrics(
            half_life_days=50.0,
            decay_rate=0.014,
            initial_ic=-0.08,  # Negative initial IC (contrarian signal)
            current_ic=-0.05,
            ic_decay_pct=37.5,
            estimated_death_date=None,
            r_squared=0.75,
            decay_status="decaying",
        )

        raw_ics = {"momentum": -0.05}  # Negative IC (contrarian signal)
        adjusted = orchestrator.compute_decay_adjusted_ics(raw_ics)

        # Should still apply penalty correctly
        expected_penalty = min(1.0, 50.0 / 90.0)
        assert adjusted["momentum"] == pytest.approx(-0.05 * expected_penalty, rel=0.01)


# =============================================================================
# Project 1.2: Capacity Analyzer Stress Tests
# =============================================================================


class TestCapacityAnalyzerStress:
    """Stress tests for capacity analyzer integration in position sizing."""

    @pytest.fixture
    def position_sizer(self):
        """Create AdaptivePositionSizer with mocked dependencies."""
        from polytrader.signals.polymarket.position_sizing import AdaptivePositionSizer
        from polytrader.backtest.capacity_analyzer import CapacityAnalyzer

        capacity_analyzer = Mock(spec=CapacityAnalyzer)
        capacity_analyzer.estimate_market_impact = Mock(return_value=0.005)

        return AdaptivePositionSizer(
            base_size=Decimal("0.05"),
            min_size=Decimal("0.01"),
            max_size=Decimal("0.10"),
            fractional_kelly=0.25,
            max_portfolio_heat=0.25,
            liquidity_threshold=Decimal("10000"),
            capacity_analyzer=capacity_analyzer,
        )

    def test_zero_liquidity_market(self, position_sizer):
        """Zero liquidity should return maximum capacity constraint."""
        factor, constrained, reason = position_sizer.calculate_capacity_factor(
            proposed_size_usd=Decimal("100"),
            market_id="illiquid_market",
            market_liquidity=Decimal("0"),
        )

        # Zero liquidity should force capacity limit of 0
        assert factor == 0.0
        assert constrained is True
        assert "capacity" in reason.lower() or "liquidity" in reason.lower()

    def test_exceeds_daily_capital_limit(self, position_sizer):
        """Trades exceeding daily capital limit should be constrained."""
        # Set daily limit
        position_sizer._daily_capital_limit = Decimal("5000")
        position_sizer._daily_capital_used = Decimal("4800")  # Near limit

        # Use high liquidity to avoid triggering market capacity limit first
        # With capacity analyzer: market_limit = liquidity * 0.01 = 10,000
        # Proposed size 500 < 10,000 so market limit won't trigger
        factor, constrained, reason = position_sizer.calculate_capacity_factor(
            proposed_size_usd=Decimal("500"),
            market_id="market1",
            market_liquidity=Decimal("1000000"),  # High liquidity
        )

        # Only $200 remaining in daily limit
        assert factor < 1.0
        assert constrained is True
        assert "daily" in reason.lower() or "capital" in reason.lower()

    def test_exactly_at_daily_limit(self, position_sizer):
        """Trade exactly at daily limit should be allowed."""
        position_sizer._daily_capital_limit = Decimal("5000")
        position_sizer._daily_capital_used = Decimal("4500")

        factor, constrained, reason = position_sizer.calculate_capacity_factor(
            proposed_size_usd=Decimal("500"),  # Exactly fills limit
            market_id="market1",
            market_liquidity=Decimal("100000"),
        )

        # Should be allowed (factor = 1.0 or only minor adjustment)
        assert factor >= 0.99

    def test_reset_daily_capital_tracking(self, position_sizer):
        """Daily capital should reset properly."""
        position_sizer._daily_capital_limit = Decimal("5000")
        position_sizer._daily_capital_used = Decimal("4999")

        # Reset
        position_sizer.reset_daily_capital()

        assert position_sizer._daily_capital_used == Decimal("0")

    def test_market_capacity_caching(self, position_sizer):
        """Market capacity limits should be cached properly."""
        market_id = "cached_market"

        # First call - should compute
        limit1 = position_sizer.get_market_capacity_limit(
            market_id, Decimal("50000")
        )

        # Second call - should use cache
        limit2 = position_sizer.get_market_capacity_limit(
            market_id, Decimal("50000")
        )

        assert limit1 == limit2
        assert market_id in position_sizer._market_capacity_cache

    def test_very_large_position_request(self, position_sizer):
        """Very large position request should be heavily constrained."""
        factor, constrained, reason = position_sizer.calculate_capacity_factor(
            proposed_size_usd=Decimal("1000000"),  # $1M position
            market_id="market1",
            market_liquidity=Decimal("10000"),  # Only $10k liquidity
        )

        # Should be heavily constrained
        assert factor < 0.1  # At least 90% reduction
        assert constrained is True

    def test_position_size_includes_capacity_constraint(self, position_sizer):
        """Full position size calculation should include capacity constraint."""
        from polytrader.analytics.factors.whale_quality_scorer import WhaleQualityMetrics

        # Create whale quality metrics (mock high-quality whale)
        whale_quality = WhaleQualityMetrics(
            whale_address="0xtest",
            overall_quality_score=0.85,
            recent_win_rate_score=0.80,
            sharpe_ratio_score=0.90,
            market_expertise_score=0.85,
            conviction_score=0.80,
            timing_accuracy_score=0.75,
            win_rate_30d=0.65,
            win_rate_90d=0.60,
            sharpe_ratio=2.5,
            total_trades=100,
            profitable_trades=65,
            avg_position_size=Decimal("1000"),
            recent_pnl_30d=Decimal("5000"),
            recent_pnl_90d=Decimal("12000"),
            tier="elite",
            calculated_at=datetime.now(timezone.utc),
            lookback_days=90,
        )

        # Large signal strength but low liquidity
        result = position_sizer.calculate_position_size(
            signal_strength=0.75,  # Good signal
            whale_quality=whale_quality,
            market_liquidity=Decimal("5000"),  # Low liquidity
            current_portfolio_value=Decimal("100000"),
            current_exposure=0.0,
            market_correlation=0.0,
            market_id="test_market",
        )

        # Should be capacity constrained due to low liquidity
        assert result.capacity_constrained is True
        assert result.capacity_factor < 1.0

    def test_capacity_with_no_analyzer(self):
        """Without capacity analyzer, should use default behavior."""
        from polytrader.signals.polymarket.position_sizing import AdaptivePositionSizer

        # No capacity analyzer
        sizer = AdaptivePositionSizer(
            base_size=Decimal("0.05"),
            min_size=Decimal("0.01"),
            max_size=Decimal("0.10"),
            fractional_kelly=0.25,
            max_portfolio_heat=0.25,
            liquidity_threshold=Decimal("10000"),
            capacity_analyzer=None,
        )

        factor, constrained, reason = sizer.calculate_capacity_factor(
            proposed_size_usd=Decimal("100"),
            market_id="market1",
            market_liquidity=Decimal("10000"),
        )

        # Should return no constraint
        assert factor == 1.0
        assert constrained is False


# =============================================================================
# Project 1.3: RegimeService Stress Tests
# =============================================================================


class TestRegimeServiceStress:
    """Stress tests for unified RegimeService."""

    @pytest.fixture
    def regime_service(self):
        """Create RegimeService instance."""
        from polytrader.core.regime_service import RegimeService

        return RegimeService(
            database=None,
            stability_minutes=5.0,  # Shorter for testing
            stability_count=2,  # Lower for testing
            lookback_hours=24,
        )

    def test_rapid_regime_oscillation(self, regime_service):
        """Rapid regime changes should be filtered by stability layer."""
        # Simulate rapid oscillation between regimes
        prices_trending = pd.DataFrame({
            "close": [0.5 + i * 0.02 for i in range(50)]
        })
        prices_volatile = pd.DataFrame({
            "close": [0.5 + np.random.normal(0, 0.1) for _ in range(50)]
        })

        results = []
        for i in range(10):
            if i % 2 == 0:
                state = regime_service.update_from_prices(prices_trending)
            else:
                state = regime_service.update_from_prices(prices_volatile)
            results.append(state.market_regime)

        # Stability filter should prevent rapid switching
        # Count regime changes
        changes = sum(1 for i in range(1, len(results)) if results[i] != results[i-1])

        # Should have fewer changes than oscillations due to stability filter
        assert changes < 8  # Some filtering occurred

    def test_stability_filter_confirmation(self, regime_service):
        """Regime change should only be confirmed after stability criteria met."""
        # Set initial regime
        prices_normal = pd.DataFrame({"close": [0.5] * 50})
        regime_service.update_from_prices(prices_normal)
        initial_regime = regime_service.get_current_regime()

        # Create volatile prices
        np.random.seed(42)
        prices_volatile = pd.DataFrame({
            "close": 0.5 + np.cumsum(np.random.normal(0, 0.05, 50))
        })

        # First update - should NOT change regime (not stable yet)
        with patch('polytrader.core.regime_service.datetime') as mock_dt:
            mock_dt.utcnow.return_value = datetime(2024, 1, 1, 12, 0, 0)
            regime_service.update_from_prices(prices_volatile)

        # Regime should still be initial (candidate not confirmed)
        assert regime_service.get_current_regime() == initial_regime

    def test_per_market_regime_tracking(self, regime_service):
        """Different markets should have independent regime states."""
        prices_trending = pd.DataFrame({
            "close": [0.5 + i * 0.01 for i in range(50)]
        })
        prices_volatile = pd.DataFrame({
            "close": [0.5 + np.random.normal(0, 0.05) for _ in range(50)]
        })

        # Update different markets with different conditions
        state_a = regime_service.update_from_prices(prices_trending, market_id="market_a")
        state_b = regime_service.update_from_prices(prices_volatile, market_id="market_b")

        # Retrieve per-market states
        market_a_state = regime_service.get_market_state("market_a")
        market_b_state = regime_service.get_market_state("market_b")

        assert market_a_state is not None
        assert market_b_state is not None
        # Could be different regimes based on price patterns
        assert market_a_state.volatility != market_b_state.volatility

    def test_empty_price_data(self, regime_service):
        """Empty price data should be handled gracefully."""
        empty_df = pd.DataFrame({"close": []})

        # Should handle gracefully - return stable/default regime
        state = regime_service.update_from_prices(empty_df)

        # Should still return a valid state
        assert state is not None
        assert state.market_regime is not None

    def test_regime_adjustments_all_regimes(self, regime_service):
        """All market regimes should have defined adjustments."""
        for regime in MarketRegime:
            adjustments = regime_service.get_regime_adjustments(regime)

            # All adjustments should have valid values
            assert 0.0 <= adjustments.position_scale <= 2.0
            assert 0.0 <= adjustments.kelly_fraction <= 1.0
            assert adjustments.momentum_weight >= 0.0
            assert adjustments.liquidity_weight >= 0.0
            assert adjustments.volatility_weight >= 0.0

            # Weights should sum to approximately 1.0
            total_weight = (
                adjustments.momentum_weight +
                adjustments.liquidity_weight +
                adjustments.volatility_weight
            )
            assert 0.9 <= total_weight <= 1.1

    def test_crisis_regime_reduces_exposure(self, regime_service):
        """Crisis regime should dramatically reduce position sizing."""
        normal_adj = regime_service.get_regime_adjustments(MarketRegime.NORMAL)
        crisis_adj = regime_service.get_regime_adjustments(MarketRegime.CRISIS)

        # Crisis should have lower position scale
        assert crisis_adj.position_scale < normal_adj.position_scale

        # Crisis should have lower Kelly fraction
        assert crisis_adj.kelly_fraction < normal_adj.kelly_fraction

        # Significant reduction expected
        assert crisis_adj.position_scale <= 0.5
        assert crisis_adj.kelly_fraction <= 0.10

    def test_get_factor_weights_consistency(self, regime_service):
        """Factor weights should be consistent with regime adjustments."""
        # Set a regime first
        prices = pd.DataFrame({"close": [0.5] * 50})
        regime_service.update_from_prices(prices)

        weights = regime_service.get_factor_weights()
        adjustments = regime_service.get_regime_adjustments()

        assert weights["momentum"] == adjustments.momentum_weight
        assert weights["liquidity"] == adjustments.liquidity_weight
        assert weights["volatility"] == adjustments.volatility_weight

    def test_regime_mappings_to_risk_and_kelly(self, regime_service):
        """Market regime should map correctly to risk and Kelly regimes."""
        # Create price data that triggers specific regime
        trending_prices = pd.DataFrame({
            "close": [0.3 + i * 0.01 for i in range(100)]
        })

        state = regime_service.update_from_prices(trending_prices)

        # State should have all three regime types
        assert state.market_regime is not None
        assert state.risk_regime is not None
        assert state.kelly_regime is not None

        # Risk regime should be consistent with market regime
        if state.market_regime == MarketRegime.CRISIS:
            assert state.risk_regime == RiskRegime.CRISIS
            assert state.kelly_regime == KellyRegime.CRISIS

    def test_high_volatility_detection(self, regime_service):
        """High volatility in price data should be detected."""
        np.random.seed(123)
        volatile_prices = pd.DataFrame({
            "close": 0.5 + np.cumsum(np.random.normal(0, 0.08, 100))
        })

        state = regime_service.update_from_prices(volatile_prices)

        # Should have elevated volatility
        assert state.volatility > 0.1

    def test_concurrent_global_and_market_updates(self, regime_service):
        """Global and per-market updates should not interfere."""
        prices = pd.DataFrame({"close": [0.5 + i * 0.005 for i in range(50)]})

        # Update global
        global_state = regime_service.update_from_prices(prices)

        # Update per-market
        market_state = regime_service.update_from_prices(prices, market_id="market_x")

        # Global state should be unchanged
        assert regime_service.get_current_state() is not None
        assert regime_service.get_market_state("market_x") is not None

        # They should be independent objects
        assert regime_service.get_current_state() is not regime_service.get_market_state("market_x")


# =============================================================================
# Integration Stress Tests - All Projects Together
# =============================================================================


class TestIntegrationStress:
    """Stress tests for all Phase 1 projects working together."""

    def test_full_recalibration_cycle_with_decay_and_capacity(self):
        """Full recalibration with decay-adjusted ICs and capacity limits."""
        from polytrader.orchestration.recalibration_orchestrator import (
            RecalibrationOrchestrator,
        )
        from polytrader.backtest.signal_decay_tracker import DecayMetrics

        # Setup orchestrator with decay metrics
        db_mock = Mock()
        db_mock.execute = AsyncMock()
        db_mock.fetch_all = AsyncMock(return_value=[])

        orchestrator = RecalibrationOrchestrator(database=db_mock)

        # Add mixed decay metrics
        orchestrator.factor_decay_metrics["momentum"] = DecayMetrics(
            half_life_days=120.0,  # Healthy
            decay_rate=0.006,
            initial_ic=0.12,
            current_ic=0.10,
            ic_decay_pct=17.0,
            estimated_death_date=None,
            r_squared=0.85,
            decay_status="healthy",
        )
        orchestrator.factor_decay_metrics["liquidity"] = DecayMetrics(
            half_life_days=15.0,  # Decaying
            decay_rate=0.046,
            initial_ic=0.10,
            current_ic=0.03,
            ic_decay_pct=70.0,
            estimated_death_date=datetime.now(timezone.utc) + timedelta(days=10),
            r_squared=0.75,
            decay_status="decaying",
        )

        # Compute decay-adjusted ICs
        raw_ics = {"momentum": 0.12, "liquidity": 0.10}
        adjusted_ics = orchestrator.compute_decay_adjusted_ics(raw_ics)

        # Verify momentum is preserved, liquidity is reduced
        assert adjusted_ics["momentum"] > adjusted_ics["liquidity"]

    def test_regime_affects_position_sizing(self):
        """Regime changes should affect position sizing through adjustments."""
        from polytrader.core.regime_service import RegimeService

        service = RegimeService(database=None)

        # Simulate crisis regime
        crisis_adj = service.get_regime_adjustments(MarketRegime.CRISIS)
        normal_adj = service.get_regime_adjustments(MarketRegime.NORMAL)

        # In crisis, position scale should be lower
        crisis_scale = crisis_adj.position_scale
        normal_scale = normal_adj.position_scale

        assert crisis_scale < normal_scale
        assert crisis_scale <= 0.5  # At least 50% reduction in crisis

    def test_stress_scenario_market_crash(self):
        """Simulate market crash affecting all components."""
        from polytrader.core.regime_service import RegimeService
        from polytrader.backtest.signal_decay_tracker import DecayMetrics

        # During crash: high volatility, signals decaying, low liquidity
        regime_service = RegimeService(database=None)

        # Crash prices - high volatility downtrend
        np.random.seed(456)
        crash_prices = pd.DataFrame({
            "close": [1.0 - i * 0.02 - abs(np.random.normal(0, 0.05))
                      for i in range(100)]
        })

        state = regime_service.update_from_prices(crash_prices)

        # Should detect elevated volatility
        assert state.volatility > 0.05

        # Position scale should be reduced
        adjustments = regime_service.get_regime_adjustments(state.market_regime)
        assert adjustments.position_scale <= 1.0

    def test_recovery_scenario_after_crash(self):
        """System should recover appropriately after market stabilizes."""
        from polytrader.core.regime_service import RegimeService

        regime_service = RegimeService(
            database=None,
            stability_minutes=0.0,  # Disable stability filter for test
            stability_count=1,
        )

        # First: crash
        crash_prices = pd.DataFrame({
            "close": [1.0 - i * 0.02 for i in range(50)]
        })
        crash_state = regime_service.update_from_prices(crash_prices)

        # Then: recovery (stable prices)
        stable_prices = pd.DataFrame({
            "close": [0.5 + np.random.normal(0, 0.002) for _ in range(100)]
        })
        recovery_state = regime_service.update_from_prices(stable_prices)

        # Volatility should decrease
        assert recovery_state.volatility < crash_state.volatility


# =============================================================================
# Performance Stress Tests
# =============================================================================


class TestPerformanceStress:
    """Performance tests for the integrated components."""

    def test_decay_adjustment_performance_many_factors(self):
        """Decay adjustment should handle many factors efficiently."""
        from polytrader.orchestration.recalibration_orchestrator import (
            RecalibrationOrchestrator,
        )
        from polytrader.backtest.signal_decay_tracker import DecayMetrics
        import time

        db_mock = Mock()
        db_mock.execute = AsyncMock()
        db_mock.fetch_all = AsyncMock(return_value=[])

        orchestrator = RecalibrationOrchestrator(database=db_mock)

        # Add 100 factors
        for i in range(100):
            orchestrator.factor_decay_metrics[f"factor_{i}"] = DecayMetrics(
                half_life_days=float(30 + i),
                decay_rate=0.02,
                initial_ic=0.10,
                current_ic=0.08,
                ic_decay_pct=20.0,
                estimated_death_date=None,
                r_squared=0.80,
                decay_status="healthy",
            )

        raw_ics = {f"factor_{i}": 0.10 for i in range(100)}

        start = time.time()
        adjusted = orchestrator.compute_decay_adjusted_ics(raw_ics)
        elapsed = time.time() - start

        # Should complete quickly (< 100ms)
        assert elapsed < 0.1
        assert len(adjusted) == 100

    def test_regime_service_rapid_updates(self):
        """RegimeService should handle rapid updates efficiently."""
        from polytrader.core.regime_service import RegimeService
        import time

        service = RegimeService(database=None)
        prices = pd.DataFrame({"close": [0.5 + i * 0.001 for i in range(100)]})

        start = time.time()
        for _ in range(100):
            service.update_from_prices(prices)
        elapsed = time.time() - start

        # 100 updates should complete in < 5 seconds
        assert elapsed < 5.0

    def test_capacity_calculation_performance(self):
        """Capacity calculations should be fast."""
        from polytrader.signals.polymarket.position_sizing import AdaptivePositionSizer
        import time

        sizer = AdaptivePositionSizer(
            base_size=Decimal("0.05"),
            min_size=Decimal("0.01"),
            max_size=Decimal("0.10"),
            fractional_kelly=0.25,
            max_portfolio_heat=0.25,
            liquidity_threshold=Decimal("10000"),
            capacity_analyzer=None,
        )

        start = time.time()
        for i in range(1000):
            sizer.calculate_capacity_factor(
                proposed_size_usd=Decimal("100"),
                market_id=f"market_{i % 50}",  # 50 unique markets
                market_liquidity=Decimal("10000"),
            )
        elapsed = time.time() - start

        # 1000 calculations should complete in < 1 second
        assert elapsed < 1.0
