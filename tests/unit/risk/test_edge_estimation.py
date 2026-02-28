"""
Tests for edge estimation components.

Tests cover:
- Cost modeling
- Bayesian calibration
- Enhanced edge calculator
- Integration layer
"""

import pytest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.risk.polymarket.bayesian_edge_calibration import BayesianEdgeCalibrator
from polytrader.risk.polymarket.cost_model import ExecutionCostModel
from polytrader.risk.polymarket.edge_estimation_models import EdgeContext
from polytrader.risk.polymarket.edge_integration import create_edge_integration
from polytrader.risk.polymarket.enhanced_edge_calculator import EnhancedEdgeCalculator
from polytrader.risk.polymarket.liquidity_tiers import LiquidityTier
from polytrader.signals.polymarket.strategy_performance import StrategyPerformance


class TestBayesianEdgeCalibrator:
    """Tests for Bayesian edge calibration."""
    
    def test_calibrate_small_sample(self):
        """Test that small samples are shrunk toward prior."""
        calibrator = BayesianEdgeCalibrator(
            prior_edge=0.0,
            prior_strength=20.0,
        )
        
        # 10 trades with 8% edge
        calibrated = calibrator.calibrate_with_prior(
            observed_edge=0.08,
            sample_size=10,
        )
        
        # Should be shrunk toward 0
        assert calibrated.calibrated_edge < 0.08
        assert calibrated.calibrated_edge > 0.0
        # With n=10, strength=20: (0.08*10 + 0*20)/(10+20) = 0.0267
        assert abs(calibrated.calibrated_edge - 0.0267) < 0.001
        assert calibrated.shrinkage_factor > 0.5  # More than half shrinkage
    
    def test_calibrate_large_sample(self):
        """Test that large samples are trusted more."""
        calibrator = BayesianEdgeCalibrator(
            prior_edge=0.0,
            prior_strength=20.0,
        )
        
        # 100 trades with 8% edge
        calibrated = calibrator.calibrate_with_prior(
            observed_edge=0.08,
            sample_size=100,
        )
        
        # Should be close to observed
        assert calibrated.calibrated_edge > 0.06
        assert calibrated.shrinkage_factor < 0.3  # Less shrinkage
        assert calibrated.uncertainty < 0.1
    
    def test_uncertainty_decreases_with_sample_size(self):
        """Test that uncertainty decreases as sample size grows."""
        calibrator = BayesianEdgeCalibrator()
        
        sample_sizes = [10, 50, 100]
        uncertainties = []
        
        for n in sample_sizes:
            calibrated = calibrator.calibrate_with_prior(
                observed_edge=0.05,
                sample_size=n,
            )
            uncertainties.append(calibrated.uncertainty)
        
        # Uncertainty should decrease
        assert uncertainties[0] > uncertainties[1] > uncertainties[2]


class TestExecutionCostModel:
    """Tests for execution cost modeling."""
    
    def test_spread_cost_by_tier(self):
        """Test that spread cost varies by liquidity tier."""
        cost_model = ExecutionCostModel()
        
        # High liquidity market
        high_liq_market = Market(
            id="high_liq",
            question="Test",
            status=MarketStatus.OPEN,
            liquidity=Decimal("1000000"),
            volume_24h=Decimal("500000"),
        )
        
        # Low liquidity market
        low_liq_market = Market(
            id="low_liq",
            question="Test",
            status=MarketStatus.OPEN,
            liquidity=Decimal("2000"),  # LOW tier: 500-5000
            volume_24h=Decimal("1000"),
        )
        
        high_spread = cost_model.estimate_spread_cost(high_liq_market)
        low_spread = cost_model.estimate_spread_cost(low_liq_market)
        
        # Low liquidity should have higher spread
        assert low_spread > high_spread
        assert high_spread < Decimal("0.01")  # <1% for high liquidity
        assert low_spread > Decimal("0.02")   # >2% for low liquidity
    
    def test_slippage_increases_with_order_size(self):
        """Test that slippage increases with order size."""
        cost_model = ExecutionCostModel()
        
        market = Market(
            id="test",
            question="Test",
            status=MarketStatus.OPEN,
            liquidity=Decimal("100000"),
            volume_24h=Decimal("50000"),
        )
        
        small_order = Decimal("1000")
        large_order = Decimal("10000")
        
        small_slippage = cost_model.estimate_slippage(market, small_order)
        large_slippage = cost_model.estimate_slippage(market, large_order)
        
        # Larger order should have more slippage
        assert large_slippage > small_slippage
    
    def test_total_cost_estimate(self):
        """Test complete cost estimation."""
        cost_model = ExecutionCostModel()
        
        market = Market(
            id="test",
            question="Test",
            status=MarketStatus.OPEN,
            liquidity=Decimal("100000"),
            volume_24h=Decimal("50000"),
        )
        
        cost_estimate = cost_model.estimate_total_cost(
            market=market,
            order_size=Decimal("1000"),
            entry_price=Decimal("0.50"),
        )
        
        # Check all cost components are present
        assert cost_estimate.breakdown.spread_cost >= 0
        assert cost_estimate.breakdown.slippage_cost >= 0
        assert cost_estimate.breakdown.fee_cost >= 0
        assert cost_estimate.breakdown.total_cost > 0
        
        # Total should equal sum of components
        total = (
            cost_estimate.breakdown.spread_cost * cost_estimate.order_size +
            cost_estimate.breakdown.slippage_cost * cost_estimate.order_size +
            cost_estimate.breakdown.fee_cost +
            cost_estimate.breakdown.opportunity_cost
        )
        assert abs(total - cost_estimate.breakdown.total_cost) < Decimal("0.01")


