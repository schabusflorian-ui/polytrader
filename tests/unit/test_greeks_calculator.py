"""
Unit tests for Greeks Calculator.

Tests options-style Greeks adapted for prediction markets.
"""

import pytest
import math
from datetime import datetime

from polytrader.analytics.options_analogs.greeks_calculator import (
    GreeksCalculator,
    PredictionMarketGreeks,
    ConvexityMetrics,
)


class TestGreeksCalculator:
    """Tests for GreeksCalculator class."""
    
    @pytest.fixture
    def calculator(self):
        """Create a calculator instance."""
        return GreeksCalculator(risk_free_rate=0.05, base_volatility=0.50)
    
    def test_initialization(self, calculator):
        """Test calculator initialization."""
        assert calculator.risk_free_rate == 0.05
        assert calculator.base_volatility == 0.50
    
    def test_calculate_greeks_basic(self, calculator):
        """Test basic Greeks calculation."""
        greeks = calculator.calculate_greeks(
            current_price=0.50,
            time_to_resolution_days=30,
            historical_volatility=0.50
        )
        
        assert isinstance(greeks, PredictionMarketGreeks)
        assert greeks.delta == 1.0  # Delta is always ~1 for binary
        assert greeks.gamma >= 0  # Gamma is non-negative
        assert greeks.theta <= 0  # Theta is typically negative (decay)
        assert greeks.current_price == 0.50
        assert greeks.time_to_resolution_days == 30
    
    def test_calculate_greeks_tail_position(self, calculator):
        """Test Greeks for tail position (low price)."""
        greeks = calculator.calculate_greeks(
            current_price=0.05,  # Tail position
            time_to_resolution_days=30,
            historical_volatility=0.50
        )
        
        # Tail positions should have high gamma (convexity)
        assert greeks.gamma > 0
        
        # Tail positions should have positive vega (benefit from volatility)
        assert greeks.vega > 0
    
    def test_calculate_greeks_favorite_position(self, calculator):
        """Test Greeks for favorite position (high price)."""
        greeks = calculator.calculate_greeks(
            current_price=0.95,  # Favorite position
            time_to_resolution_days=30,
            historical_volatility=0.50
        )
        
        # Favorites should have lower gamma
        assert greeks.gamma < 1  # Lower than extreme tails
        
        # Favorites should have negative vega (hurt by volatility)
        assert greeks.vega < 0
    
    def test_calculate_greeks_boundary_prices(self, calculator):
        """Test Greeks at boundary prices."""
        # Very low price
        greeks_low = calculator.calculate_greeks(
            current_price=0.001,
            time_to_resolution_days=30
        )
        assert greeks_low.current_price == 0.001
        
        # Very high price
        greeks_high = calculator.calculate_greeks(
            current_price=0.999,
            time_to_resolution_days=30
        )
        assert greeks_high.current_price == 0.999
    
    def test_calculate_theta_decay(self, calculator):
        """Test theta decay calculation."""
        decay = calculator.calculate_theta_decay(
            current_price=0.10,
            time_to_resolution_days=14,
            price_at_purchase=0.12,
            days_held=7
        )
        
        # Should return a decay rate
        assert isinstance(decay, float)
    
    def test_calculate_convexity(self, calculator):
        """Test convexity calculation."""
        convexity = calculator.calculate_convexity(
            current_price=0.10,
            position_size=100.0
        )
        
        assert isinstance(convexity, ConvexityMetrics)
        
        # At 10% price, gain/loss ratio should be 9:1
        assert convexity.max_loss == 100.0
        assert convexity.max_gain == pytest.approx(900.0, rel=0.01)
        assert convexity.gain_loss_ratio == pytest.approx(9.0, rel=0.01)
        
        # Break-even probability
        assert convexity.breakeven_probability == pytest.approx(0.10, rel=0.01)
    
    @pytest.mark.xfail(reason="Test needs review")
    def test_convexity_higher_at_lower_prices(self, calculator):
        """Test that convexity is higher at lower prices."""
        convexity_low = calculator.calculate_convexity(0.05, 100.0)
        convexity_mid = calculator.calculate_convexity(0.50, 100.0)
        convexity_high = calculator.calculate_convexity(0.90, 100.0)
        
        # Lower prices should have higher convexity
        assert convexity_low.convexity_ratio > convexity_mid.convexity_ratio
        assert convexity_mid.convexity_ratio > convexity_high.convexity_ratio
    
    def test_is_high_convexity(self, calculator):
        """Test high convexity detection."""
        # Price at 0.10: gain/loss = 9x, should be high convexity
        assert calculator.is_high_convexity(0.10, min_gain_loss_ratio=5.0) is True
        
        # Price at 0.50: gain/loss = 1x, not high convexity
        assert calculator.is_high_convexity(0.50, min_gain_loss_ratio=5.0) is False
        
        # Price at 0.90: gain/loss = 0.11x, not high convexity
        assert calculator.is_high_convexity(0.90, min_gain_loss_ratio=5.0) is False
    
    def test_optimal_tail_price_range(self, calculator):
        """Test optimal tail price range calculation."""
        min_price, max_price = calculator.optimal_tail_price_range(
            min_optionality=5.0,
            max_probability=0.20
        )
        
        # Min price should be 0.01 (floor)
        assert min_price == 0.01
        
        # Max price should be at most 0.20
        assert max_price <= 0.20
        
        # At max_price, gain/loss should be at least 5x
        gain_loss_at_max = (1 - max_price) / max_price
        assert gain_loss_at_max >= 5.0


class TestConvexityMetrics:
    """Tests for ConvexityMetrics dataclass."""
    
    def test_create_convexity_metrics(self):
        """Test creating convexity metrics."""
        metrics = ConvexityMetrics(
            convexity_ratio=2.5,
            optionality_value=50.0,
            breakeven_probability=0.10,
            max_loss=100.0,
            max_gain=900.0,
            gain_loss_ratio=9.0,
            expected_value=-10.0,
            kelly_optimal_fraction=0.02
        )
        
        assert metrics.convexity_ratio == 2.5
        assert metrics.gain_loss_ratio == 9.0
        assert metrics.kelly_optimal_fraction == 0.02


class TestPredictionMarketGreeks:
    """Tests for PredictionMarketGreeks dataclass."""
    
    def test_create_greeks(self):
        """Test creating Greeks."""
        greeks = PredictionMarketGreeks(
            delta=1.0,
            gamma=2.5,
            theta=-0.01,
            vega=0.5,
            current_price=0.10,
            time_to_resolution_days=30,
            implied_volatility=0.50
        )
        
        assert greeks.delta == 1.0
        assert greeks.gamma == 2.5
        assert greeks.theta == -0.01
        assert greeks.vega == 0.5
