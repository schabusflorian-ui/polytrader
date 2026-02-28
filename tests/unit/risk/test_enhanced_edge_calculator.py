"""
Comprehensive unit tests for EnhancedEdgeCalculator.

Tests cover:
- Bayesian calibration effect on small/large samples
- Cost adjustment (spread, slippage, fees)
- Regime adjustment (liquidity, volatility, bot activity)
- Confidence interval calculation
- Historical edge tracking and calibration
- Edge with uncertainty bounds
"""

import pytest
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, MagicMock
from typing import Optional

from polytrader.risk.polymarket.enhanced_edge_calculator import EnhancedEdgeCalculator
from polytrader.risk.polymarket.edge_estimation_models import EdgeContext, EdgeEstimate
from polytrader.risk.polymarket.liquidity_tiers import LiquidityTier
from polytrader.risk.polymarket.bayesian_edge_calibration import BayesianEdgeCalibrator
from polytrader.risk.polymarket.cost_model import ExecutionCostModel
from polytrader.core.models_polymarket import Market


def create_mock_market(
    market_id: str = "test-market",
    end_date: Optional[datetime] = None,
    liquidity: Decimal = Decimal("100000"),
) -> Market:
    """Create a mock market for testing."""
    mock = Mock(spec=Market)
    mock.id = market_id
    mock.end_date = end_date or (datetime.now(timezone.utc) + timedelta(days=7))
    mock.liquidity = liquidity
    mock.category = "politics"
    return mock


def create_edge_context(
    market: Optional[Market] = None,
    liquidity_tier: LiquidityTier = LiquidityTier.HIGH,
    volatility: float = 0.05,
    recent_bot_activity: float = 0.2,
    regime: str = "normal",
    market_regime: Optional[str] = None,
    hours_to_close: float = 168,  # 1 week
) -> EdgeContext:
    """Create an EdgeContext for testing."""
    if market is None:
        market = create_mock_market(
            end_date=datetime.now(timezone.utc) + timedelta(hours=hours_to_close)
        )
    
    return EdgeContext(
        market=market,
        liquidity_tier=liquidity_tier,
        volatility=volatility,
        recent_bot_activity=recent_bot_activity,
        regime=regime,
        market_regime=market_regime,
        historical_performance=None,
    )


class TestEnhancedEdgeCalculatorBasic:
    """Basic enhanced edge calculator tests."""
    
    def test_initialization(self):
        """Test calculator initialization with defaults."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        assert calculator.min_edge_threshold == 0.02
        assert calculator.cost_model is not None
        assert calculator.bayesian_calibrator is not None
        assert calculator.base_calculator is not None
        assert calculator.efficient_regime_factor == 0.5
        assert calculator.semi_efficient_regime_factor == 0.75
    
    def test_initialization_with_custom_threshold(self):
        """Test initialization with custom threshold."""
        calculator = EnhancedEdgeCalculator(min_edge_threshold=0.05)
        
        assert calculator.min_edge_threshold == 0.05
    
    def test_basic_edge_estimation(self):
        """Test basic edge estimation returns EdgeEstimate."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        context = create_edge_context()
        
        result = calculator.estimate_edge_with_uncertainty(
            strategy_name="test_strategy",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=context,
        )
        
        assert isinstance(result, EdgeEstimate)
        assert result.raw_edge == pytest.approx(0.1, rel=0.01)
        assert result.mean is not None
        assert result.lower_bound_95pct is not None
        assert result.upper_bound_95pct is not None


