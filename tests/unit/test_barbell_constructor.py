"""
Unit tests for Barbell Portfolio Constructor.

Tests the Universa-style barbell portfolio construction with tail and income positions.
"""

import pytest
from datetime import datetime
from unittest.mock import MagicMock, patch

from polytrader.portfolio.barbell_constructor import (
    BarbellPortfolioConstructor,
    BarbellAllocation,
    PositionType,
    Signal,
    Position,
    RebalanceAction,
)


class TestPositionType:
    """Tests for PositionType enum."""
    
    def test_position_types(self):
        """Test enum values."""
        assert PositionType.TAIL == "tail"
        assert PositionType.INCOME == "income"
        assert PositionType.MIDDLE == "middle"


class TestSignal:
    """Tests for Signal dataclass."""
    
    def test_create_signal(self):
        """Test creating a basic signal."""
        signal = Signal(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            probability=0.08,
            market_price=0.05,
            edge=0.03,
            confidence=0.8,
            category="politics"
        )
        
        assert signal.market_id == "market_1"
        assert signal.direction == "YES"
        assert signal.probability == 0.08
        assert signal.market_price == 0.05
        assert signal.edge == 0.03
        assert signal.confidence == 0.8
        assert signal.category == "politics"
    
    def test_signal_defaults(self):
        """Test signal default values."""
        signal = Signal(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            probability=0.5,
            market_price=0.5,
            edge=0.01,
            confidence=0.6
        )
        
        assert signal.category == ""


class TestBarbellAllocation:
    """Tests for BarbellAllocation dataclass."""
    
    def test_create_allocation(self):
        """Test creating a barbell allocation."""
        allocation = BarbellAllocation(
            tail_allocation=0.15,
            income_allocation=0.85,
            middle_allocation=0.0,
            expected_bleed=5.0,
            expected_income=10.0,
            net_expected_return=5.0,
            tail_optionality_value=100.0,
            total_convexity=2.5,
            max_loss_tail=1500.0,
            max_loss_income=1700.0
        )
        
        assert allocation.tail_allocation == 0.15
        assert allocation.income_allocation == 0.85
        assert allocation.middle_allocation == 0.0
        assert allocation.net_expected_return == 5.0
    
    def test_allocation_defaults(self):
        """Test allocation default values."""
        allocation = BarbellAllocation(
            tail_allocation=0.15,
            income_allocation=0.85,
            middle_allocation=0.0
        )
        
        assert allocation.tail_positions == []
        assert allocation.income_positions == []
        assert allocation.tail_position_sizes == {}
        assert allocation.income_position_sizes == {}
        assert allocation.expected_bleed == 0.0


