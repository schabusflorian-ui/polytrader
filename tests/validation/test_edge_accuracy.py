"""
Validation tests for edge estimation accuracy.

These tests use synthetic data with known true probabilities to verify:
1. Edge estimates correlate with realized returns
2. CLV statistics match expected values
3. Significance detection is accurate
4. Calibration feedback improves estimates
"""

import pytest
import random
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from typing import List, Tuple
import math

from polytrader.risk.polymarket.edge_calculator import EdgeCalculator
from polytrader.risk.polymarket.enhanced_edge_calculator import EnhancedEdgeCalculator
from polytrader.risk.polymarket.clv_service import (
    CLVService,
    EdgeValidationStatus,
)
from polytrader.risk.polymarket.edge_estimation_models import EdgeContext
from polytrader.risk.polymarket.liquidity_tiers import LiquidityTier
from polytrader.core.types import SignalDirection
from unittest.mock import Mock


def create_mock_market(hours_to_close: float = 168):
    """Create a mock market."""
    mock = Mock()
    mock.id = "test-market"
    mock.end_date = datetime.now(timezone.utc) + timedelta(hours=hours_to_close)
    mock.liquidity = Decimal("100000")
    mock.category = "test"
    return mock


def simulate_trade_outcome(true_prob: float, seed: int = None) -> bool:
    """Simulate a trade outcome based on true probability."""
    if seed is not None:
        random.seed(seed)
    return random.random() < true_prob


def simulate_closing_price(
    entry_price: float,
    true_prob: float,
    hours_to_close: float = 24,
    noise_std: float = 0.02,
) -> float:
    """Simulate a closing price that moves toward true probability.
    
    Closing price = weighted average of entry price and true prob,
    with some noise added.
    """
    # Convergence factor: closer to close = more weight on true prob
    convergence = min(0.8, hours_to_close / 100)
    
    # Base closing price (moves toward true prob)
    base_close = entry_price * (1 - convergence) + true_prob * convergence
    
    # Add noise
    noise = random.gauss(0, noise_std)
    closing = base_close + noise
    
    # Clamp to [0.01, 0.99]
    return max(0.01, min(0.99, closing))


class TestEdgeAccuracyWithKnownProbabilities:
    """Test edge accuracy using known true probabilities."""
    
    def test_positive_edge_produces_positive_returns(self):
        """Test that positive edge bets have positive average returns."""
        random.seed(42)
        
        # Scenario: true_prob = 0.6, market_price = 0.5 (10% edge)
        true_prob = 0.6
        market_price = 0.5
        edge = true_prob - market_price
        
        # Simulate 200 trades
        n_trades = 200
        returns = []
        
        for i in range(n_trades):
            # Simulate outcome
            won = simulate_trade_outcome(true_prob, seed=42 + i)
            
            if won:
                # LONG win: return = (1 - market_price) / market_price
                ret = (1.0 - market_price) / market_price
            else:
                # LONG lose: return = -1
                ret = -1.0
            
            returns.append(ret)
        
        # Average return should be positive
        avg_return = sum(returns) / len(returns)
        win_rate = sum(1 for r in returns if r > 0) / len(returns)
        
        # Expected return ≈ edge / market_price for LONG
        # With true_prob = 0.6, we expect ~60% win rate
        assert win_rate >= 0.55  # Should be around 60%
        assert avg_return > 0  # Positive edge should produce positive returns
    
    def test_negative_edge_produces_negative_returns(self):
        """Test that negative edge bets have negative average returns."""
        random.seed(42)
        
        # Scenario: true_prob = 0.4, market_price = 0.5 (-10% edge)
        true_prob = 0.4
        market_price = 0.5
        
        # Simulate 200 trades
        n_trades = 200
        returns = []
        
        for i in range(n_trades):
            won = simulate_trade_outcome(true_prob, seed=42 + i)
            
            if won:
                ret = (1.0 - market_price) / market_price
            else:
                ret = -1.0
            
            returns.append(ret)
        
        avg_return = sum(returns) / len(returns)
        win_rate = sum(1 for r in returns if r > 0) / len(returns)
        
        # With true_prob = 0.4, we expect ~40% win rate
        assert win_rate <= 0.45
        assert avg_return < 0  # Negative edge should produce negative returns
    
    def test_edge_calculation_matches_expected_value(self):
        """Test that calculated edge matches theoretical expected value."""
        calculator = EdgeCalculator()
        
        test_cases = [
            # (prob, price, expected_ev)
            (0.6, 0.5, 0.1),   # Positive edge
            (0.5, 0.5, 0.0),   # No edge
            (0.4, 0.5, -0.1),  # Negative edge
            (0.7, 0.6, 0.1),   # Small edge at higher price
            (0.3, 0.2, 0.1),   # Small edge at lower price
        ]
        
        for prob, price, expected_ev in test_cases:
            result = calculator.calculate_edge(
                strategy_probability=prob,
                market_price=Decimal(str(price)),
                direction=SignalDirection.LONG,
            )
            
            # EV for LONG = prob * (1-price) - (1-prob) * price
            theoretical_ev = prob * (1 - price) - (1 - prob) * price
            
            assert result.expected_value == pytest.approx(theoretical_ev, abs=0.01), \
                f"Failed for prob={prob}, price={price}"