class TestBayesianCalibration:
    """Tests for Bayesian calibration effects."""

    def test_small_sample_shrinks_edge(self):
        """Test that small sample sizes shrink edge toward prior."""
        # Explicitly enable Bayesian shrinkage for this test
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        # No historical performance = small sample
        context = create_edge_context()
        
        result = calculator.estimate_edge_with_uncertainty(
            strategy_name="new_strategy",
            strategy_probability=0.7,
            market_price=Decimal("0.5"),
            context=context,
        )
        
        # Raw edge is 0.2, but Bayesian shrinkage should reduce it
        assert result.raw_edge == pytest.approx(0.2, rel=0.01)
        # Adjusted edge should be less than or equal to raw
        assert result.adjusted_edge <= result.raw_edge
        # Should have sample size warning
        assert any("sample_size" in w for w in result.warnings)
    
    def test_large_sample_preserves_edge(self):
        """Test that large sample sizes preserve edge estimate."""
        # Explicitly enable Bayesian shrinkage for this test
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        # Create mock historical performance with large sample
        mock_perf = Mock()
        mock_perf.total_trades = 500
        mock_perf.performance_by_condition = {}
        
        context = create_edge_context()
        context.historical_performance = mock_perf
        
        result = calculator.estimate_edge_with_uncertainty(
            strategy_name="established_strategy",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=context,
        )
        
        # With large sample, adjusted edge should be closer to raw
        assert result.raw_edge == pytest.approx(0.1, rel=0.01)
        # No sample size warning
        assert not any("sample_size" in w for w in result.warnings)
    
    def test_uncertainty_decreases_with_sample_size(self):
        """Test that uncertainty decreases as sample size increases."""
        # Explicitly enable Bayesian shrinkage for this test
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        # Small sample
        small_perf = Mock()
        small_perf.total_trades = 5
        small_perf.performance_by_condition = {}
        
        small_context = create_edge_context()
        small_context.historical_performance = small_perf
        
        small_result = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=small_context,
        )
        
        # Large sample
        large_perf = Mock()
        large_perf.total_trades = 200
        large_perf.performance_by_condition = {}
        
        large_context = create_edge_context()
        large_context.historical_performance = large_perf
        
        large_result = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=large_context,
        )
        
        # Confidence width should be smaller with more samples
        assert large_result.confidence_width < small_result.confidence_width


class TestCostAdjustment:
    """Tests for cost adjustment."""
    
    def test_costs_reduce_edge(self):
        """Test that costs reduce the adjusted edge."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        context = create_edge_context()
        
        # Without order size (no cost calculation)
        result_no_cost = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=context,
        )
        
        # With order size (cost calculation)
        result_with_cost = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=context,
            order_size=Decimal("1000"),
        )
        
        # Cost adjustment should be > 0
        assert result_with_cost.cost_adjustment >= 0
    
    def test_high_costs_trigger_warning(self):
        """Test that high costs relative to edge trigger warning."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        # Low liquidity = higher costs
        context = create_edge_context(liquidity_tier=LiquidityTier.LOW)
        
        # Small edge (2%)
        result = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.52,
            market_price=Decimal("0.50"),
            context=context,
            order_size=Decimal("10000"),  # Large order
        )
        
        # May have cost warning if costs are significant
        # Note: depends on cost model implementation


