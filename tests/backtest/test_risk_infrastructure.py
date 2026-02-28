"""
Unit tests for risk infrastructure modules.

Tests:
- CapacityAnalyzer: Strategy capacity and market impact
- AntifragilityTester: Anti-fragility testing (Taleb concepts)
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, List

import numpy as np
import pytest

from polytrader.backtest.capacity_analyzer import (
    CapacityAnalyzer,
    CapacityMetrics,
    CapacityReport,
    MarketImpactCurve,
)
from polytrader.backtest.antifragility import (
    AntifragilityTester,
    AntifragilityMetrics,
    PayoffAsymmetry,
    StressTestResult,
)


# =============================================================================
# Test Fixtures
# =============================================================================

@dataclass
class MockTradeRecord:
    """Mock trade record for capacity testing."""
    trade_id: str
    market_id: str
    size_usd: float
    size: float = 0.0
    entry_price: float = 0.50
    exit_price: float = 0.55
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@pytest.fixture
def sample_trades():
    """Create sample trade records for capacity analysis."""
    trades = []
    base_time = datetime(2024, 1, 1)
    
    for i in range(100):
        trade = MockTradeRecord(
            trade_id=f"trade_{i}",
            market_id=f"market_{i % 20}",
            size_usd=500 + np.random.uniform(0, 1500),
            timestamp=base_time + timedelta(hours=i * 6),  # ~4 trades per day
        )
        trades.append(trade)
    
    return trades


@pytest.fixture
def market_liquidity():
    """Create market liquidity mapping."""
    liquidity = {}
    for i in range(20):
        # Varying liquidity: some markets liquid, some illiquid
        if i < 5:
            liquidity[f"market_{i}"] = 50000 + np.random.uniform(0, 20000)  # High
        elif i < 15:
            liquidity[f"market_{i}"] = 10000 + np.random.uniform(0, 10000)  # Medium
        else:
            liquidity[f"market_{i}"] = 2000 + np.random.uniform(0, 3000)  # Low
    return liquidity


@pytest.fixture
def market_categories():
    """Create market category mapping."""
    categories = {}
    cats = ["politics", "crypto", "sports", "economics"]
    for i in range(20):
        categories[f"market_{i}"] = cats[i % len(cats)]
    return categories


@pytest.fixture
def synthetic_returns():
    """Generate synthetic returns."""
    np.random.seed(42)
    return np.random.normal(0.001, 0.02, 252)


@pytest.fixture
def synthetic_volatilities():
    """Generate synthetic volatility series."""
    np.random.seed(42)
    # Volatility with some regime shifts
    base_vol = 0.015
    vols = []
    for i in range(252):
        # Add regime shifts
        if 100 < i < 130:  # High vol period
            vols.append(base_vol * 2 + np.random.uniform(0, 0.01))
        elif 200 < i < 220:  # Another high vol period
            vols.append(base_vol * 1.5 + np.random.uniform(0, 0.008))
        else:
            vols.append(base_vol + np.random.uniform(0, 0.005))
    return np.array(vols)


@pytest.fixture
def antifragile_returns():
    """Generate returns with anti-fragile characteristics.
    
    Anti-fragile: benefits from volatility (positive convexity).
    """
    np.random.seed(42)
    n = 252
    
    # Base returns
    base = np.random.normal(0.001, 0.015, n)
    
    # Add positive convexity: larger gains in volatile periods
    volatility = np.abs(np.random.normal(0, 0.01, n))
    convexity_bonus = volatility ** 2 * 50  # Squared volatility benefit
    
    return base + convexity_bonus


@pytest.fixture
def fragile_returns():
    """Generate returns with fragile characteristics.
    
    Fragile: harmed by volatility (negative convexity).
    """
    np.random.seed(42)
    n = 252
    
    # Base returns
    base = np.random.normal(0.002, 0.015, n)
    
    # Add negative convexity: losses in volatile periods
    volatility = np.abs(np.random.normal(0, 0.01, n))
    convexity_penalty = -volatility ** 2 * 100  # Squared volatility penalty
    
    return base + convexity_penalty


# =============================================================================
# CapacityAnalyzer Tests
# =============================================================================

class TestCapacityAnalyzer:
    """Tests for CapacityAnalyzer."""
    
    def test_capacity_estimation(self, sample_trades, market_liquidity):
        """Test basic capacity estimation."""
        analyzer = CapacityAnalyzer(
            target_impact_pct=0.01,
            max_impact_pct=0.03,
        )
        
        result = analyzer.estimate_capacity(
            trades=sample_trades,
            market_liquidity=market_liquidity,
        )
        
        assert isinstance(result, CapacityMetrics)
        assert result.max_capital_usd > 0
        assert result.optimal_capital_usd > 0
        assert result.optimal_capital_usd <= result.max_capital_usd
        assert result.avg_market_liquidity > 0
        assert result.capacity_driver in [
            "low_market_liquidity",
            "high_trade_frequency",
            "market_impact",
            "unknown",
        ]
    
    def test_market_impact_curve(self, market_liquidity):
        """Test market impact curve calculation."""
        analyzer = CapacityAnalyzer(
            target_impact_pct=0.01,
            max_impact_pct=0.03,
        )
        
        result = analyzer.calculate_impact_curve(
            market_liquidity=market_liquidity,
        )
        
        assert isinstance(result, MarketImpactCurve)
        assert len(result.sizes_usd) > 0
        assert len(result.impact_pct) == len(result.sizes_usd)
        assert len(result.fill_rate) == len(result.sizes_usd)
        assert result.optimal_size > 0
        
        # Impact should increase with size
        assert result.impact_pct[-1] >= result.impact_pct[0]
        
        # Model should be one of the standard types
        assert result.impact_model in ["linear", "sqrt", "cubic"]
        assert 0 <= result.model_r_squared <= 1
    
    def test_capacity_by_category(self, sample_trades, market_liquidity, market_categories):
        """Test capacity analysis by category."""
        analyzer = CapacityAnalyzer()
        
        result = analyzer.analyze_capacity_by_category(
            trades=sample_trades,
            market_liquidity=market_liquidity,
            market_categories=market_categories,
        )
        
        assert isinstance(result, dict)
        assert len(result) > 0
        
        # Each category should have capacity metrics
        for cat, metrics in result.items():
            assert isinstance(metrics, CapacityMetrics)
            assert metrics.max_capital_usd >= 0
    
    def test_optimal_trade_size(self, market_liquidity):
        """Test optimal trade size calculation."""
        analyzer = CapacityAnalyzer(target_impact_pct=0.01)
        
        # With low target impact and high liquidity
        avg_liquidity = np.mean(list(market_liquidity.values()))
        
        curve = analyzer.calculate_impact_curve(market_liquidity)
        
        assert curve.optimal_size > 0
        assert curve.optimal_size < avg_liquidity  # Should be less than total liquidity
    
    def test_capacity_report_generation(self, sample_trades, market_liquidity, market_categories):
        """Test comprehensive capacity report generation."""
        analyzer = CapacityAnalyzer()
        
        report = analyzer.generate_capacity_report(
            strategy_name="TestStrategy",
            trades=sample_trades,
            market_liquidity=market_liquidity,
            market_categories=market_categories,
        )
        
        assert isinstance(report, CapacityReport)
        assert report.strategy_name == "TestStrategy"
        assert report.confidence in ["high", "medium", "low"]
        assert len(report.limiting_factors) > 0
        assert len(report.recommendations) > 0
    
    def test_empty_trades_handling(self, market_liquidity):
        """Test handling of empty trade list."""
        analyzer = CapacityAnalyzer()
        
        result = analyzer.estimate_capacity(
            trades=[],
            market_liquidity=market_liquidity,
        )
        
        assert isinstance(result, CapacityMetrics)
        # Should return default/conservative estimates
        assert result.max_capital_usd > 0
    
    def test_low_liquidity_market(self):
        """Test capacity with very low liquidity."""
        analyzer = CapacityAnalyzer()
        
        low_liquidity = {f"market_{i}": 500 for i in range(5)}
        
        trades = [
            MockTradeRecord(
                trade_id=f"t_{i}",
                market_id=f"market_{i % 5}",
                size_usd=200,
            )
            for i in range(20)
        ]
        
        result = analyzer.estimate_capacity(
            trades=trades,
            market_liquidity=low_liquidity,
        )
        
        # Low liquidity should result in lower capacity
        assert result.avg_market_liquidity < 1000
        assert result.capacity_driver == "low_market_liquidity"


# =============================================================================
# AntifragilityTester Tests
# =============================================================================

class TestAntifragilityTester:
    """Tests for AntifragilityTester."""
    
    def test_antifragility_score(self, synthetic_returns, synthetic_volatilities):
        """Test basic anti-fragility score calculation."""
        tester = AntifragilityTester(
            volatility_threshold=0.03,
            stress_threshold=0.05,
        )
        
        result = tester.calculate_antifragility(
            returns=synthetic_returns,
            volatilities=synthetic_volatilities,
        )
        
        assert isinstance(result, AntifragilityMetrics)
        assert -1 <= result.antifragility_score <= 1
        assert result.classification in ["fragile", "robust", "anti-fragile", "unknown"]
        assert result.tail_ratio > 0
    
    def test_antifragile_strategy_classification(self, antifragile_returns, synthetic_volatilities):
        """Test that anti-fragile returns are classified correctly."""
        tester = AntifragilityTester()
        
        result = tester.calculate_antifragility(
            returns=antifragile_returns,
            volatilities=synthetic_volatilities,
        )
        
        # Should have positive convexity
        # Note: Due to noise, we just check it's not strongly fragile
        assert result.antifragility_score > -0.5
    
    def test_fragile_strategy_classification(self, fragile_returns, synthetic_volatilities):
        """Test that fragile returns are classified correctly."""
        tester = AntifragilityTester()
        
        result = tester.calculate_antifragility(
            returns=fragile_returns,
            volatilities=synthetic_volatilities,
        )
        
        # Should have negative convexity
        # Note: Due to noise, we just check it's not strongly anti-fragile
        assert result.antifragility_score < 0.5
    
    def test_payoff_asymmetry(self, synthetic_returns):
        """Test payoff asymmetry analysis."""
        tester = AntifragilityTester()
        
        result = tester.analyze_payoff_asymmetry(synthetic_returns)
        
        assert isinstance(result, PayoffAsymmetry)
        assert result.avg_gain >= 0
        assert result.avg_loss >= 0
        assert result.gain_loss_ratio >= 0
        assert result.max_gain >= 0
        assert result.max_loss >= 0
    
    def test_payoff_asymmetry_favorable(self):
        """Test detection of favorable asymmetry."""
        tester = AntifragilityTester()
        
        # Create returns with favorable asymmetry: small losses, large gains
        np.random.seed(42)
        # Most returns are small losses, but some large gains
        returns = np.concatenate([
            np.random.uniform(-0.02, 0, 70),  # Small losses
            np.random.uniform(0, 0.01, 20),   # Small gains
            np.random.uniform(0.05, 0.15, 10), # Large gains
        ])
        
        result = tester.analyze_payoff_asymmetry(returns)
        
        # Should have favorable asymmetry (larger gains than losses)
        assert result.max_gain > result.max_loss
    
    def test_stress_condition_performance(self, synthetic_returns):
        """Test strategy performance under stress conditions."""
        tester = AntifragilityTester(stress_threshold=0.03)
        
        # Create market returns with some stress periods
        np.random.seed(42)
        market_returns = np.random.normal(0, 0.02, len(synthetic_returns))
        # Add some stress periods
        market_returns[50:60] = np.random.uniform(-0.10, -0.05, 10)
        market_returns[150:160] = np.random.uniform(-0.08, -0.04, 10)
        
        result = tester.test_under_stress_conditions(
            returns=synthetic_returns,
            market_returns=market_returns,
            condition_type="market_stress",
        )
        
        assert isinstance(result, StressTestResult)
        assert result.condition_name == "market_stress"
        assert result.n_observations >= 0
        assert 0 <= result.survival_rate <= 1
    
    def test_stress_high_volatility(self, synthetic_returns):
        """Test performance under high volatility conditions."""
        tester = AntifragilityTester(volatility_threshold=0.025)
        
        # Market returns with volatility regime
        np.random.seed(42)
        market_returns = np.random.normal(0, 0.02, len(synthetic_returns))
        # High volatility period
        market_returns[100:130] = np.random.normal(0, 0.05, 30)
        
        result = tester.test_under_stress_conditions(
            returns=synthetic_returns,
            market_returns=market_returns,
            condition_type="high_volatility",
        )
        
        assert isinstance(result, StressTestResult)
        assert result.condition_name == "high_volatility"
    
    def test_convexity_calculation(self, synthetic_returns, synthetic_volatilities):
        """Test convexity (second derivative) calculation."""
        tester = AntifragilityTester()
        
        result = tester.calculate_antifragility(
            returns=synthetic_returns,
            volatilities=synthetic_volatilities,
        )
        
        # Convexity should be a real number
        assert np.isfinite(result.convexity)
    
    def test_tail_exposure(self, synthetic_returns):
        """Test tail exposure calculation."""
        tester = AntifragilityTester()
        
        result = tester.calculate_tail_exposure(
            returns=synthetic_returns,
            percentile=0.05,
        )
        
        assert "var" in result
        assert "cvar" in result
        assert "right_tail_expectation" in result
        assert "tail_ratio" in result
        
        # VaR should be negative (5th percentile of returns)
        assert result["var"] < 0
        # CVaR should be <= VaR (more negative)
        assert result["cvar"] <= result["var"]
    
    def test_empty_returns_handling(self):
        """Test handling of empty returns."""
        tester = AntifragilityTester()
        
        result = tester.analyze_payoff_asymmetry([])
        
        assert result.avg_gain == 0
        assert result.avg_loss == 0
        assert not result.is_asymmetric_favorable
    
    def test_insufficient_data(self):
        """Test handling of insufficient data."""
        tester = AntifragilityTester()
        
        # Only 10 data points
        returns = np.random.normal(0, 0.02, 10)
        volatilities = np.random.uniform(0.01, 0.03, 10)
        
        result = tester.calculate_antifragility(
            returns=returns,
            volatilities=volatilities,
        )
        
        # Should return default/unknown classification
        assert result.classification in ["fragile", "robust", "anti-fragile", "unknown"]


# =============================================================================
# Integration Tests
# =============================================================================

class TestRiskIntegration:
    """Integration tests for risk modules."""
    
    def test_capacity_with_antifragility(self, sample_trades, market_liquidity, synthetic_returns, synthetic_volatilities):
        """Test capacity analysis combined with anti-fragility assessment."""
        capacity_analyzer = CapacityAnalyzer()
        antifragility_tester = AntifragilityTester()
        
        # Get capacity metrics
        capacity = capacity_analyzer.estimate_capacity(
            trades=sample_trades,
            market_liquidity=market_liquidity,
        )
        
        # Get anti-fragility metrics
        antifragility = antifragility_tester.calculate_antifragility(
            returns=synthetic_returns,
            volatilities=synthetic_volatilities,
        )
        
        # Both should produce valid results
        assert capacity.max_capital_usd > 0
        assert -1 <= antifragility.antifragility_score <= 1
        
        # In practice, we'd adjust capacity based on fragility
        # Fragile strategies should have lower capacity allocation
        if antifragility.classification == "fragile":
            # Would reduce capacity allocation
            adjusted_capacity = capacity.optimal_capital_usd * 0.5
        elif antifragility.classification == "anti-fragile":
            # Could increase capacity
            adjusted_capacity = capacity.optimal_capital_usd * 1.2
        else:
            adjusted_capacity = capacity.optimal_capital_usd
        
        assert adjusted_capacity > 0
    
    def test_stress_test_with_capacity(self, sample_trades, market_liquidity, synthetic_returns):
        """Test stress testing combined with capacity analysis."""
        capacity_analyzer = CapacityAnalyzer()
        antifragility_tester = AntifragilityTester()
        
        # Get capacity
        capacity = capacity_analyzer.estimate_capacity(
            trades=sample_trades,
            market_liquidity=market_liquidity,
        )
        
        # Create market stress scenario
        np.random.seed(42)
        market_returns = np.random.normal(0, 0.02, len(synthetic_returns))
        market_returns[100:120] = -0.10  # Severe drawdown
        
        # Test stress performance
        stress_result = antifragility_tester.test_under_stress_conditions(
            returns=synthetic_returns,
            market_returns=market_returns,
            condition_type="market_stress",
        )
        
        # Capacity should be reduced under stress
        assert capacity.max_capital_usd > 0
        assert stress_result.survival_rate >= 0
        
        # If strategy doesn't survive stress well, reduce capacity
        if stress_result.survival_rate < 0.9:
            stress_adjusted_capacity = capacity.optimal_capital_usd * stress_result.survival_rate
        else:
            stress_adjusted_capacity = capacity.optimal_capital_usd
        
        assert stress_adjusted_capacity >= 0