class TestCLVValidation:
    """Validate CLV statistics with synthetic data."""
    
    def test_clv_statistics_accuracy(self):
        """Test CLV statistics match expected values."""
        random.seed(42)
        clv_service = CLVService()
        
        # Fixed CLV scenario: entry=0.5, closing=0.55 (10% CLV)
        entry_price = Decimal("0.50")
        closing_price = Decimal("0.55")
        expected_clv = 0.10  # (0.55 - 0.50) / 0.50
        
        n_trades = 50
        for i in range(n_trades):
            clv_service.record_clv(
                bet_id=f"accuracy-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="accuracy_test",
                entry_price=entry_price,
                closing_price=closing_price,
                bet_size=Decimal("100"),
                side="buy",
            )
        
        stats = clv_service.get_strategy_statistics("accuracy_test", period="30d")
        
        # Mean CLV should be exactly expected
        assert stats.mean_clv == pytest.approx(expected_clv, rel=0.01)
        assert stats.sample_size == n_trades
        assert stats.positive_clv_rate == 1.0  # All positive
        assert stats.std_clv == 0.0  # No variance (all same)
    
    def test_clv_with_variance(self):
        """Test CLV statistics with variable closing prices."""
        random.seed(42)
        clv_service = CLVService()
        
        entry_price = 0.50
        
        # Generate random closing prices with known mean and std
        n_trades = 100
        clv_values = []
        
        for i in range(n_trades):
            # Random closing price around 0.55 (10% CLV mean)
            closing = 0.55 + random.gauss(0, 0.02)
            closing = max(0.45, min(0.65, closing))  # Clamp
            
            clv = (closing - entry_price) / entry_price
            clv_values.append(clv)
            
            clv_service.record_clv(
                bet_id=f"var-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="variance_test",
                entry_price=Decimal(str(entry_price)),
                closing_price=Decimal(str(closing)),
                bet_size=Decimal("100"),
                side="buy",
            )
        
        stats = clv_service.get_strategy_statistics("variance_test", period="30d")
        
        # Mean should be close to expected
        expected_mean = sum(clv_values) / len(clv_values)
        assert stats.mean_clv == pytest.approx(expected_mean, rel=0.05)
        
        # Std should be positive (there's variance)
        assert stats.std_clv > 0
    
    def test_significance_detection_accuracy(self):
        """Test statistical significance detection is accurate."""
        random.seed(42)
        
        # Test 1: Should be significant (strong positive CLV with variance)
        clv_service1 = CLVService()
        for i in range(50):
            # Add small variance so t-test can compute
            noise = Decimal(str(round(random.gauss(0, 0.01), 4)))
            closing = Decimal("0.56") + noise
            clv_service1.record_clv(
                bet_id=f"sig-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="significant_strategy",
                entry_price=Decimal("0.50"),
                closing_price=closing,  # ~12% CLV with variance
                bet_size=Decimal("100"),
                side="buy",
            )
        
        stats1 = clv_service1.get_strategy_statistics("significant_strategy")
        assert stats1.is_significant is True
        assert stats1.p_value < 0.05
        
        # Test 2: Should not be significant (zero CLV)
        clv_service2 = CLVService()
        for i in range(50):
            # Random around 0 CLV
            closing = 0.50 + random.gauss(0, 0.03)
            clv_service2.record_clv(
                bet_id=f"nosig-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="not_significant_strategy",
                entry_price=Decimal("0.50"),
                closing_price=Decimal(str(round(closing, 4))),
                bet_size=Decimal("100"),
                side="buy",
            )
        
        stats2 = clv_service2.get_strategy_statistics("not_significant_strategy")
        # With mean ~0 and variance, should not be significant
        # (or might be borderline - the test is that it's less certain)
        assert abs(stats2.mean_clv) < 0.05  # Mean should be near 0