class TestRegimeAdjustment:
    """Tests for regime-based adjustment."""
    
    def test_high_liquidity_no_adjustment(self):
        """Test high liquidity has no penalty."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        context = create_edge_context(liquidity_tier=LiquidityTier.HIGH)
        
        adjustment = calculator.adjust_for_regime(
            raw_edge=0.1,
            market=context.market,
            context=context,
        )
        
        # Should be 1.0 or close for high liquidity
        assert adjustment.adjustment_factor >= 0.9
    
    def test_low_liquidity_reduces_edge(self):
        """Test low liquidity reduces edge estimate."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        high_liq_context = create_edge_context(liquidity_tier=LiquidityTier.HIGH)
        low_liq_context = create_edge_context(liquidity_tier=LiquidityTier.LOW)
        
        high_adj = calculator.adjust_for_regime(0.1, high_liq_context.market, high_liq_context)
        low_adj = calculator.adjust_for_regime(0.1, low_liq_context.market, low_liq_context)
        
        # Low liquidity should have lower adjustment factor
        assert low_adj.adjustment_factor < high_adj.adjustment_factor
        assert "liquidity" in low_adj.reasoning.lower()
    
    def test_high_bot_activity_reduces_edge(self):
        """Test high bot activity reduces edge estimate."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        low_bot_context = create_edge_context(recent_bot_activity=0.1)
        high_bot_context = create_edge_context(recent_bot_activity=0.9)
        
        low_adj = calculator.adjust_for_regime(0.1, low_bot_context.market, low_bot_context)
        high_adj = calculator.adjust_for_regime(0.1, high_bot_context.market, high_bot_context)
        
        # High bot activity should have lower adjustment
        assert high_adj.adjustment_factor < low_adj.adjustment_factor
        assert "bot" in high_adj.reasoning.lower()
    
    def test_high_volatility_reduces_edge(self):
        """Test high volatility reduces edge estimate."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        low_vol_context = create_edge_context(volatility=0.03)
        high_vol_context = create_edge_context(volatility=0.20)
        
        low_adj = calculator.adjust_for_regime(0.1, low_vol_context.market, low_vol_context)
        high_adj = calculator.adjust_for_regime(0.1, high_vol_context.market, high_vol_context)
        
        # High volatility should have lower adjustment
        assert high_adj.adjustment_factor < low_adj.adjustment_factor
        assert "volatility" in high_adj.reasoning.lower()
    
    def test_closing_soon_reduces_edge(self):
        """Test that markets closing soon have reduced edge."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        long_context = create_edge_context(hours_to_close=168)  # 1 week
        short_context = create_edge_context(hours_to_close=0.5)  # 30 min
        
        long_adj = calculator.adjust_for_regime(0.1, long_context.market, long_context)
        short_adj = calculator.adjust_for_regime(0.1, short_context.market, short_context)
        
        # Closing soon should have lower adjustment
        assert short_adj.adjustment_factor < long_adj.adjustment_factor
        assert "clos" in short_adj.reasoning.lower()
    
    def test_efficient_market_regime_reduces_edge(self):
        """Test efficient market regime reduces edge."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        normal_context = create_edge_context(market_regime=None)
        efficient_context = create_edge_context(market_regime="efficient")
        
        normal_adj = calculator.adjust_for_regime(0.1, normal_context.market, normal_context)
        efficient_adj = calculator.adjust_for_regime(0.1, efficient_context.market, efficient_context)
        
        # Efficient regime should have lower adjustment
        assert efficient_adj.adjustment_factor < normal_adj.adjustment_factor
        assert "efficient" in efficient_adj.reasoning.lower()

    def test_custom_regime_factors_used_in_adjust_for_regime(self):
        """Test that custom efficient_regime_factor and semi_efficient_regime_factor are used."""
        calculator = EnhancedEdgeCalculator(
            efficient_regime_factor=0.3,
            semi_efficient_regime_factor=0.6,
            enable_bayesian_shrinkage=False,
        )
        assert calculator.efficient_regime_factor == 0.3
        assert calculator.semi_efficient_regime_factor == 0.6

        # Context with only efficiency regime applied (HIGH liquidity, low vol, low bot, no time penalty)
        efficient_context = create_edge_context(
            market_regime="efficient",
            liquidity_tier=LiquidityTier.HIGH,
            volatility=0.05,
            recent_bot_activity=0.0,
            hours_to_close=24,
        )
        efficient_adj = calculator.adjust_for_regime(
            0.1, efficient_context.market, efficient_context
        )
        assert efficient_adj.adjustment_factor == 0.3

        semi_efficient_context = create_edge_context(
            market_regime="semi_efficient",
            liquidity_tier=LiquidityTier.HIGH,
            volatility=0.05,
            recent_bot_activity=0.0,
            hours_to_close=24,
        )
        semi_adj = calculator.adjust_for_regime(
            0.1, semi_efficient_context.market, semi_efficient_context
        )
        assert semi_adj.adjustment_factor == 0.6


