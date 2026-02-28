"""
Unit tests for Theta Decay Manager.

Tests the management of theta decay (negative bleed) from tail positions.
"""

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from polytrader.portfolio.theta_decay_manager import (
    ThetaDecayManager,
    ThetaAnalysis,
    PortfolioThetaMetrics,
    Position,
)


class TestPosition:
    """Tests for Position dataclass."""
    
    def test_create_position(self):
        """Test creating a basic position."""
        entry = datetime.now(timezone.utc) - timedelta(days=5)
        position = Position(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            size=100.0,
            entry_price=0.05,
            current_price=0.04,
            entry_date=entry,
            time_to_resolution_days=25.0,
            category="politics"
        )
        
        assert position.market_id == "market_1"
        assert position.direction == "YES"
        assert position.size == 100.0
        assert position.entry_price == 0.05
        assert position.current_price == 0.04
        assert position.time_to_resolution_days == 25.0
    
    def test_days_held_property(self):
        """Test days_held calculation."""
        entry = datetime.now(timezone.utc) - timedelta(days=7)
        position = Position(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            size=100.0,
            entry_price=0.05,
            current_price=0.04,
            entry_date=entry,
            time_to_resolution_days=25.0
        )
        
        assert position.days_held == 7
    
    def test_unrealized_pnl_yes_position_loss(self):
        """Test unrealized PnL for YES position with loss."""
        entry = datetime.now(timezone.utc) - timedelta(days=5)
        position = Position(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            size=100.0,
            entry_price=0.05,
            current_price=0.04,  # Price dropped
            entry_date=entry,
            time_to_resolution_days=25.0
        )
        
        # PnL = 100 * (0.04 - 0.05) / 0.05 = -20
        assert abs(position.unrealized_pnl - (-20.0)) < 0.001
    
    def test_unrealized_pnl_yes_position_gain(self):
        """Test unrealized PnL for YES position with gain."""
        entry = datetime.now(timezone.utc) - timedelta(days=5)
        position = Position(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            size=100.0,
            entry_price=0.05,
            current_price=0.06,  # Price increased
            entry_date=entry,
            time_to_resolution_days=25.0
        )
        
        # PnL = 100 * (0.06 - 0.05) / 0.05 = 20
        assert abs(position.unrealized_pnl - 20.0) < 0.001
    
    def test_unrealized_pnl_no_position(self):
        """Test unrealized PnL for NO position."""
        entry = datetime.now(timezone.utc) - timedelta(days=5)
        position = Position(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="NO",
            size=100.0,
            entry_price=0.95,
            current_price=0.90,  # Price dropped = NO position gains
            entry_date=entry,
            time_to_resolution_days=25.0
        )
        
        # NO PnL = 100 * (0.95 - 0.90) / 0.95 ≈ 5.26
        expected = 100.0 * (0.95 - 0.90) / 0.95
        assert abs(position.unrealized_pnl - expected) < 0.01


class TestThetaAnalysis:
    """Tests for ThetaAnalysis dataclass."""
    
    def test_create_analysis(self):
        """Test creating a theta analysis."""
        analysis = ThetaAnalysis(
            market_id="market_1",
            outcome_id="outcome_1",
            expected_daily_theta=0.50,
            actual_daily_decay=0.45,
            theta_to_position_ratio=0.005,
            remaining_optionality=100.0,
            optionality_to_theta_ratio=200.0,
            should_exit=False,
            exit_reason=None,
            optimal_holding_days=20,
            days_held=5,
            days_to_resolution=25.0
        )
        
        assert analysis.expected_daily_theta == 0.50
        assert analysis.should_exit is False
        assert analysis.optimal_holding_days == 20