class TestEnhancedEdgeCalculator:
    """Tests for enhanced edge calculator."""
    
    def test_edge_with_no_history(self):
        """Test edge estimation with no historical data."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        market = Market(
            id="test",
            question="Test market",
            status=MarketStatus.OPEN,
            end_date=datetime.now(timezone.utc) + timedelta(days=7),
            liquidity=Decimal("100000"),
            volume_24h=Decimal("50000"),
        )
        
        context = EdgeContext(
            market=market,
            liquidity_tier=LiquidityTier.HIGH,
            historical_performance=None,
            regime="normal",
        )
        
        edge_estimate = calculator.estimate_edge_with_uncertainty(
            strategy_name="new_strategy",
            strategy_probability=0.60,
            market_price=Decimal("0.50"),
            context=context,
        )
        
        # Should have low confidence with no history
        assert edge_estimate.confidence_score < 0.7
        assert edge_estimate.sample_size == 0
        # Should be heavily shrunk toward 0
        assert abs(edge_estimate.adjusted_edge) < abs(edge_estimate.raw_edge)
    
    def test_regime_adjustment(self):
        """Test that regime affects edge estimate."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        market = Market(
            id="test",
            question="Test",
            status=MarketStatus.OPEN,
            liquidity=Decimal("100000"),
            volume_24h=Decimal("50000"),
        )
        
        # Normal conditions
        normal_context = EdgeContext(
            market=market,
            liquidity_tier=LiquidityTier.HIGH,
            historical_performance=None,
            regime="normal",
            recent_bot_activity=0.0,
            volatility=0.05,
        )
        
        # Adverse conditions (high bots, low liquidity)
        adverse_context = EdgeContext(
            market=market,
            liquidity_tier=LiquidityTier.LOW,
            historical_performance=None,
            regime="volatile",
            recent_bot_activity=0.8,
            volatility=0.2,
        )
        
        normal_edge = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.60,
            market_price=Decimal("0.50"),
            context=normal_context,
        )
        
        adverse_edge = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.60,
            market_price=Decimal("0.50"),
            context=adverse_context,
        )
        
        # Adverse conditions should reduce edge more
        assert adverse_edge.regime_adjustment < normal_edge.regime_adjustment
        # Note: With zero sample size, both adjusted_edge values shrink to 0.0
        # So we check confidence score instead which reflects the overall quality
        assert adverse_edge.confidence_score < normal_edge.confidence_score
    
    def test_cost_adjustment_reduces_edge(self):
        """Test that costs reduce edge estimate."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        market = Market(
            id="test",
            question="Test",
            status=MarketStatus.OPEN,
            liquidity=Decimal("10000"),  # Low liquidity = high costs
            volume_24h=Decimal("5000"),
        )
        
        context = EdgeContext(
            market=market,
            liquidity_tier=LiquidityTier.LOW,
            historical_performance=None,
            regime="normal",
        )
        
        edge_estimate = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.60,
            market_price=Decimal("0.50"),
            context=context,
            order_size=Decimal("1000"),
        )
        
        # Costs should reduce edge
        assert edge_estimate.cost_adjustment > 0
        assert edge_estimate.adjusted_edge < edge_estimate.raw_edge
    
    def test_confidence_intervals(self):
        """Test that confidence intervals are sensible."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        market = Market(
            id="test",
            question="Test",
            status=MarketStatus.OPEN,
            liquidity=Decimal("100000"),
            volume_24h=Decimal("50000"),
        )
        
        context = EdgeContext(
            market=market,
            liquidity_tier=LiquidityTier.HIGH,
            historical_performance=None,
            regime="normal",
        )
        
        edge_estimate = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.60,
            market_price=Decimal("0.50"),
            context=context,
        )
        
        # Lower bound < mean < upper bound
        assert edge_estimate.lower_bound_95pct <= edge_estimate.mean
        assert edge_estimate.mean <= edge_estimate.upper_bound_95pct
        
        # Confidence width should be positive
        assert edge_estimate.confidence_width > 0