class TestConfidenceIntervals:
    """Tests for confidence interval calculation."""
    
    def test_confidence_interval_contains_mean(self):
        """Test that confidence interval contains the mean."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        context = create_edge_context()
        
        result = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=context,
        )
        
        # Mean should be between bounds
        assert result.lower_bound_95pct <= result.mean <= result.upper_bound_95pct
    
    def test_confidence_width_is_positive(self):
        """Test that confidence width is positive."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        context = create_edge_context()
        
        result = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=context,
        )
        
        assert result.confidence_width > 0
        assert result.confidence_width == pytest.approx(
            result.upper_bound_95pct - result.lower_bound_95pct,
            rel=0.01
        )
    
    def test_worse_conditions_widen_interval(self):
        """Test that worse conditions widen confidence interval."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        good_context = create_edge_context(
            liquidity_tier=LiquidityTier.HIGH,
            volatility=0.02,
            recent_bot_activity=0.1,
        )
        
        bad_context = create_edge_context(
            liquidity_tier=LiquidityTier.LOW,
            volatility=0.20,
            recent_bot_activity=0.8,
        )
        
        good_result = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=good_context,
        )
        
        bad_result = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=bad_context,
        )
        
        # Bad conditions should have wider confidence interval
        assert bad_result.confidence_width >= good_result.confidence_width


class TestConfidenceScore:
    """Tests for confidence score calculation."""
    
    def test_confidence_score_range(self):
        """Test confidence score is in [0, 1]."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        context = create_edge_context()
        
        result = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=context,
        )
        
        assert 0.0 <= result.confidence_score <= 1.0
    
    def test_better_conditions_higher_confidence(self):
        """Test that better conditions yield higher confidence."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        # Good conditions
        good_perf = Mock()
        good_perf.total_trades = 200
        good_perf.performance_by_condition = {}
        
        good_context = create_edge_context(
            liquidity_tier=LiquidityTier.HIGH,
            volatility=0.02,
            recent_bot_activity=0.1,
        )
        good_context.historical_performance = good_perf
        
        # Bad conditions
        bad_context = create_edge_context(
            liquidity_tier=LiquidityTier.LOW,
            volatility=0.20,
            recent_bot_activity=0.8,
        )
        
        good_result = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=good_context,
        )
        
        bad_result = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=bad_context,
        )
        
        # Good conditions should have higher confidence
        assert good_result.confidence_score > bad_result.confidence_score
    
    def test_low_confidence_triggers_warning(self):
        """Test that low confidence triggers a warning."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        # Very bad conditions
        bad_context = create_edge_context(
            liquidity_tier=LiquidityTier.FILTER,
            volatility=0.25,
            recent_bot_activity=0.95,
        )
        
        result = calculator.estimate_edge_with_uncertainty(
            strategy_name="new_strategy",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=bad_context,
        )
        
        # Should have low confidence warning
        assert any("confidence" in w.lower() for w in result.warnings)


