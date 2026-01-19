"""
Unit tests for probability calibrator.
"""

from datetime import datetime
from decimal import Decimal

import pytest

from polytrader.core.exceptions import CalibrationError
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.probability_calibrator import (
    CalibratedProbability,
    ProbabilityCalibrator,
)
from polytrader.signals.polymarket.strategy_performance import (
    StrategyPerformance,
    StrategyPerformanceTracker,
)


class TestProbabilityCalibrator:
    """Test probability calibrator."""

    def test_calibrate_no_tracker(self):
        """Test calibration without performance tracker."""
        config = KellyConfig()
        calibrator = ProbabilityCalibrator(config, performance_tracker=None)
        
        result = calibrator.calibrate(
            strategy_name="test_strategy",
            raw_probability=0.7,
            strategy_confidence=0.8,
        )
        
        assert result.probability == 0.7  # Uses raw probability
        assert result.uncertainty > 0
        assert result.calibration_method == "raw"

    def test_calibrate_insufficient_samples(self):
        """Test calibration with insufficient samples."""
        config = KellyConfig(min_calibration_samples=10)
        tracker = StrategyPerformanceTracker()
        
        # Add some trades but not enough
        from polytrader.signals.polymarket.strategies.base_strategy import TradeOutcome
        from polytrader.core.models import Signal, SignalDirection
        
        for i in range(5):  # Only 5 trades
            signal = Signal(
                market_id=f"m{i}",
                outcome_id=f"o{i}",
                direction=SignalDirection.LONG,
                strength=0.7,
            )
            outcome = TradeOutcome(
                market_id=f"m{i}",
                outcome_id=f"o{i}",
                signal=signal,
                entry_price=0.6,
                exit_price=0.65 if i % 2 == 0 else 0.55,
                pnl=float(Decimal("10") if i % 2 == 0 else Decimal("-5")),
                was_profitable=i % 2 == 0,
            )
            tracker.record_trade_outcome("test_strategy", outcome)
        
        calibrator = ProbabilityCalibrator(config, tracker)
        
        result = calibrator.calibrate(
            strategy_name="test_strategy",
            raw_probability=0.7,
            strategy_confidence=0.8,
        )
        
        # Should use conservative calibration
        assert result.calibration_method == "conservative"
        assert result.uncertainty > 0

    def test_calibrate_with_history(self):
        """Test calibration with sufficient historical data."""
        config = KellyConfig(calibration_alpha=0.7, min_calibration_samples=5)
        tracker = StrategyPerformanceTracker()
        
        # Add enough trades with 60% win rate
        from polytrader.signals.polymarket.strategies.base_strategy import TradeOutcome
        from polytrader.core.models import Signal, SignalDirection
        
        for i in range(10):
            signal = Signal(
                market_id=f"m{i}",
                outcome_id=f"o{i}",
                direction=SignalDirection.LONG,
                strength=0.7,
            )
            was_profitable = i % 10 < 6  # 60% win rate
            outcome = TradeOutcome(
                market_id=f"m{i}",
                outcome_id=f"o{i}",
                signal=signal,
                entry_price=0.6,
                exit_price=0.65 if was_profitable else 0.55,
                pnl=float(Decimal("10") if was_profitable else Decimal("-5")),
                was_profitable=was_profitable,
            )
            tracker.record_trade_outcome("test_strategy", outcome)
        
        calibrator = ProbabilityCalibrator(config, tracker)
        
        result = calibrator.calibrate(
            strategy_name="test_strategy",
            raw_probability=0.7,
            strategy_confidence=0.8,
        )
        
        # Should blend: 0.7 * 0.7 + 0.6 * 0.3 = 0.67
        assert result.calibration_method == "historical"
        assert result.probability == pytest.approx(0.67, abs=0.05)
        assert result.sample_size == 10

    def test_calibrate_bayesian(self):
        """Test Bayesian calibration."""
        config = KellyConfig(calibration_alpha=0.7)
        tracker = StrategyPerformanceTracker()
        
        # Add trades
        from polytrader.signals.polymarket.strategies.base_strategy import TradeOutcome
        from polytrader.core.models import Signal, SignalDirection
        
        for i in range(10):
            signal = Signal(
                market_id=f"m{i}",
                outcome_id=f"o{i}",
                direction=SignalDirection.LONG,
                strength=0.7,
            )
            was_profitable = i % 10 < 6  # 60% win rate
            outcome = TradeOutcome(
                market_id=f"m{i}",
                outcome_id=f"o{i}",
                signal=signal,
                entry_price=0.6,
                exit_price=0.65 if was_profitable else 0.55,
                pnl=float(Decimal("10") if was_profitable else Decimal("-5")),
                was_profitable=was_profitable,
            )
            tracker.record_trade_outcome("test_strategy", outcome)
        
        calibrator = ProbabilityCalibrator(config, tracker)
        
        result = calibrator.calibrate_bayesian(
            strategy_name="test_strategy",
            raw_probability=0.7,
        )
        
        assert result.calibration_method == "bayesian"
        assert 0.0 <= result.probability <= 1.0
        assert result.uncertainty > 0

    def test_calibrate_clamps_probability(self):
        """Test that calibration clamps probability to [0, 1]."""
        config = KellyConfig()
        calibrator = ProbabilityCalibrator(config, None)
        
        # Test with out-of-range values
        result1 = calibrator.calibrate(
            strategy_name="test",
            raw_probability=1.5,  # > 1.0
            strategy_confidence=0.8,
        )
        assert 0.0 <= result1.probability <= 1.0
        
        result2 = calibrator.calibrate(
            strategy_name="test",
            raw_probability=-0.1,  # < 0.0
            strategy_confidence=0.8,
        )
        assert 0.0 <= result2.probability <= 1.0

    def test_estimate_uncertainty(self):
        """Test uncertainty estimation."""
        config = KellyConfig()
        calibrator = ProbabilityCalibrator(config, None)
        
        # High sample size = low uncertainty
        uncertainty1 = calibrator._estimate_uncertainty(100, 0.6)
        uncertainty2 = calibrator._estimate_uncertainty(10, 0.6)
        
        assert uncertainty1 < uncertainty2  # More samples = less uncertainty
        
        # Edge case: no samples
        uncertainty3 = calibrator._estimate_uncertainty(0, 0.6)
        assert uncertainty3 == 0.5  # Maximum uncertainty