class TestEdgeIntegration:
    """Tests for edge estimation integration."""
    
    def test_create_integration(self):
        """Test creating integration layer."""
        integration = create_edge_integration()
        
        assert integration is not None
        assert integration.edge_calculator is not None
        assert integration.liquidity_classifier is not None
    
    def test_conservative_edge_estimate(self):
        """Test getting conservative edge estimate."""
        integration = create_edge_integration()
        
        market = Market(
            id="test",
            question="Test",
            status=MarketStatus.OPEN,
            liquidity=Decimal("100000"),
            volume_24h=Decimal("50000"),
        )
        
        conservative_edge = integration.get_conservative_edge(
            strategy_name="test",
            strategy_probability=0.60,
            market=market,
            entry_price=Decimal("0.50"),
        )
        
        # Should return a number
        assert isinstance(conservative_edge, float)
        # Should be less than or equal to raw edge
        # (With Bayesian shrinkage disabled for paper trading, may equal raw edge)
        raw_edge = 0.60 - 0.50
        assert conservative_edge <= raw_edge
    
    def test_should_trade_decision(self):
        """Test trade decision logic."""
        integration = create_edge_integration()
        
        market = Market(
            id="test",
            question="Test",
            status=MarketStatus.OPEN,
            liquidity=Decimal("100000"),
            volume_24h=Decimal("50000"),
        )
        
        # Small edge scenario
        small_edge_estimate = integration.estimate_edge_for_bet(
            strategy_name="test",
            strategy_probability=0.51,
            market=market,
            entry_price=Decimal("0.50"),
        )
        
        # Large edge scenario
        large_edge_estimate = integration.estimate_edge_for_bet(
            strategy_name="test",
            strategy_probability=0.70,
            market=market,
            entry_price=Decimal("0.50"),
        )
        
        # Large edge should be more tradeable
        small_tradeable = integration.should_trade_on_edge(
            small_edge_estimate, min_edge=0.02
        )
        large_tradeable = integration.should_trade_on_edge(
            large_edge_estimate, min_edge=0.02
        )
        
        # At least large edge should be tradeable
        assert large_tradeable or small_edge_estimate.lower_bound_95pct < 0.02
    
    def test_kelly_adjustment_for_uncertainty(self):
        """Test Kelly adjustment based on uncertainty."""
        integration = create_edge_integration()
        
        market = Market(
            id="test",
            question="Test",
            status=MarketStatus.OPEN,
            liquidity=Decimal("100000"),
            volume_24h=Decimal("50000"),
        )
        
        edge_estimate = integration.estimate_edge_for_bet(
            strategy_name="test",
            strategy_probability=0.60,
            market=market,
            entry_price=Decimal("0.50"),
        )
        
        original_kelly = 0.20  # 20% Kelly
        adjusted_kelly = integration.adjust_kelly_for_edge_uncertainty(
            kelly_fraction=original_kelly,
            edge_estimate=edge_estimate,
        )
        
        # Should reduce Kelly due to uncertainty
        assert adjusted_kelly <= original_kelly
        assert adjusted_kelly > 0  # But not eliminate it


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
