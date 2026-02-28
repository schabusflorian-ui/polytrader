"""
Unit tests for RobustKellyCalculator.
"""

from decimal import Decimal

import pytest

from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.models import ActiveBet
from polytrader.risk.polymarket.kelly.probability_calibrator import CalibratedProbability
from polytrader.risk.polymarket.kelly.robust_kelly import RobustKellyCalculator
from datetime import datetime, timezone


class TestRobustKellyCalculator:
    """Test RobustKellyCalculator."""

    @pytest.fixture
    def config(self):
        """Create test config."""
        return KellyConfig()

    @pytest.fixture
    def calculator(self, config):
        """Create calculator."""
        return RobustKellyCalculator(config)

    @pytest.fixture
    def sample_bet(self):
        """Create sample bet."""
        return ActiveBet(
            bet_id="test",
            market_id="m1",
            outcome_id="o1",
            entry_price=Decimal("0.6"),
            calibrated_probability=0.65,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
        )

    @pytest.fixture
    def calibrated(self):
        """Create calibrated probability."""
        return CalibratedProbability(
            probability=0.65,
            uncertainty=0.1,
            calibration_method="bayesian",
        )

    def test_calculate_robust_kelly(self, calculator, sample_bet, calibrated):
        """Test robust Kelly calculation."""
        result = calculator.calculate_robust_kelly(sample_bet, calibrated)

        assert result.point_estimate >= 0
        assert result.point_estimate <= 1.0
        assert result.lower_bound <= result.point_estimate
        assert result.upper_bound >= result.point_estimate
        assert result.confidence_level > 0
        assert result.uncertainty >= 0

    def test_robust_kelly_no_uncertainty(self, calculator, sample_bet):
        """Test robust Kelly with no uncertainty."""
        calibrated = CalibratedProbability(
            probability=0.65,
            uncertainty=0.0,
            calibration_method="point",
        )
        result = calculator.calculate_robust_kelly(sample_bet, calibrated)

        # With no uncertainty, bounds should be close to point estimate
        assert abs(result.point_estimate - result.lower_bound) < 0.01
        assert abs(result.upper_bound - result.point_estimate) < 0.01

    def test_conservative_fraction(self, calculator, sample_bet, calibrated):
        """Test conservative fraction calculation."""
        result = calculator.calculate_robust_kelly(sample_bet, calibrated)
        conservative = result.conservative_fraction(safety_factor=0.5)

        assert conservative >= result.lower_bound
        assert conservative <= result.point_estimate
        assert conservative >= 0
        assert conservative <= 1.0

    def test_conservative_fraction_full_safety(self, calculator, sample_bet, calibrated):
        """Test conservative fraction with full safety factor."""
        result = calculator.calculate_robust_kelly(sample_bet, calibrated)
        conservative = result.conservative_fraction(safety_factor=0.0)

        # Should use lower bound
        assert conservative == pytest.approx(result.lower_bound, abs=0.01)

    def test_high_uncertainty(self, calculator, sample_bet):
        """Test robust Kelly with high uncertainty."""
        calibrated = CalibratedProbability(
            probability=0.65,
            uncertainty=0.3,  # High uncertainty
            calibration_method="bayesian",
        )
        result = calculator.calculate_robust_kelly(sample_bet, calibrated)

        # With high uncertainty, confidence interval should be wider
        interval_width = result.upper_bound - result.lower_bound
        assert interval_width > 0.05  # Should have meaningful width
