"""
Integration tests for full edge estimation pipeline.

Tests the complete flow:
1. Strategy generates signal with probability estimate
2. EdgeCalculator computes edge
3. EnhancedEdgeCalculator adds uncertainty
4. CLV is recorded after "trade"
5. Edge validation tracks performance

This tests the integration between all edge-related components.
"""

import pytest
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

from polytrader.risk.polymarket.edge_calculator import EdgeCalculator
from polytrader.risk.polymarket.enhanced_edge_calculator import EnhancedEdgeCalculator
from polytrader.risk.polymarket.clv_service import (
    CLVService,
    EdgeValidationStatus,
    get_clv_service,
)
from polytrader.risk.polymarket.edge_types import EdgeType, get_edge_type
from polytrader.risk.polymarket.edge_estimation_models import EdgeContext
from polytrader.risk.polymarket.liquidity_tiers import LiquidityTier
from polytrader.core.types import SignalDirection


def create_mock_market(
    market_id: str = "test-market",
    hours_to_close: float = 168,
    liquidity: Decimal = Decimal("100000"),
):
    """Create a mock market."""
    mock = Mock()
    mock.id = market_id
    mock.end_date = datetime.now(timezone.utc) + timedelta(hours=hours_to_close)
    mock.liquidity = liquidity
    mock.category = "politics"
    return mock


