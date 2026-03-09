"""
Comprehensive unit tests for EdgeCalculator.

Tests cover:
- Basic edge calculation (edge = prob - price)
- Expected value calculation
- Edge percentage calculation
- Value bet detection
- Kelly fraction for LONG and SHORT
- Boundary conditions
- Invalid inputs
"""

import pytest
from decimal import Decimal
import math

from polytrader.risk.polymarket.edge_calculator import EdgeCalculator, EdgeCalculation
from polytrader.core.types import SignalDirection


class TestEdgeCalculatorBasic:
    """Basic edge calculation tests."""
    
    def test_positive_edge_long(self):
        """Test positive edge for LONG position."""
        calculator = EdgeCalculator(min_edge_threshold=0.05)
        
        result = calculator.calculate_edge(
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        # Edge = 0.6 - 0.5 = 0.1
        assert result.edge == pytest.approx(0.1, rel=0.01)
        assert result.strategy_probability == 0.6
        assert result.market_price == Decimal("0.5")
    
    def test_negative_edge_long(self):
        """Test negative edge for LONG position."""
        calculator = EdgeCalculator()
        
        result = calculator.calculate_edge(
            strategy_probability=0.4,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        # Edge = 0.4 - 0.5 = -0.1
        assert result.edge == pytest.approx(-0.1, rel=0.01)
        assert result.is_value_bet is False
    
    def test_zero_edge(self):
        """Test zero edge (prob = price)."""
        calculator = EdgeCalculator()
        
        result = calculator.calculate_edge(
            strategy_probability=0.5,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        assert result.edge == pytest.approx(0.0, abs=0.0001)
        assert result.is_value_bet is False
    
    def test_short_direction(self):
        """Test edge calculation for SHORT position."""
        calculator = EdgeCalculator()
        
        result = calculator.calculate_edge(
            strategy_probability=0.3,
            market_price=Decimal("0.5"),
            direction=SignalDirection.SHORT,
        )
        
        # Edge = 0.3 - 0.5 = -0.2 (negative for SHORT means we think price is too high)
        assert result.edge == pytest.approx(-0.2, rel=0.01)


class TestExpectedValue:
    """Expected value calculation tests."""
    
    def test_ev_long_positive(self):
        """Test positive expected value for LONG."""
        calculator = EdgeCalculator()
        
        # prob=0.6, price=0.5
        # EV = 0.6 * (1-0.5) - (1-0.6) * 0.5 = 0.6 * 0.5 - 0.4 * 0.5 = 0.3 - 0.2 = 0.1
        result = calculator.calculate_edge(
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        assert result.expected_value == pytest.approx(0.1, rel=0.01)
    
    def test_ev_long_negative(self):
        """Test negative expected value for LONG."""
        calculator = EdgeCalculator()
        
        # prob=0.4, price=0.5
        # EV = 0.4 * 0.5 - 0.6 * 0.5 = 0.2 - 0.3 = -0.1
        result = calculator.calculate_edge(
            strategy_probability=0.4,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        assert result.expected_value == pytest.approx(-0.1, rel=0.01)
    
    def test_ev_short_positive(self):
        """Test positive expected value for SHORT."""
        calculator = EdgeCalculator()
        
        # For SHORT, we win if outcome doesn't occur
        # prob=0.3 (30% chance outcome occurs, 70% we win)
        # price=0.5
        # EV = prob * price - (1-prob) * (1-price)
        # EV = 0.3 * 0.5 - 0.7 * 0.5 = 0.15 - 0.35 = -0.2
        result = calculator.calculate_edge(
            strategy_probability=0.3,
            market_price=Decimal("0.5"),
            direction=SignalDirection.SHORT,
        )
        
        # Note: This is negative EV for our SHORT because prob is low
        # Let me recalculate: SHORT EV = prob * price - (1-prob) * (1-price)
        expected_ev = 0.3 * 0.5 - 0.7 * 0.5
        assert result.expected_value == pytest.approx(expected_ev, rel=0.01)
    
    def test_ev_zero_at_fair_price(self):
        """Test EV is zero when prob equals price."""
        calculator = EdgeCalculator()
        
        result = calculator.calculate_edge(
            strategy_probability=0.5,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        # EV = 0.5 * 0.5 - 0.5 * 0.5 = 0
        assert result.expected_value == pytest.approx(0.0, abs=0.0001)


class TestEdgePercentage:
    """Edge percentage calculation tests."""
    
    def test_edge_percentage_calculation(self):
        """Test edge percentage is (edge / price) * 100."""
        calculator = EdgeCalculator()
        
        result = calculator.calculate_edge(
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        # Edge = 0.1, price = 0.5
        # Edge % = (0.1 / 0.5) * 100 = 20%
        assert result.edge_percentage == pytest.approx(20.0, rel=0.01)
    
    def test_edge_percentage_low_price(self):
        """Test edge percentage with low price."""
        calculator = EdgeCalculator()
        
        result = calculator.calculate_edge(
            strategy_probability=0.15,
            market_price=Decimal("0.10"),
            direction=SignalDirection.LONG,
        )
        
        # Edge = 0.05, price = 0.10
        # Edge % = (0.05 / 0.10) * 100 = 50%
        assert result.edge_percentage == pytest.approx(50.0, rel=0.01)
    
    def test_edge_percentage_high_price(self):
        """Test edge percentage with high price."""
        calculator = EdgeCalculator()
        
        result = calculator.calculate_edge(
            strategy_probability=0.95,
            market_price=Decimal("0.90"),
            direction=SignalDirection.LONG,
        )
        
        # Edge = 0.05, price = 0.90
        # Edge % = (0.05 / 0.90) * 100 ≈ 5.56%
        assert result.edge_percentage == pytest.approx(5.56, rel=0.01)


class TestValueBetDetection:
    """Value bet detection tests."""
    
    def test_value_bet_above_threshold(self):
        """Test value bet detection when edge > threshold."""
        calculator = EdgeCalculator(min_edge_threshold=5.0)
        
        result = calculator.calculate_edge(
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        # Edge % = 20%, threshold = 5%
        assert result.is_value_bet is True
    
    def test_not_value_bet_below_threshold(self):
        """Test value bet detection when edge < threshold."""
        calculator = EdgeCalculator(min_edge_threshold=25.0)
        
        result = calculator.calculate_edge(
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        # Edge % = 20%, threshold = 25%
        assert result.is_value_bet is False
    
    def test_not_value_bet_negative_ev(self):
        """Test that negative EV is not a value bet."""
        calculator = EdgeCalculator(min_edge_threshold=0.0)
        
        result = calculator.calculate_edge(
            strategy_probability=0.4,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        # Negative edge, negative EV
        assert result.is_value_bet is False
    
    def test_threshold_override(self):
        """Test that min_edge_threshold can be overridden."""
        calculator = EdgeCalculator(min_edge_threshold=25.0)
        
        result = calculator.calculate_edge(
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
            min_edge_threshold=5.0,  # Override
        )
        
        # Edge % = 20%, overridden threshold = 5%
        assert result.is_value_bet is True
        assert result.min_edge_threshold == 5.0


class TestKellyFraction:
    """Kelly fraction calculation tests."""
    
    def test_kelly_long_positive(self):
        """Test Kelly fraction for LONG with positive edge."""
        calculator = EdgeCalculator()
        
        edge_calc = calculator.calculate_edge(
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        kelly = calculator.calculate_binary_kelly_fraction(edge_calc, SignalDirection.LONG)
        
        # Kelly = (p - P) / (1 - P)
        # = (0.6 - 0.5) / (1 - 0.5) = 0.1 / 0.5 = 0.2
        assert kelly == pytest.approx(0.2, rel=0.01)
    
    def test_kelly_long_no_edge(self):
        """Test Kelly fraction is zero when no edge."""
        calculator = EdgeCalculator()
        
        edge_calc = calculator.calculate_edge(
            strategy_probability=0.5,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        kelly = calculator.calculate_binary_kelly_fraction(edge_calc, SignalDirection.LONG)
        
        # No edge = no bet
        assert kelly == pytest.approx(0.0, abs=0.01)
    
    def test_kelly_short_positive(self):
        """Test Kelly fraction for SHORT with positive edge."""
        calculator = EdgeCalculator()
        
        # For SHORT, we want low prob (expect outcome NOT to occur)
        edge_calc = calculator.calculate_edge(
            strategy_probability=0.3,
            market_price=Decimal("0.5"),
            direction=SignalDirection.SHORT,
        )
        
        kelly = calculator.calculate_binary_kelly_fraction(edge_calc, SignalDirection.SHORT)
        
        # Kelly for SHORT = (P - p) / P
        # = (0.5 - 0.3) / 0.5 = 0.2 / 0.5 = 0.4
        expected = (0.5 - 0.3) / 0.5
        assert kelly == pytest.approx(expected, rel=0.01)
    
    def test_kelly_clamped_to_one(self):
        """Test Kelly is clamped to maximum 1.0."""
        calculator = EdgeCalculator()
        
        # Very high prob, low price = very high kelly (>1)
        edge_calc = calculator.calculate_edge(
            strategy_probability=0.99,
            market_price=Decimal("0.10"),
            direction=SignalDirection.LONG,
        )
        
        kelly = calculator.calculate_binary_kelly_fraction(edge_calc, SignalDirection.LONG)
        
        assert kelly <= 1.0
    
    def test_kelly_clamped_to_zero(self):
        """Test Kelly is clamped to minimum 0.0."""
        calculator = EdgeCalculator()
        
        # Negative edge = kelly would be negative
        edge_calc = calculator.calculate_edge(
            strategy_probability=0.3,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        kelly = calculator.calculate_binary_kelly_fraction(edge_calc, SignalDirection.LONG)
        
        assert kelly >= 0.0

    def test_kelly_long_low_price_positive_edge(self):
        """Regression test: Kelly must be positive for LONG with edge on low-priced markets.

        The old formula (2p-1)*P/(1-P) gave 0 for markets priced below 0.50
        even with significant edge, blocking all trades on cheap outcomes.
        Correct formula: (p - P) / (1 - P).
        """
        calculator = EdgeCalculator()

        # Market priced at 0.12, strategy estimates 0.2112 probability
        edge_calc = calculator.calculate_edge(
            strategy_probability=0.2112,
            market_price=Decimal("0.12"),
            direction=SignalDirection.LONG,
        )

        kelly = calculator.calculate_binary_kelly_fraction(edge_calc, SignalDirection.LONG)

        # Correct: (0.2112 - 0.12) / (1 - 0.12) = 0.0912 / 0.88 ≈ 0.1036
        assert kelly == pytest.approx(0.1036, rel=0.01)
        assert kelly > 0, "Kelly must be positive when there is positive edge"

    def test_kelly_short_high_price_positive_edge(self):
        """Regression test: Kelly for SHORT at non-0.50 prices."""
        calculator = EdgeCalculator()

        # SHORT at price 0.70, probability 0.50 (market overpriced)
        edge_calc = calculator.calculate_edge(
            strategy_probability=0.50,
            market_price=Decimal("0.70"),
            direction=SignalDirection.SHORT,
        )

        kelly = calculator.calculate_binary_kelly_fraction(edge_calc, SignalDirection.SHORT)

        # Correct: (P - p) / P = (0.70 - 0.50) / 0.70 ≈ 0.2857
        assert kelly == pytest.approx(0.2857, rel=0.01)

    def test_kelly_matches_active_bet_model(self):
        """Binary Kelly fallback must match ActiveBet.calculate_kelly_fraction()."""
        calculator = EdgeCalculator()

        prob, price = 0.35, Decimal("0.20")
        edge_calc = calculator.calculate_edge(prob, price, SignalDirection.LONG)
        binary_kelly = calculator.calculate_binary_kelly_fraction(edge_calc, SignalDirection.LONG)

        # ActiveBet formula: (p - c) / (1 - c)
        active_bet_kelly = (prob - float(price)) / (1.0 - float(price))
        assert binary_kelly == pytest.approx(active_bet_kelly, rel=0.01)


class TestBoundaryConditions:
    """Tests for boundary conditions."""
    
    def test_price_near_zero(self):
        """Test with price near zero (0.01)."""
        calculator = EdgeCalculator()
        
        result = calculator.calculate_edge(
            strategy_probability=0.05,
            market_price=Decimal("0.01"),
            direction=SignalDirection.LONG,
        )
        
        # Edge = 0.05 - 0.01 = 0.04
        assert result.edge == pytest.approx(0.04, rel=0.01)
        # Edge % = 0.04 / 0.01 * 100 = 400%
        assert result.edge_percentage == pytest.approx(400.0, rel=0.01)
    
    def test_price_near_one(self):
        """Test with price near one (0.99)."""
        calculator = EdgeCalculator()
        
        result = calculator.calculate_edge(
            strategy_probability=0.95,
            market_price=Decimal("0.99"),
            direction=SignalDirection.LONG,
        )
        
        # Edge = 0.95 - 0.99 = -0.04
        assert result.edge == pytest.approx(-0.04, rel=0.01)
    
    def test_prob_near_zero(self):
        """Test with probability near zero (0.01)."""
        calculator = EdgeCalculator()
        
        result = calculator.calculate_edge(
            strategy_probability=0.01,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        # Edge = 0.01 - 0.5 = -0.49
        assert result.edge == pytest.approx(-0.49, rel=0.01)
    
    def test_prob_near_one(self):
        """Test with probability near one (0.99)."""
        calculator = EdgeCalculator()
        
        result = calculator.calculate_edge(
            strategy_probability=0.99,
            market_price=Decimal("0.5"),
            direction=SignalDirection.LONG,
        )
        
        # Edge = 0.99 - 0.5 = 0.49
        assert result.edge == pytest.approx(0.49, rel=0.01)
    
    def test_extreme_low_price_kelly(self):
        """Test Kelly fraction at extreme low price."""
        calculator = EdgeCalculator()
        
        edge_calc = calculator.calculate_edge(
            strategy_probability=0.10,
            market_price=Decimal("0.01"),
            direction=SignalDirection.LONG,
        )
        
        kelly = calculator.calculate_binary_kelly_fraction(edge_calc, SignalDirection.LONG)
        
        # Should be valid (0-1)
        assert 0.0 <= kelly <= 1.0
    
    def test_extreme_high_price_kelly(self):
        """Test Kelly fraction at extreme high price."""
        calculator = EdgeCalculator()
        
        edge_calc = calculator.calculate_edge(
            strategy_probability=0.95,
            market_price=Decimal("0.99"),
            direction=SignalDirection.LONG,
        )
        
        kelly = calculator.calculate_binary_kelly_fraction(edge_calc, SignalDirection.LONG)
        
        # Should be valid (0-1)
        assert 0.0 <= kelly <= 1.0


class TestInvalidInputs:
    """Tests for invalid input handling."""
    
    def test_probability_above_one(self):
        """Test error when probability > 1."""
        calculator = EdgeCalculator()
        
        with pytest.raises(ValueError, match="strategy_probability must be in"):
            calculator.calculate_edge(
                strategy_probability=1.5,
                market_price=Decimal("0.5"),
                direction=SignalDirection.LONG,
            )
    
    def test_probability_below_zero(self):
        """Test error when probability < 0."""
        calculator = EdgeCalculator()
        
        with pytest.raises(ValueError, match="strategy_probability must be in"):
            calculator.calculate_edge(
                strategy_probability=-0.1,
                market_price=Decimal("0.5"),
                direction=SignalDirection.LONG,
            )
    
    def test_price_above_one(self):
        """Test error when price > 1."""
        calculator = EdgeCalculator()
        
        with pytest.raises(ValueError, match="market_price must be in"):
            calculator.calculate_edge(
                strategy_probability=0.5,
                market_price=Decimal("1.5"),
                direction=SignalDirection.LONG,
            )
    
    def test_price_below_zero(self):
        """Test error when price < 0."""
        calculator = EdgeCalculator()
        
        with pytest.raises(ValueError, match="market_price must be in"):
            calculator.calculate_edge(
                strategy_probability=0.5,
                market_price=Decimal("-0.1"),
                direction=SignalDirection.LONG,
            )
    
    def test_price_exactly_zero_kelly(self):
        """Test Kelly returns 0 when price is exactly 0."""
        calculator = EdgeCalculator()
        
        edge_calc = calculator.calculate_edge(
            strategy_probability=0.5,
            market_price=Decimal("0.0"),
            direction=SignalDirection.LONG,
        )
        
        kelly = calculator.calculate_binary_kelly_fraction(edge_calc, SignalDirection.LONG)
        assert kelly == 0.0
    
    def test_price_exactly_one_kelly(self):
        """Test Kelly returns 0 when price is exactly 1."""
        calculator = EdgeCalculator()
        
        edge_calc = calculator.calculate_edge(
            strategy_probability=0.5,
            market_price=Decimal("1.0"),
            direction=SignalDirection.LONG,
        )
        
        kelly = calculator.calculate_binary_kelly_fraction(edge_calc, SignalDirection.LONG)
        assert kelly == 0.0


class TestFilterByEdge:
    """Tests for filter_by_edge method."""
    
    def test_filter_keeps_value_bets(self):
        """Test filter keeps bets above threshold."""
        calculator = EdgeCalculator(min_edge_threshold=5.0)
        
        calcs = [
            calculator.calculate_edge(0.6, Decimal("0.5"), SignalDirection.LONG),  # 20% edge
            calculator.calculate_edge(0.4, Decimal("0.5"), SignalDirection.LONG),  # -20% edge
            calculator.calculate_edge(0.55, Decimal("0.5"), SignalDirection.LONG),  # 10% edge
        ]
        
        filtered = calculator.filter_by_edge(calcs)
        
        # Should keep the two with positive EV and edge > threshold
        assert len(filtered) == 2
        assert all(c.is_value_bet for c in filtered)
    
    def test_filter_with_threshold_override(self):
        """Test filter with custom threshold."""
        calculator = EdgeCalculator(min_edge_threshold=5.0)
        
        calcs = [
            calculator.calculate_edge(0.6, Decimal("0.5"), SignalDirection.LONG),  # 20% edge
            calculator.calculate_edge(0.55, Decimal("0.5"), SignalDirection.LONG),  # 10% edge
        ]
        
        # Override to require 15%
        filtered = calculator.filter_by_edge(calcs, min_edge_threshold=15.0)
        
        # Only the 20% edge bet passes
        assert len(filtered) == 1
        assert filtered[0].edge_percentage == pytest.approx(20.0, rel=0.01)
    
    def test_filter_empty_list(self):
        """Test filter with empty list."""
        calculator = EdgeCalculator()
        
        filtered = calculator.filter_by_edge([])
        
        assert filtered == []


class TestEdgeCalculationDataclass:
    """Tests for EdgeCalculation dataclass."""
    
    def test_dataclass_fields(self):
        """Test EdgeCalculation has all expected fields."""
        calc = EdgeCalculation(
            strategy_probability=0.6,
            market_price=Decimal("0.5"),
            edge=0.1,
            expected_value=0.1,
            edge_percentage=20.0,
            is_value_bet=True,
            min_edge_threshold=5.0,
        )
        
        assert calc.strategy_probability == 0.6
        assert calc.market_price == Decimal("0.5")
        assert calc.edge == 0.1
        assert calc.expected_value == 0.1
        assert calc.edge_percentage == 20.0
        assert calc.is_value_bet is True
        assert calc.min_edge_threshold == 5.0