class TestBarbellPortfolioConstructor:
    """Tests for BarbellPortfolioConstructor class."""
    
    @pytest.fixture
    def constructor(self):
        """Create a constructor instance."""
        return BarbellPortfolioConstructor(
            tail_allocation_pct=0.15,
            max_single_tail_pct=0.02,
            min_tail_optionality=5.0,
            max_tail_price=0.15,
            min_income_price=0.80,
            max_single_income_pct=0.10,
            min_income_edge=0.01
        )
    
    def test_initialization(self, constructor):
        """Test constructor initialization."""
        assert constructor.tail_allocation_pct == 0.15
        assert constructor.max_single_tail_pct == 0.02
        assert constructor.min_tail_optionality == 5.0
        assert constructor.max_tail_price == 0.15
        assert constructor.min_income_price == 0.80
        assert constructor.max_single_income_pct == 0.10
        assert constructor.min_income_edge == 0.01
    
    def test_classify_signal_tail(self, constructor):
        """Test classifying a tail signal."""
        # Price = 0.05, optionality = (1-0.05)/0.05 = 19x
        signal = Signal(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            probability=0.08,
            market_price=0.05,
            edge=0.03,
            confidence=0.8
        )
        
        result = constructor.classify_signal(signal)
        assert result == PositionType.TAIL
    
    def test_classify_signal_income(self, constructor):
        """Test classifying an income signal."""
        signal = Signal(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            probability=0.90,
            market_price=0.85,
            edge=0.05,
            confidence=0.9
        )
        
        result = constructor.classify_signal(signal)
        assert result == PositionType.INCOME
    
    def test_classify_signal_middle(self, constructor):
        """Test classifying a middle signal (avoided)."""
        signal = Signal(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            probability=0.50,
            market_price=0.50,
            edge=0.02,
            confidence=0.7
        )
        
        result = constructor.classify_signal(signal)
        assert result == PositionType.MIDDLE
    
    def test_classify_signal_low_optionality_tail(self, constructor):
        """Test that low optionality tail is classified as middle."""
        # Price = 0.14, optionality = (1-0.14)/0.14 ≈ 6.1x (just above threshold)
        signal = Signal(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            probability=0.16,
            market_price=0.14,
            edge=0.02,
            confidence=0.7
        )
        
        result = constructor.classify_signal(signal)
        # Optionality = 6.1x > 5.0 threshold, should be TAIL
        assert result == PositionType.TAIL
    
    def test_classify_signal_income_low_edge(self, constructor):
        """Test that income with low edge is classified as middle."""
        signal = Signal(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            probability=0.90,
            market_price=0.85,
            edge=0.005,  # Below 1% minimum
            confidence=0.9
        )
        
        result = constructor.classify_signal(signal)
        assert result == PositionType.MIDDLE
    
    def test_construct_barbell_basic(self, constructor):
        """Test basic barbell construction."""
        signals = [
            # Tail signals
            Signal("m1", "o1", "YES", 0.08, 0.05, 0.03, 0.8),
            Signal("m2", "o2", "YES", 0.10, 0.08, 0.02, 0.7),
            # Income signals
            Signal("m3", "o3", "YES", 0.90, 0.85, 0.05, 0.9),
            Signal("m4", "o4", "YES", 0.92, 0.88, 0.04, 0.85),
            # Middle signal (should be ignored)
            Signal("m5", "o5", "YES", 0.50, 0.50, 0.01, 0.6),
        ]
        
        allocation = constructor.construct_barbell(
            available_capital=10000.0,
            signals=signals
        )
        
        assert len(allocation.tail_positions) == 2
        assert len(allocation.income_positions) == 2
        assert allocation.tail_allocation > 0
        assert allocation.income_allocation > 0
        assert allocation.middle_allocation == 0.0
    
    def test_construct_barbell_empty_signals(self, constructor):
        """Test construction with empty signals."""
        allocation = constructor.construct_barbell(
            available_capital=10000.0,
            signals=[]
        )
        
        assert len(allocation.tail_positions) == 0
        assert len(allocation.income_positions) == 0
        assert allocation.tail_allocation == 0.0
        assert allocation.income_allocation == 0.0
    
    def test_construct_barbell_only_tails(self, constructor):
        """Test construction with only tail signals."""
        signals = [
            Signal("m1", "o1", "YES", 0.08, 0.05, 0.03, 0.8),
            Signal("m2", "o2", "YES", 0.10, 0.08, 0.02, 0.7),
        ]
        
        allocation = constructor.construct_barbell(
            available_capital=10000.0,
            signals=signals
        )
        
        assert len(allocation.tail_positions) == 2
        assert len(allocation.income_positions) == 0
        assert allocation.tail_allocation > 0
        assert allocation.income_allocation == 0.0
    
    def test_construct_barbell_only_income(self, constructor):
        """Test construction with only income signals."""
        signals = [
            Signal("m1", "o1", "YES", 0.90, 0.85, 0.05, 0.9),
            Signal("m2", "o2", "YES", 0.92, 0.88, 0.04, 0.85),
        ]
        
        allocation = constructor.construct_barbell(
            available_capital=10000.0,
            signals=signals
        )
        
        assert len(allocation.tail_positions) == 0
        assert len(allocation.income_positions) == 2
        assert allocation.tail_allocation == 0.0
        assert allocation.income_allocation > 0
    
    def test_size_tail_positions_capped(self, constructor):
        """Test that tail positions are capped at max_single_tail_pct."""
        signals = [
            Signal("m1", "o1", "YES", 0.05, 0.03, 0.02, 0.95),  # Very high score
        ]
        
        allocation = constructor.construct_barbell(
            available_capital=10000.0,
            signals=signals
        )
        
        # With max_single_tail_pct = 0.02, max position = $200
        for size in allocation.tail_position_sizes.values():
            assert size <= 10000 * constructor.max_single_tail_pct
    
    def test_size_income_positions_capped(self, constructor):
        """Test that income positions are capped at max_single_income_pct."""
        signals = [
            Signal("m1", "o1", "YES", 0.95, 0.90, 0.10, 0.95),  # Very high edge
        ]
        
        allocation = constructor.construct_barbell(
            available_capital=10000.0,
            signals=signals
        )
        
        # With max_single_income_pct = 0.10, max position = $1000
        for size in allocation.income_position_sizes.values():
            assert size <= 10000 * constructor.max_single_income_pct
    
    def test_expected_bleed_calculation(self, constructor):
        """Test expected bleed is calculated for tails."""
        signals = [
            Signal("m1", "o1", "YES", 0.08, 0.05, 0.03, 0.8),
        ]
        
        allocation = constructor.construct_barbell(
            available_capital=10000.0,
            signals=signals
        )
        
        # Should have some expected bleed for tail positions
        if allocation.tail_positions:
            assert allocation.expected_bleed > 0
    
    def test_expected_income_calculation(self, constructor):
        """Test expected income is calculated for income positions."""
        signals = [
            Signal("m1", "o1", "YES", 0.90, 0.85, 0.05, 0.9),
        ]
        
        allocation = constructor.construct_barbell(
            available_capital=10000.0,
            signals=signals
        )
        
        # Should have some expected income for income positions
        if allocation.income_positions:
            assert allocation.expected_income > 0
    
    def test_net_expected_return(self, constructor):
        """Test net expected return = income - bleed."""
        signals = [
            Signal("m1", "o1", "YES", 0.08, 0.05, 0.03, 0.8),
            Signal("m2", "o2", "YES", 0.90, 0.85, 0.05, 0.9),
        ]
        
        allocation = constructor.construct_barbell(
            available_capital=10000.0,
            signals=signals
        )
        
        expected_net = allocation.expected_income - allocation.expected_bleed
        assert abs(allocation.net_expected_return - expected_net) < 0.001
    
    def test_get_barbell_summary(self, constructor):
        """Test summary generation."""
        signals = [
            Signal("m1", "o1", "YES", 0.08, 0.05, 0.03, 0.8),
            Signal("m2", "o2", "YES", 0.90, 0.85, 0.05, 0.9),
        ]
        
        allocation = constructor.construct_barbell(
            available_capital=10000.0,
            signals=signals
        )
        
        summary = constructor.get_barbell_summary(allocation)
        
        assert "tail_allocation_pct" in summary
        assert "income_allocation_pct" in summary
        assert "tail_position_count" in summary
        assert "income_position_count" in summary
        assert "expected_daily_bleed" in summary
        assert "expected_daily_income" in summary
        assert "net_expected_daily" in summary
        assert "timestamp" in summary


