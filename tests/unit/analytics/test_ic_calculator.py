"""
Tests for IC Calculator and related analytics components.
"""

import pytest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from polytrader.analytics.ic_calculator import (
    ICCalculator,
    ICAnalysis,
    TradeOutcome,
    SignalOutcomePair,
)
from polytrader.analytics.rolling_ic_tracker import RollingICTracker
from polytrader.analytics.strategy_selector import DynamicStrategySelector, StrategyStatus
from polytrader.analytics.weight_allocator import StrategyWeightAllocator


class TestICCalculator:
    """Tests for IC Calculator."""
    
    def test_perfect_positive_correlation(self):
        """Test IC with perfect positive correlation."""
        calc = ICCalculator(min_samples=3)
        
        # Create signals with increasing strength (capped at 1.0)
        signals = [
            Signal(
                market_id=f"market_{i}",
                outcome_id="yes",
                timestamp=datetime.now(timezone.utc),
                direction=SignalDirection.LONG,
                strength=min(0.1 * i, 1.0),  # 0.1, 0.2, ... 1.0
                source="test_strategy",
            )
            for i in range(1, 11)
        ]
        
        # Create outcomes with increasing returns (perfect correlation)
        outcomes = [
            TradeOutcome(
                market_id=f"market_{i}",
                signal_timestamp=signal.timestamp,
                entry_price=0.5,
                exit_price=0.5 + 0.05 * i,  # Increasing returns
                return_pct=0.05 * i,
                pnl=50.0 * i,
                exit_timestamp=datetime.now(timezone.utc),
                strategy_name="test_strategy",
            )
            for i, signal in enumerate(signals, 1)
        ]
        
        # Calculate IC
        ic_analysis = calc.calculate_ic(
            strategy_name="test_strategy",
            signals=signals,
            outcomes=outcomes[:len(signals)],
            lookback_days=30,
        )
        
        # Should have high IC (close to 1.0)
        assert ic_analysis.ic > 0.90, f"IC={ic_analysis.ic} should be close to 1.0"
        assert ic_analysis.status == "STRONG"
        assert ic_analysis.is_significant()
    
    def test_negative_correlation(self):
        """Test IC with negative correlation (predicting wrong direction)."""
        calc = ICCalculator(min_samples=3)
        
        # Create signals with increasing strength (capped at 1.0)
        signals = [
            Signal(
                market_id=f"market_{i}",
                outcome_id="yes",
                timestamp=datetime.now(timezone.utc),
                direction=SignalDirection.LONG,
                strength=min(0.1 * i, 1.0),
                source="bad_strategy",
            )
            for i in range(1, 11)
        ]
        
        # Create outcomes with DECREASING returns (negative correlation)
        outcomes = [
            TradeOutcome(
                market_id=f"market_{i}",
                signal_timestamp=signal.timestamp,
                entry_price=0.5,
                exit_price=0.5 - 0.05 * i,  # Decreasing returns
                return_pct=-0.05 * i,
                pnl=-50.0 * i,
                exit_timestamp=datetime.now(timezone.utc),
                strategy_name="bad_strategy",
            )
            for i, signal in enumerate(signals, 1)
        ]
        
        # Calculate IC
        ic_analysis = calc.calculate_ic(
            strategy_name="bad_strategy",
            signals=signals,
            outcomes=outcomes[:len(signals)],
            lookback_days=30,
        )
        
        # Should have negative IC
        assert ic_analysis.ic < 0, f"IC={ic_analysis.ic} should be negative"
        assert ic_analysis.status == "NEGATIVE"
    
    def test_insufficient_data(self):
        """Test IC with insufficient data."""
        calc = ICCalculator(min_samples=50)
        
        # Only 5 signals (below min_samples=50)
        signals = [
            Signal(
                market_id=f"market_{i}",
                outcome_id="yes",
                timestamp=datetime.now(timezone.utc),
                direction=SignalDirection.LONG,
                strength=0.5,
                source="new_strategy",
            )
            for i in range(5)
        ]
        
        outcomes = [
            TradeOutcome(
                market_id=f"market_{i}",
                signal_timestamp=signal.timestamp,
                entry_price=0.5,
                exit_price=0.6,
                return_pct=0.20,
                pnl=100.0,
                exit_timestamp=datetime.now(timezone.utc),
                strategy_name="new_strategy",
            )
            for i, signal in enumerate(signals)
        ]
        
        ic_analysis = calc.calculate_ic(
            strategy_name="new_strategy",
            signals=signals,
            outcomes=outcomes,
            lookback_days=30,
        )
        
        assert ic_analysis.status == "INSUFFICIENT_DATA"
        assert ic_analysis.num_signals < calc.min_samples