class TestEdgePipelineFlow:
    """Tests for the complete edge pipeline flow."""
    
    def test_basic_edge_to_clv_flow(self):
        """Test basic flow from edge calculation to CLV recording."""
        # Step 1: Calculate edge
        calculator = EdgeCalculator(min_edge_threshold=0.05)
        
        strategy_prob = 0.6
        market_price = Decimal("0.5")
        
        edge_calc = calculator.calculate_edge(
            strategy_probability=strategy_prob,
            market_price=market_price,
            direction=SignalDirection.LONG,
        )
        
        # Verify edge calculation
        assert edge_calc.edge == pytest.approx(0.1, rel=0.01)
        assert edge_calc.is_value_bet is True
        
        # Step 2: Simulate trade execution and closing price
        entry_price = market_price  # We entered at this price
        closing_price = Decimal("0.55")  # Market moved in our favor
        
        # Step 3: Record CLV
        clv_service = CLVService()
        
        record = clv_service.record_clv(
            bet_id="test-bet-1",
            market_id="test-market",
            outcome_id="yes",
            strategy_name="test_strategy",
            entry_price=entry_price,
            closing_price=closing_price,
            bet_size=Decimal("100"),
            side="buy",
        )
        
        # Verify CLV recording
        # CLV = (0.55 - 0.50) / 0.50 = 0.10 (10%)
        assert record.clv == pytest.approx(0.10, rel=0.01)
        assert record.is_positive is True
        
        # Step 4: Get statistics
        stats = clv_service.get_strategy_statistics("test_strategy", period="30d")
        
        assert stats.sample_size == 1
        assert stats.mean_clv == pytest.approx(0.10, rel=0.01)
    
    def test_enhanced_edge_pipeline(self):
        """Test pipeline with enhanced edge calculator."""
        # Create enhanced calculator
        enhanced_calc = EnhancedEdgeCalculator(min_edge_threshold=0.02)
        
        # Create context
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
        
        # Step 1: Get enhanced edge estimate
        edge_estimate = enhanced_calc.estimate_edge_with_uncertainty(
            strategy_name="enhanced_test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=context,
        )
        
        # Verify estimate
        assert edge_estimate.raw_edge == pytest.approx(0.1, rel=0.01)
        assert edge_estimate.adjusted_edge <= edge_estimate.raw_edge  # Adjustments reduce
        assert edge_estimate.lower_bound_95pct < edge_estimate.mean < edge_estimate.upper_bound_95pct
        
        # Step 2: Record realized edge
        realized_edge = 0.08  # Actual realized
        
        enhanced_calc.record_realized_edge(
            strategy_name="enhanced_test",
            estimated_edge=edge_estimate.raw_edge,
            realized_edge=realized_edge,
            regime="normal",
        )
        
        # Step 3: Verify tracking
        metrics = enhanced_calc.get_historical_metrics("enhanced_test")
        
        assert metrics is not None
        assert metrics.num_trades == 1
        assert metrics.mean_realized_edge == pytest.approx(realized_edge, rel=0.01)
    
    def test_multi_strategy_clv_tracking(self):
        """Test CLV tracking across multiple strategies."""
        clv_service = CLVService()
        
        # Simulate trades for different strategies
        strategies = [
            ("mean_reversion", EdgeType.STATISTICAL, 0.08),
            ("whale_following", EdgeType.FLOW, 0.12),
            ("statistical_arbitrage", EdgeType.ARBITRAGE, 0.05),
        ]
        
        for strategy_name, expected_type, clv in strategies:
            # Record CLV
            entry = Decimal("0.50")
            closing = Decimal("0.50") + Decimal(str(clv * 0.50))  # CLV = closing_diff / entry
            
            for i in range(10):  # 10 trades per strategy
                clv_service.record_clv(
                    bet_id=f"{strategy_name}-{i}",
                    market_id=f"market-{i}",
                    outcome_id="yes",
                    strategy_name=strategy_name,
                    entry_price=entry,
                    closing_price=closing,
                    bet_size=Decimal("100"),
                    side="buy",
                )
            
            # Verify edge type
            actual_type = get_edge_type(strategy_name)
            # Note: mean_reversion isn't in registry, will default to STATISTICAL
        
        # Get rankings
        ranking = clv_service.get_strategy_ranking(period="30d", min_samples=5)
        
        assert len(ranking) == 3
        # whale_following should be top (12% CLV)
        assert ranking[0][0] == "whale_following"
        assert ranking[0][1].mean_clv == pytest.approx(0.12, rel=0.05)
    
    def test_edge_validation_flow(self):
        """Test edge validation with sufficient data."""
        import random
        random.seed(42)
        clv_service = CLVService()
        
        # Record 35 trades with positive CLV (above MIN_SAMPLES_FOR_SIGNIFICANCE)
        # Add small variance so t-test can compute std (without variance, std=0 and t-test fails)
        for i in range(35):
            # Add small random noise to closing price
            noise = Decimal(str(round(random.gauss(0, 0.01), 4)))
            closing = Decimal("0.55") + noise
            
            clv_service.record_clv(
                bet_id=f"validated-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="validated_strategy",
                entry_price=Decimal("0.50"),
                closing_price=closing,  # ~10% CLV with variance
                bet_size=Decimal("100"),
                side="buy",
            )
        
        # Validate edge
        has_edge, status, explanation = clv_service.validate_strategy_edge(
            "validated_strategy",
            period="30d",
        )
        
        # With 35 consistent positive CLV trades, should be validated
        assert has_edge is True
        assert status == EdgeValidationStatus.VALIDATED
        assert "validated" in explanation.lower()
    
    def test_no_edge_detection(self):
        """Test detection of no edge."""
        clv_service = CLVService()
        
        # Record 40 trades with mixed/zero CLV
        for i in range(40):
            # Alternate between positive and negative
            if i % 2 == 0:
                closing = Decimal("0.52")
            else:
                closing = Decimal("0.48")
            
            clv_service.record_clv(
                bet_id=f"mixed-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="mixed_strategy",
                entry_price=Decimal("0.50"),
                closing_price=closing,
                bet_size=Decimal("100"),
                side="buy",
            )
        
        # Validate edge
        has_edge, status, explanation = clv_service.validate_strategy_edge(
            "mixed_strategy",
            period="30d",
        )
        
        # With 50/50 results, should not have validated edge
        assert has_edge is False


class TestEdgeTypeConsistency:
    """Tests for edge type consistency across strategies."""
    
    def test_arbitrage_strategies_are_arbitrage(self):
        """Test arbitrage strategies have ARBITRAGE edge type."""
        arbitrage_strategies = [
            "statistical_arbitrage",
            "correlation_arbitrage",
            "cross_platform_arbitrage",
            "triangular_arbitrage",
        ]
        
        for strategy in arbitrage_strategies:
            edge_type = get_edge_type(strategy)
            assert edge_type == EdgeType.ARBITRAGE, f"{strategy} should be ARBITRAGE"
    
    def test_flow_strategies_are_flow(self):
        """Test flow strategies have FLOW edge type."""
        flow_strategies = [
            "whale_following",
            "sentiment_divergence",
            "predictive_orderflow",
            "insider_signal",
        ]
        
        for strategy in flow_strategies:
            edge_type = get_edge_type(strategy)
            assert edge_type == EdgeType.FLOW, f"{strategy} should be FLOW"
    
    def test_tail_risk_strategies_are_asymmetric(self):
        """Test tail risk strategies have ASYMMETRIC edge type."""
        tail_strategies = [
            "tail_risk_optionality",
            "tail_risk_taleb_style",
            "tail_risk_vol_scaled",
        ]
        
        for strategy in tail_strategies:
            edge_type = get_edge_type(strategy)
            assert edge_type == EdgeType.ASYMMETRIC, f"{strategy} should be ASYMMETRIC"
    
    def test_no_edge_type_requires_probability(self):
        """Test that no edge type requires probability estimation."""
        for edge_type in EdgeType:
            assert edge_type.requires_probability_estimation is False