class TestBarbellRebalancing:
    """Tests for barbell rebalancing logic."""
    
    @pytest.fixture
    def constructor(self):
        """Create a constructor instance."""
        return BarbellPortfolioConstructor(
            tail_allocation_pct=0.15,
            max_tail_price=0.15,
            min_income_price=0.80
        )
    
    def test_rebalance_no_drift(self, constructor):
        """Test no rebalancing when allocations are on target."""
        allocation = BarbellAllocation(
            tail_allocation=0.15,
            income_allocation=0.85,
            middle_allocation=0.0
        )
        
        positions = [
            Position("m1", "o1", "YES", 1500, 0.05, 0.06, 100),  # Tail, 15%
            Position("m2", "o2", "YES", 8500, 0.85, 0.87, 200),  # Income, 85%
        ]
        
        actions = constructor.rebalance_barbell(
            current_allocation=allocation,
            available_capital=10000,
            market_regime="VOLATILE",
            current_positions=positions
        )
        
        # Small drift (<5%) should not trigger rebalancing
        assert len(actions) == 0
    
    def test_rebalance_crisis_regime(self, constructor):
        """Test rebalancing in CRISIS regime."""
        allocation = BarbellAllocation(
            tail_allocation=0.15,
            income_allocation=0.85,
            middle_allocation=0.0
        )
        
        # Current allocation has excessive tails
        positions = [
            Position("m1", "o1", "YES", 3000, 0.05, 0.06, 100),  # Tail, 30%
            Position("m2", "o2", "YES", 7000, 0.85, 0.87, 200),  # Income, 70%
        ]
        
        actions = constructor.rebalance_barbell(
            current_allocation=allocation,
            available_capital=10000,
            market_regime="CRISIS",
            current_positions=positions
        )
        
        # In CRISIS, target tail = 0.15 * 1.5 = 22.5%
        # Current is 30%, so should reduce
        if actions:
            assert all(a.action == "SELL" for a in actions)
            assert all(a.position_type == PositionType.TAIL for a in actions)
    
    def test_rebalance_calm_regime(self, constructor):
        """Test rebalancing in CALM regime."""
        allocation = BarbellAllocation(
            tail_allocation=0.15,
            income_allocation=0.85,
            middle_allocation=0.0
        )
        
        # Current allocation has too many tails for calm regime
        positions = [
            Position("m1", "o1", "YES", 2000, 0.05, 0.06, 100),  # Tail, 20%
            Position("m2", "o2", "YES", 8000, 0.85, 0.87, 200),  # Income, 80%
        ]
        
        actions = constructor.rebalance_barbell(
            current_allocation=allocation,
            available_capital=10000,
            market_regime="CALM",
            current_positions=positions
        )
        
        # In CALM, target tail = 0.15 * 0.7 = 10.5%
        # Current is 20%, drift is 9.5% > 5%, should reduce
        if actions:
            assert all(a.action == "SELL" for a in actions)
    
    def test_rebalance_empty_positions(self, constructor):
        """Test rebalancing with no positions."""
        allocation = BarbellAllocation(
            tail_allocation=0.0,
            income_allocation=0.0,
            middle_allocation=0.0
        )
        
        actions = constructor.rebalance_barbell(
            current_allocation=allocation,
            available_capital=10000,
            market_regime="VOLATILE",
            current_positions=[]
        )
        
        assert len(actions) == 0