class TestRollingICTracker:
    """Tests for Rolling IC Tracker."""
    
    def test_rolling_ic_multiple_windows(self):
        """Test rolling IC calculation across multiple windows."""
        calc = ICCalculator(min_samples=3)
        tracker = RollingICTracker(calc, windows=[30, 90])
        
        # Create signals
        signals = [
            Signal(
                market_id=f"market_{i}",
                outcome_id="yes",
                timestamp=datetime.now(timezone.utc) - timedelta(days=i),  # Spread over time
                direction=SignalDirection.LONG,
                strength=0.5,
                source="test_strategy",
            )
            for i in range(50)
        ]
        
        outcomes = [
            TradeOutcome(
                market_id=f"market_{i}",
                signal_timestamp=signal.timestamp,
                entry_price=0.5,
                exit_price=0.55,
                return_pct=0.10,
                pnl=50.0,
                exit_timestamp=signal.timestamp + timedelta(hours=1),
                strategy_name="test_strategy",
            )
            for i, signal in enumerate(signals)
        ]
        
        # Calculate rolling IC
        rolling_ic = tracker.calculate_rolling_ic(
            strategy_name="test_strategy",
            signals=signals,
            outcomes=outcomes,
        )
        
        assert 30 in rolling_ic
        assert 90 in rolling_ic
        assert isinstance(rolling_ic[30], ICAnalysis)
        assert isinstance(rolling_ic[90], ICAnalysis)
    
    def test_detect_regime_change(self):
        """Test regime change detection."""
        calc = ICCalculator(min_samples=3)
        tracker = RollingICTracker(calc)
        
        # Create fake rolling IC with significant difference
        rolling_ic = {
            30: ICAnalysis(
                strategy_name="test",
                ic=0.15,  # Recent IC higher
                ic_pvalue=0.01,
                num_signals=50,
                time_period_days=30,
                mean_return=0.05,
                win_rate=0.60,
                sharpe_ratio=1.2,
                status="STRONG",
            ),
            90: ICAnalysis(
                strategy_name="test",
                ic=0.03,  # Long-term IC lower
                ic_pvalue=0.03,
                num_signals=100,
                time_period_days=90,
                mean_return=0.02,
                win_rate=0.52,
                sharpe_ratio=0.5,
                status="WEAK",
            ),
        }
        
        changed, reason = tracker.detect_regime_change(rolling_ic, threshold=0.10)
        
        assert changed is True
        assert "improving" in reason.lower()