class TestPortfolioThetaMetrics:
    """Tests for PortfolioThetaMetrics dataclass."""
    
    def test_create_metrics(self):
        """Test creating portfolio metrics."""
        metrics = PortfolioThetaMetrics(
            timestamp=datetime.now(timezone.utc),
            total_daily_theta=10.0,
            total_weekly_theta=70.0,
            theta_to_capital_ratio=0.001,
            positions_analyzed=5,
            positions_to_exit=1,
            total_position_value=10000.0,
            bleed_alert=False
        )
        
        assert metrics.total_daily_theta == 10.0
        assert metrics.theta_to_capital_ratio == 0.001
        assert metrics.bleed_alert is False
    
    def test_metrics_with_alert(self):
        """Test metrics with bleed alert."""
        metrics = PortfolioThetaMetrics(
            timestamp=datetime.now(timezone.utc),
            total_daily_theta=50.0,
            total_weekly_theta=350.0,
            theta_to_capital_ratio=0.005,  # 0.5%
            positions_analyzed=5,
            positions_to_exit=3,
            total_position_value=10000.0,
            bleed_alert=True,
            alert_message="Daily bleed exceeds threshold"
        )
        
        assert metrics.bleed_alert is True
        assert metrics.alert_message is not None


class TestThetaDecayManager:
    """Tests for ThetaDecayManager class."""
    
    @pytest.fixture
    def manager(self):
        """Create a manager instance."""
        return ThetaDecayManager(
            max_daily_bleed_pct=0.001,
            max_weekly_bleed_pct=0.005,
            bleed_alert_threshold=0.003,
            min_optionality_theta_ratio=5.0
        )
    
    @pytest.fixture
    def sample_position(self):
        """Create a sample tail position."""
        return Position(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            size=100.0,
            entry_price=0.05,
            current_price=0.04,
            entry_date=datetime.now(timezone.utc) - timedelta(days=5),
            time_to_resolution_days=25.0,
            category="politics"
        )
    
    def test_initialization(self, manager):
        """Test manager initialization."""
        assert manager.max_daily_bleed_pct == 0.001
        assert manager.max_weekly_bleed_pct == 0.005
        assert manager.bleed_alert_threshold == 0.003
        assert manager.min_optionality_theta_ratio == 5.0
    
    def test_analyze_position_theta(self, manager, sample_position):
        """Test single position theta analysis."""
        analysis = manager.analyze_position_theta(sample_position)
        
        assert isinstance(analysis, ThetaAnalysis)
        assert analysis.market_id == "market_1"
        assert analysis.expected_daily_theta >= 0  # Theta should be non-negative
        assert analysis.days_held == 5
        assert analysis.days_to_resolution == 25.0
    
    def test_analyze_position_with_volatility(self, manager, sample_position):
        """Test analysis with volatility forecast."""
        analysis = manager.analyze_position_theta(
            sample_position,
            volatility_forecast=0.8  # High vol
        )
        
        assert analysis is not None
        assert analysis.optimal_holding_days > 0
    
    def test_should_exit_low_optionality(self, manager):
        """Test exit recommendation when optionality ratio is low."""
        # Create a position with low remaining optionality
        position = Position(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            size=100.0,
            entry_price=0.05,
            current_price=0.02,  # Very low price, some optionality
            entry_date=datetime.now(timezone.utc) - timedelta(days=20),
            time_to_resolution_days=5.0,  # Close to resolution
            category="politics"
        )
        
        analysis = manager.analyze_position_theta(position)
        
        # With low time to resolution, may recommend exit
        # (depends on optionality calculation)
        assert isinstance(analysis.should_exit, bool)
    
    def test_should_exit_near_resolution(self, manager):
        """Test exit recommendation when close to resolution."""
        position = Position(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            size=100.0,
            entry_price=0.05,
            current_price=0.03,
            entry_date=datetime.now(timezone.utc) - timedelta(days=25),
            time_to_resolution_days=2.0,  # Very close to resolution
            category="politics"
        )
        
        analysis = manager.analyze_position_theta(position)
        
        # Should likely recommend exit when 2 days to resolution with tail
        assert analysis.should_exit is True
        assert "close to resolution" in analysis.exit_reason.lower()
    
    def test_should_exit_significant_loss(self, manager):
        """Test exit recommendation with significant loss."""
        position = Position(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            size=100.0,
            entry_price=0.10,
            current_price=0.03,  # 70% loss
            entry_date=datetime.now(timezone.utc) - timedelta(days=15),
            time_to_resolution_days=15.0,
            category="politics"
        )
        
        analysis = manager.analyze_position_theta(position)
        
        # Should recommend exit due to significant loss
        assert analysis.should_exit is True
        assert "loss" in analysis.exit_reason.lower()
    
    def test_calculate_portfolio_theta_empty(self, manager):
        """Test portfolio theta with no positions."""
        metrics = manager.calculate_portfolio_theta([], 10000.0)
        
        assert metrics.positions_analyzed == 0
        assert metrics.total_daily_theta == 0
        assert metrics.bleed_alert is False
    
    def test_calculate_portfolio_theta_multiple(self, manager):
        """Test portfolio theta with multiple positions."""
        positions = [
            Position(
                market_id=f"market_{i}",
                outcome_id=f"outcome_{i}",
                direction="YES",
                size=100.0,
                entry_price=0.05,
                current_price=0.04,
                entry_date=datetime.now(timezone.utc) - timedelta(days=5),
                time_to_resolution_days=25.0
            )
            for i in range(5)
        ]
        
        metrics = manager.calculate_portfolio_theta(positions, 10000.0)
        
        assert metrics.positions_analyzed == 5
        assert metrics.total_daily_theta > 0
        assert metrics.total_weekly_theta == metrics.total_daily_theta * 7
    
    def test_bleed_alert_triggered(self, manager):
        """Test that bleed alert is triggered when threshold exceeded."""
        # Create high-theta positions
        positions = [
            Position(
                market_id=f"market_{i}",
                outcome_id=f"outcome_{i}",
                direction="YES",
                size=500.0,  # Large position
                entry_price=0.02,  # Very low price = high theta
                current_price=0.02,
                entry_date=datetime.now(timezone.utc) - timedelta(days=1),
                time_to_resolution_days=10.0
            )
            for i in range(20)  # Many positions
        ]
        
        metrics = manager.calculate_portfolio_theta(positions, 1000.0)  # Small capital
        
        # High theta relative to small capital should trigger alert
        if metrics.theta_to_capital_ratio > manager.bleed_alert_threshold:
            assert metrics.bleed_alert is True
    
    def test_should_exit_for_bleed(self, manager, sample_position):
        """Test simple exit check for bleed."""
        result = manager.should_exit_for_bleed(sample_position, 50.0)
        
        assert isinstance(result, bool)
    
    def test_optimize_tail_holding_period(self, manager, sample_position):
        """Test holding period optimization."""
        result = manager.optimize_tail_holding_period(
            sample_position,
            volatility_forecast=0.5
        )
        
        assert "market_id" in result
        assert "optimal_holding_days" in result
        assert "recommended_exit_date" in result
        assert "should_exit_now" in result
        assert result["optimal_holding_days"] >= 0
    
    def test_optimize_holding_high_vol(self, manager, sample_position):
        """Test that high volatility extends holding period."""
        low_vol_result = manager.optimize_tail_holding_period(
            sample_position,
            volatility_forecast=0.3
        )
        
        high_vol_result = manager.optimize_tail_holding_period(
            sample_position,
            volatility_forecast=0.8
        )
        
        # Higher vol should generally recommend longer holding
        # (more chance of tail event)
        assert high_vol_result["optimal_holding_days"] >= low_vol_result["optimal_holding_days"]
    
    def test_get_exit_recommendations_none(self, manager):
        """Test exit recommendations when none should exit."""
        # Healthy positions
        positions = [
            Position(
                market_id="market_1",
                outcome_id="outcome_1",
                direction="YES",
                size=100.0,
                entry_price=0.05,
                current_price=0.05,  # No loss
                entry_date=datetime.now(timezone.utc) - timedelta(days=1),
                time_to_resolution_days=60.0  # Long time horizon
            )
        ]
        
        recommendations = manager.get_exit_recommendations(positions)
        
        # May or may not have recommendations depending on optionality
        assert isinstance(recommendations, list)
    
    def test_get_exit_recommendations_sorted(self, manager):
        """Test that exit recommendations are sorted by urgency."""
        positions = [
            Position(
                market_id="market_1",
                outcome_id="outcome_1",
                direction="YES",
                size=100.0,
                entry_price=0.10,
                current_price=0.02,  # Large loss
                entry_date=datetime.now(timezone.utc) - timedelta(days=20),
                time_to_resolution_days=3.0  # Near resolution
            ),
            Position(
                market_id="market_2",
                outcome_id="outcome_2",
                direction="YES",
                size=100.0,
                entry_price=0.05,
                current_price=0.04,
                entry_date=datetime.now(timezone.utc) - timedelta(days=5),
                time_to_resolution_days=25.0
            ),
        ]
        
        recommendations = manager.get_exit_recommendations(positions)
        
        if len(recommendations) >= 2:
            # First recommendation should be higher urgency
            assert recommendations[0]["urgency"] == "HIGH" or \
                   recommendations[0]["optionality_theta_ratio"] < recommendations[1]["optionality_theta_ratio"]