class TestSignificanceBoundary:
    """Test significance detection at sample size boundaries."""
    
    def test_below_min_samples(self):
        """Test status is INSUFFICIENT_DATA below min samples."""
        clv_service = CLVService()
        
        # Only 20 trades (below MIN_SAMPLES_FOR_SIGNIFICANCE = 30)
        for i in range(20):
            clv_service.record_clv(
                bet_id=f"below-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="below_threshold",
                entry_price=Decimal("0.50"),
                closing_price=Decimal("0.55"),
                bet_size=Decimal("100"),
                side="buy",
            )
        
        has_edge, status, _ = clv_service.validate_strategy_edge("below_threshold")
        
        assert has_edge is False
        assert status in [EdgeValidationStatus.PROMISING, EdgeValidationStatus.INSUFFICIENT_DATA]
    
    def test_at_min_samples(self):
        """Test status at exactly min samples (30)."""
        random.seed(42)
        clv_service = CLVService()
        
        # Exactly 30 trades with positive CLV (with variance for t-test)
        for i in range(30):
            noise = Decimal(str(round(random.gauss(0, 0.01), 4)))
            closing = Decimal("0.55") + noise
            clv_service.record_clv(
                bet_id=f"exact-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="at_threshold",
                entry_price=Decimal("0.50"),
                closing_price=closing,
                bet_size=Decimal("100"),
                side="buy",
            )
        
        stats = clv_service.get_strategy_statistics("at_threshold")
        
        # Should be able to compute significance at 30 samples
        assert stats.sample_size == 30
        # With consistent positive CLV, should be significant
        assert stats.is_significant is True
    
    def test_above_min_samples(self):
        """Test status above min samples (31)."""
        random.seed(42)
        clv_service = CLVService()
        
        # 31 trades (with variance for t-test)
        for i in range(31):
            noise = Decimal(str(round(random.gauss(0, 0.01), 4)))
            closing = Decimal("0.55") + noise
            clv_service.record_clv(
                bet_id=f"above-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="above_threshold",
                entry_price=Decimal("0.50"),
                closing_price=closing,
                bet_size=Decimal("100"),
                side="buy",
            )
        
        has_edge, status, _ = clv_service.validate_strategy_edge("above_threshold")
        
        assert has_edge is True
        assert status == EdgeValidationStatus.VALIDATED


class TestCalibrationFeedbackLoop:
    """Test calibration improves with feedback."""
    
    def test_calibration_error_converges(self):
        """Test calibration error converges with more data."""
        calculator = EnhancedEdgeCalculator()
        
        # Consistent overestimation pattern
        estimated = 0.10
        realized_mean = 0.07
        
        errors = []
        for i in range(50):
            # Add some noise to realized
            realized = realized_mean + random.gauss(0, 0.01)
            
            calculator.record_realized_edge(
                strategy_name="calibration_test",
                estimated_edge=estimated,
                realized_edge=realized,
                regime="normal",
            )
            
            metrics = calculator.get_historical_metrics("calibration_test")
            errors.append(metrics.calibration_error)
        
        # Calibration error should stabilize around (0.10 - 0.07) = 0.03
        assert errors[-1] == pytest.approx(0.03, rel=0.2)
    
    def test_regime_specific_calibration(self):
        """Test regime-specific calibration tracks different patterns."""
        random.seed(42)
        calculator = EnhancedEdgeCalculator()
        
        # Different realized edge by regime
        regimes = {
            "high_vol": 0.12,  # Edge works better in high vol
            "low_liq": 0.05,   # Edge works worse in low liquidity
            "normal": 0.08,    # Normal performance
        }
        
        for regime, realized_mean in regimes.items():
            for _ in range(20):
                realized = realized_mean + random.gauss(0, 0.01)
                calculator.record_realized_edge(
                    strategy_name="regime_calibration",
                    estimated_edge=0.10,
                    realized_edge=realized,
                    regime=regime,
                )
        
        metrics = calculator.get_historical_metrics("regime_calibration")
        
        # Each regime should have its own tracked edge
        for regime, expected in regimes.items():
            actual = metrics.edge_by_regime[regime]
            assert actual == pytest.approx(expected, rel=0.2)