class TestDynamicStrategySelector:
    """Tests for Dynamic Strategy Selector."""
    
    def test_strategy_with_strong_ic_is_active(self):
        """Test that strategy with strong IC is marked ACTIVE."""
        calc = ICCalculator(min_samples=3)
        selector = DynamicStrategySelector(calc, min_ic=0.05)
        
        # Create strong signals/outcomes - use linearly spaced values that stay under 1.0
        num_signals = 50
        signals = [
            Signal(
                market_id=f"market_{i}",
                outcome_id="yes",
                timestamp=datetime.now(timezone.utc),
                direction=SignalDirection.LONG,
                strength=0.5 + 0.01 * i,  # 0.51, 0.52, ... 1.0 (max 50*0.01 + 0.5 = 1.0)
                source="strong_strategy",
            )
            for i in range(num_signals)
        ]
        
        # Create correlated outcomes (higher signal strength -> higher returns)
        outcomes = [
            TradeOutcome(
                market_id=f"market_{i}",
                signal_timestamp=signal.timestamp,
                entry_price=0.5,
                exit_price=0.5 + 0.02 * (i + 1),  # Increasing returns
                return_pct=0.02 * (i + 1),
                pnl=20.0 * (i + 1),
                exit_timestamp=datetime.now(timezone.utc),
                strategy_name="strong_strategy",
            )
            for i, signal in enumerate(signals)
        ]
        
        status = selector.evaluate_strategy(
            strategy_name="strong_strategy",
            signals=signals,
            outcomes=outcomes[:len(signals)],
        )
        
        assert status.status == "ACTIVE"
        assert status.is_active()
    
    def test_strategy_with_weak_ic_is_disabled(self):
        """Test that strategy with weak IC is marked DISABLED."""
        calc = ICCalculator(min_samples=3)
        selector = DynamicStrategySelector(calc, min_ic=0.05, min_sharpe=0.5)
        
        # Create weak signals (random returns, low IC)
        import random
        random.seed(42)
        
        signals = [
            Signal(
                market_id=f"market_{i}",
                outcome_id="yes",
                timestamp=datetime.now(timezone.utc),
                direction=SignalDirection.LONG,
                strength=0.5,
                source="weak_strategy",
            )
            for i in range(50)
        ]
        
        outcomes = [
            TradeOutcome(
                market_id=f"market_{i}",
                signal_timestamp=signal.timestamp,
                entry_price=0.5,
                exit_price=0.5 + random.uniform(-0.05, 0.05),  # Random returns
                return_pct=random.uniform(-0.10, 0.10),
                pnl=random.uniform(-50, 50),
                exit_timestamp=datetime.now(timezone.utc),
                strategy_name="weak_strategy",
            )
            for i, signal in enumerate(signals)
        ]
        
        status = selector.evaluate_strategy(
            strategy_name="weak_strategy",
            signals=signals,
            outcomes=outcomes,
        )
        
        # Should be disabled (low IC or not significant)
        assert status.status in ["DISABLED", "NOT_SIGNIFICANT"]


class TestStrategyWeightAllocator:
    """Tests for Strategy Weight Allocator."""
    
    def test_weight_calculation(self):
        """Test weight calculation based on IC and Sharpe."""
        allocator = StrategyWeightAllocator(min_allocation=0.05, max_allocation=0.50)
        
        # Create strategy statuses
        statuses = {
            "strategy_a": StrategyStatus(
                strategy_name="strategy_a",
                status="ACTIVE",
                ic=0.15,
                sharpe=1.5,
                win_rate=0.60,
            ),
            "strategy_b": StrategyStatus(
                strategy_name="strategy_b",
                status="ACTIVE",
                ic=0.10,
                sharpe=1.0,
                win_rate=0.55,
            ),
            "strategy_c": StrategyStatus(
                strategy_name="strategy_c",
                status="DISABLED",  # Should not get weight
                ic=0.02,
                sharpe=0.3,
                win_rate=0.48,
            ),
        }
        
        weights = allocator.calculate_weights(statuses)
        
        # Check that disabled strategy gets no weight
        assert "strategy_c" not in weights
        
        # Check that weights sum to 1.0
        assert abs(sum(weights.values()) - 1.0) < 0.01
        
        # Check that strategy_a gets more weight (higher IC * Sharpe)
        assert weights["strategy_a"] > weights["strategy_b"]
        
        # Check min/max constraints (with small tolerance for floating point)
        for weight in weights.values():
            assert weight >= allocator.min_allocation - 0.01
            assert weight <= allocator.max_allocation + 0.01
    
    def test_equal_weight_fallback(self):
        """Test equal weight fallback when all scores are zero."""
        allocator = StrategyWeightAllocator()
        
        statuses = {
            "strategy_a": StrategyStatus(
                strategy_name="strategy_a",
                status="ACTIVE",
                ic=0.0,
                sharpe=0.0,
                win_rate=0.50,
            ),
            "strategy_b": StrategyStatus(
                strategy_name="strategy_b",
                status="ACTIVE",
                ic=0.0,
                sharpe=0.0,
                win_rate=0.50,
            ),
        }
        
        weights = allocator.calculate_weights(statuses)
        
        # Should get equal weights
        assert abs(weights["strategy_a"] - 0.5) < 0.01
        assert abs(weights["strategy_b"] - 0.5) < 0.01


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