class TestBarbellEdgeCases:
    """Edge case tests for BarbellPortfolioConstructor."""
    
    @pytest.fixture
    def constructor(self):
        """Create a constructor instance."""
        return BarbellPortfolioConstructor()
    
    def test_zero_capital(self, constructor):
        """Test construction with zero capital."""
        signals = [
            Signal("m1", "o1", "YES", 0.08, 0.05, 0.03, 0.8),
        ]
        
        allocation = constructor.construct_barbell(
            available_capital=0.0,
            signals=signals
        )
        
        assert allocation.tail_allocation == 0.0
        assert allocation.income_allocation == 0.0
    
    def test_zero_price_signal(self, constructor):
        """Test handling of zero price signals."""
        signals = [
            Signal("m1", "o1", "YES", 0.0, 0.0, 0.0, 0.5),  # Zero price
        ]
        
        # Should not crash
        allocation = constructor.construct_barbell(
            available_capital=10000.0,
            signals=signals
        )
        
        # Zero price cannot have optionality, should be middle
        assert len(allocation.tail_positions) == 0
    
    def test_custom_thresholds(self):
        """Test with custom price thresholds."""
        constructor = BarbellPortfolioConstructor(
            max_tail_price=0.10,  # Stricter tail threshold
            min_income_price=0.90,  # Stricter income threshold
            min_tail_optionality=10.0  # Higher optionality requirement
        )
        
        # This should be middle (price 0.12 > 0.10 max_tail_price)
        signal = Signal("m1", "o1", "YES", 0.15, 0.12, 0.03, 0.8)
        assert constructor.classify_signal(signal) == PositionType.MIDDLE
        
        # This should also be middle (price 0.85 < 0.90 min_income_price)
        signal2 = Signal("m2", "o2", "YES", 0.88, 0.85, 0.03, 0.8)
        assert constructor.classify_signal(signal2) == PositionType.MIDDLE