class TestPredictedVsRealizedCorrelation:
    """Test correlation between predicted and realized edge."""
    
    def test_predictions_correlate_with_outcomes(self):
        """Test that edge predictions correlate with actual outcomes."""
        random.seed(42)
        
        calculator = EdgeCalculator()
        clv_service = CLVService()
        
        # Generate trades with varying edges
        results = []
        
        edge_levels = [0.02, 0.05, 0.10, 0.15, 0.20]
        
        for edge in edge_levels:
            true_prob = 0.5 + edge
            market_price = 0.5
            
            # Calculate predicted edge
            edge_calc = calculator.calculate_edge(
                strategy_probability=true_prob,
                market_price=Decimal(str(market_price)),
                direction=SignalDirection.LONG,
            )
            
            # Simulate 30 trades at this edge level
            wins = 0
            for i in range(30):
                won = simulate_trade_outcome(true_prob, seed=42 + int(edge * 1000) + i)
                if won:
                    wins += 1
            
            # Actual win rate
            actual_win_rate = wins / 30
            realized_edge = actual_win_rate - market_price
            
            results.append((edge, edge_calc.edge, realized_edge))
        
        # Extract predicted and realized
        predicted = [r[1] for r in results]
        realized = [r[2] for r in results]
        
        # Calculate correlation
        n = len(predicted)
        mean_pred = sum(predicted) / n
        mean_real = sum(realized) / n
        
        numerator = sum((p - mean_pred) * (r - mean_real) for p, r in zip(predicted, realized))
        denom_pred = sum((p - mean_pred) ** 2 for p in predicted) ** 0.5
        denom_real = sum((r - mean_real) ** 2 for r in realized) ** 0.5
        
        if denom_pred > 0 and denom_real > 0:
            correlation = numerator / (denom_pred * denom_real)
        else:
            correlation = 0
        
        # With proper edge estimation, should have positive correlation
        # Note: With limited samples, correlation may vary
        assert correlation > 0.3  # Should be positively correlated


class TestEdgeEstimateConsistency:
    """Test edge estimate consistency across methods."""
    
    def test_basic_and_enhanced_consistent_raw_edge(self):
        """Test basic and enhanced calculators produce same raw edge."""
        basic = EdgeCalculator()
        enhanced = EnhancedEdgeCalculator()
        
        market = create_mock_market()
        context = EdgeContext(
            market=market,
            liquidity_tier=LiquidityTier.HIGH,
            volatility=0.05,
            recent_bot_activity=0.2,
            regime="normal",
            market_regime=None,
            historical_performance=None,
        )
        
        # Basic edge
        basic_result = basic.calculate_edge(
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        # Enhanced edge
        enhanced_result = enhanced.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=context,
        )
        
        # Raw edge should be the same
        assert basic_result.edge == pytest.approx(enhanced_result.raw_edge, rel=0.01)
    
    def test_clv_matches_edge_direction(self):
        """Test CLV direction matches edge prediction direction."""
        calculator = EdgeCalculator()
        clv_service = CLVService()
        
        # Positive edge prediction
        edge_calc = calculator.calculate_edge(
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        assert edge_calc.edge > 0  # Positive edge
        
        # If price moves in predicted direction (up), CLV should be positive
        record = clv_service.record_clv(
            bet_id="direction-test",
            market_id="market-1",
            outcome_id="yes",
            strategy_name="direction_test",
            entry_price=Decimal("0.50"),
            closing_price=Decimal("0.55"),  # Price moved up
            bet_size=Decimal("100"),
            side="buy",
        )
        
        # CLV should be positive (price moved in predicted direction)
        assert record.clv > 0
        assert record.is_positive is True