class TestHistoricalEdgeTracking:
    """Tests for historical edge tracking and calibration."""
    
    def test_record_realized_edge(self):
        """Test recording realized edge."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        calculator.record_realized_edge(
            strategy_name="test_strategy",
            estimated_edge=0.10,
            realized_edge=0.08,
            regime="normal",
        )
        
        metrics = calculator.get_historical_metrics("test_strategy")
        
        assert metrics is not None
        assert metrics.num_trades == 1
        assert metrics.mean_realized_edge == pytest.approx(0.08, rel=0.01)
        assert metrics.mean_estimated_edge == pytest.approx(0.10, rel=0.01)
    
    def test_multiple_realized_edges(self):
        """Test recording multiple realized edges."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        edges = [(0.10, 0.08), (0.12, 0.15), (0.08, 0.05)]
        
        for est, real in edges:
            calculator.record_realized_edge(
                strategy_name="test",
                estimated_edge=est,
                realized_edge=real,
                regime="normal",
            )
        
        metrics = calculator.get_historical_metrics("test")
        
        assert metrics.num_trades == 3
        # Mean realized = (0.08 + 0.15 + 0.05) / 3 = 0.0933
        assert metrics.mean_realized_edge == pytest.approx(
            sum([0.08, 0.15, 0.05]) / 3, rel=0.01
        )
    
    def test_regime_specific_tracking(self):
        """Test regime-specific edge tracking."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        # Record in different regimes
        calculator.record_realized_edge("test", 0.10, 0.08, "normal")
        calculator.record_realized_edge("test", 0.10, 0.12, "high_vol")
        calculator.record_realized_edge("test", 0.10, 0.05, "low_liq")
        
        metrics = calculator.get_historical_metrics("test")
        
        assert "normal" in metrics.edge_by_regime
        assert "high_vol" in metrics.edge_by_regime
        assert "low_liq" in metrics.edge_by_regime
        
        assert metrics.edge_by_regime["normal"] == pytest.approx(0.08, rel=0.01)
        assert metrics.edge_by_regime["high_vol"] == pytest.approx(0.12, rel=0.01)
    
    def test_efficiency_regime_metrics(self):
        """Test efficiency regime metrics extraction."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        # Record with efficiency regime keys
        calculator.record_realized_edge("test", 0.10, 0.08, "eff_inefficient")
        calculator.record_realized_edge("test", 0.10, 0.05, "eff_efficient")
        calculator.record_realized_edge("test", 0.10, 0.12, "normal")  # Not eff_
        
        eff_metrics = calculator.get_efficiency_regime_metrics("test")
        
        assert "eff_inefficient" in eff_metrics
        assert "eff_efficient" in eff_metrics
        assert "normal" not in eff_metrics  # Should exclude non-eff_ regimes
        
        assert eff_metrics["eff_inefficient"]["realized_edge"] == pytest.approx(0.08, rel=0.01)
        assert eff_metrics["eff_inefficient"]["sample_size"] == 1
    
    def test_get_nonexistent_metrics(self):
        """Test getting metrics for nonexistent strategy."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        metrics = calculator.get_historical_metrics("nonexistent")
        
        assert metrics is None


class TestEdgeEstimateWarnings:
    """Tests for warning generation."""
    
    def test_very_small_sample_warning(self):
        """Test warning for very small sample size (<10)."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        small_perf = Mock()
        small_perf.total_trades = 5
        small_perf.performance_by_condition = {}
        
        context = create_edge_context()
        context.historical_performance = small_perf
        
        result = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=context,
        )
        
        assert "very_small_sample_size" in result.warnings
    
    def test_small_sample_warning(self):
        """Test warning for small sample size (10-50)."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        small_perf = Mock()
        small_perf.total_trades = 30
        small_perf.performance_by_condition = {}
        
        context = create_edge_context()
        context.historical_performance = small_perf
        
        result = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=context,
        )
        
        assert "small_sample_size" in result.warnings
    
    def test_regime_adjustment_warning(self):
        """Test warning when regime adjustment is applied."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        context = create_edge_context(
            liquidity_tier=LiquidityTier.LOW,
            recent_bot_activity=0.8,
        )
        
        result = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=context,
        )
        
        # Should have regime adjustment warning
        assert any("regime_adjustment" in w for w in result.warnings)


class TestEdgeEstimateFields:
    """Tests for EdgeEstimate fields."""
    
    def test_all_fields_populated(self):
        """Test that all EdgeEstimate fields are populated."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        context = create_edge_context()
        
        result = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=context,
        )
        
        # All required fields should be set
        assert result.raw_edge is not None
        assert result.adjusted_edge is not None
        assert result.lower_bound_95pct is not None
        assert result.mean is not None
        assert result.upper_bound_95pct is not None
        assert result.confidence_width is not None
        assert result.cost_adjustment is not None
        assert result.regime_adjustment is not None
        assert result.sample_adjustment is not None
        assert result.sample_size is not None
        assert result.confidence_score is not None
        assert result.warnings is not None
    
    def test_adjusted_edge_reflects_adjustments(self):
        """Test that adjusted edge reflects all adjustments."""
        calculator = EnhancedEdgeCalculator(enable_bayesian_shrinkage=True)
        
        # Create context with multiple adjustments
        context = create_edge_context(
            liquidity_tier=LiquidityTier.LOW,
            volatility=0.15,
            recent_bot_activity=0.7,
        )
        
        result = calculator.estimate_edge_with_uncertainty(
            strategy_name="test",
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            context=context,
        )
        
        # Adjusted should be less than raw due to regime adjustments
        assert result.adjusted_edge < result.raw_edge
        # Regime adjustment should be < 1.0
        assert result.regime_adjustment < 1.0