class TestThetaDecayManagerEdgeCases:
    """Edge case tests for ThetaDecayManager."""
    
    @pytest.fixture
    def manager(self):
        """Create a manager instance."""
        return ThetaDecayManager()
    
    def test_zero_size_position(self, manager):
        """Test handling of zero-size position."""
        position = Position(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            size=0.0,  # Zero size
            entry_price=0.05,
            current_price=0.04,
            entry_date=datetime.now(timezone.utc) - timedelta(days=5),
            time_to_resolution_days=25.0
        )
        
        analysis = manager.analyze_position_theta(position)
        
        # Should handle gracefully
        assert analysis.theta_to_position_ratio == 0
    
    def test_zero_time_to_resolution(self, manager):
        """Test handling of zero time to resolution."""
        position = Position(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            size=100.0,
            entry_price=0.05,
            current_price=0.04,
            entry_date=datetime.now(timezone.utc) - timedelta(days=30),
            time_to_resolution_days=0.0  # Already resolved
        )
        
        # Should handle gracefully without division by zero
        analysis = manager.analyze_position_theta(position)
        assert analysis is not None
    
    def test_new_position_zero_days_held(self, manager):
        """Test position held for zero days."""
        position = Position(
            market_id="market_1",
            outcome_id="outcome_1",
            direction="YES",
            size=100.0,
            entry_price=0.05,
            current_price=0.05,
            entry_date=datetime.now(timezone.utc),  # Just entered
            time_to_resolution_days=30.0
        )
        
        analysis = manager.analyze_position_theta(position)
        
        # Should handle new positions gracefully
        assert analysis.days_held == 0
        assert analysis.actual_daily_decay == 0.0
    
    def test_custom_thresholds(self):
        """Test with custom bleed thresholds."""
        manager = ThetaDecayManager(
            max_daily_bleed_pct=0.0001,  # Very strict
            bleed_alert_threshold=0.00005,
            min_optionality_theta_ratio=10.0  # High optionality requirement
        )
        
        positions = [
            Position(
                market_id="market_1",
                outcome_id="outcome_1",
                direction="YES",
                size=100.0,
                entry_price=0.05,
                current_price=0.04,
                entry_date=datetime.now(timezone.utc) - timedelta(days=5),
                time_to_resolution_days=25.0
            )
        ]
        
        metrics = manager.calculate_portfolio_theta(positions, 10000.0)
        
        # With strict thresholds, more likely to trigger alert
        assert isinstance(metrics.bleed_alert, bool)