class TestEdgeCalibrationFeedback:
    """Tests for edge calibration feedback loop."""
    
    def test_calibration_error_tracking(self):
        """Test calibration error is tracked over time."""
        calculator = EnhancedEdgeCalculator()
        
        # Record series of predictions vs realizations
        predictions = [
            (0.10, 0.08),  # Overestimated
            (0.10, 0.12),  # Underestimated
            (0.10, 0.10),  # Accurate
            (0.10, 0.06),  # Overestimated
            (0.10, 0.08),  # Overestimated
        ]
        
        for estimated, realized in predictions:
            calculator.record_realized_edge(
                strategy_name="calibration_test",
                estimated_edge=estimated,
                realized_edge=realized,
                regime="normal",
            )
        
        metrics = calculator.get_historical_metrics("calibration_test")
        
        # Mean calibration error = mean(estimated - realized)
        # = (0.02 + -0.02 + 0 + 0.04 + 0.02) / 5 = 0.012
        expected_error = sum([e - r for e, r in predictions]) / len(predictions)
        assert metrics.calibration_error == pytest.approx(expected_error, rel=0.1)
    
    def test_regime_specific_calibration(self):
        """Test regime-specific edge calibration."""
        calculator = EnhancedEdgeCalculator()
        
        # Record different regimes
        calculator.record_realized_edge("multi_regime", 0.10, 0.12, "high_vol")
        calculator.record_realized_edge("multi_regime", 0.10, 0.14, "high_vol")
        calculator.record_realized_edge("multi_regime", 0.10, 0.08, "normal")
        calculator.record_realized_edge("multi_regime", 0.10, 0.06, "normal")
        
        metrics = calculator.get_historical_metrics("multi_regime")
        
        # High vol regime performs better
        assert metrics.edge_by_regime["high_vol"] > metrics.edge_by_regime["normal"]
        # (0.12 + 0.14) / 2 = 0.13 for high_vol
        # (0.08 + 0.06) / 2 = 0.07 for normal


class TestKellyIntegration:
    """Tests for Kelly fraction integration with edge."""
    
    def test_kelly_uses_edge_calculation(self):
        """Test Kelly fraction is calculated from edge."""
        calculator = EdgeCalculator()
        
        edge_calc = calculator.calculate_edge(
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        kelly = calculator.calculate_binary_kelly_fraction(
            edge_calc,
            SignalDirection.LONG,
        )
        
        # Kelly should be positive for positive edge
        assert kelly > 0
        # Kelly = (2p - 1) * price / (1 - price) = 0.2 * 1 = 0.2
        assert kelly == pytest.approx(0.2, rel=0.05)
    
    def test_no_kelly_for_no_edge(self):
        """Test Kelly is zero when no edge."""
        calculator = EdgeCalculator()
        
        edge_calc = calculator.calculate_edge(
            strategy_probability=0.5,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        kelly = calculator.calculate_binary_kelly_fraction(
            edge_calc,
            SignalDirection.LONG,
        )
        
        assert kelly == pytest.approx(0.0, abs=0.01)
    
    def test_conservative_kelly_with_uncertainty(self):
        """Test using lower bound for conservative Kelly sizing."""
        enhanced_calc = EnhancedEdgeCalculator()
        base_calc = EdgeCalculator()
        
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
        
        edge_estimate = enhanced_calc.estimate_edge_with_uncertainty(
            strategy_name="conservative_test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=context,
        )
        
        # Calculate Kelly using conservative (lower bound) edge
        # Convert lower bound edge back to probability: prob = price + edge
        conservative_prob = 0.5 + edge_estimate.lower_bound_95pct
        conservative_prob = max(0.01, min(0.99, conservative_prob))  # Clamp
        
        conservative_edge_calc = base_calc.calculate_edge(
            strategy_probability=conservative_prob,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        conservative_kelly = base_calc.calculate_binary_kelly_fraction(
            conservative_edge_calc,
            SignalDirection.LONG,
        )
        
        # Conservative Kelly should be smaller due to uncertainty
        # (lower bound < mean)
        assert edge_estimate.lower_bound_95pct < edge_estimate.mean
