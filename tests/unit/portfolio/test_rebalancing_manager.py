"""
Unit tests for rebalancing manager.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from polytrader.core.models import Position
from polytrader.portfolio.models import PortfolioAllocation, PositionAllocation
from polytrader.portfolio.rebalancing_manager import RebalancingManager
import numpy as np


class TestRebalancingManager:
    """Test suite for rebalancing manager."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.manager = RebalancingManager(
            rebalance_interval_days=7,
            variance_threshold=0.20,
            drift_threshold=0.10,
        )
    
    def test_should_rebalance_initially(self):
        """Test that first rebalance is always triggered."""
        should_rebalance, reason = self.manager.should_rebalance(
            current_positions=[],
            target_allocation=None,
            current_portfolio_variance=None,
        )
        
        assert should_rebalance is True
        assert reason == "initial_rebalance"
    
    def test_should_rebalance_after_time_interval(self):
        """Test time-based rebalancing trigger."""
        # Record a rebalance 8 days ago
        self.manager._last_rebalance = datetime.now(timezone.utc) - timedelta(days=8)
        
        should_rebalance, reason = self.manager.should_rebalance(
            current_positions=[],
            target_allocation=None,
            current_portfolio_variance=None,
        )
        
        assert should_rebalance is True
        assert reason == "time_based"
    
    def test_should_not_rebalance_within_interval(self):
        """Test no rebalancing within time interval."""
        # Record a rebalance 3 days ago
        self.manager._last_rebalance = datetime.now(timezone.utc) - timedelta(days=3)
        
        should_rebalance, reason = self.manager.should_rebalance(
            current_positions=[],
            target_allocation=None,
            current_portfolio_variance=None,
        )
        
        assert should_rebalance is False
        assert reason is None
    
    def test_should_rebalance_on_variance_increase(self):
        """Test variance-based rebalancing trigger."""
        self.manager._last_rebalance = datetime.now(timezone.utc)
        self.manager._last_portfolio_variance = 0.10
        
        # Current variance is 30% higher
        current_variance = 0.13
        
        should_rebalance, reason = self.manager.should_rebalance(
            current_positions=[],
            target_allocation=None,
            current_portfolio_variance=current_variance,
        )
        
        assert should_rebalance is True
        assert reason == "variance_increase"
    
    def test_should_not_rebalance_on_small_variance_change(self):
        """Test no rebalancing for small variance changes."""
        self.manager._last_rebalance = datetime.now(timezone.utc)
        self.manager._last_portfolio_variance = 0.10
        
        # Current variance is only 10% higher (below 20% threshold)
        current_variance = 0.11
        
        should_rebalance, reason = self.manager.should_rebalance(
            current_positions=[],
            target_allocation=None,
            current_portfolio_variance=current_variance,
        )
        
        assert should_rebalance is False
        assert reason is None
    
    def test_should_rebalance_on_weight_drift(self):
        """Test drift-based rebalancing trigger."""
        self.manager._last_rebalance = datetime.now(timezone.utc)
        
        # Create current positions
        current_positions = [
            Position(
                market_id="market1",
                outcome_id="yes",
                quantity=Decimal("100"),
                entry_price=Decimal("0.5"),
            ),
            Position(
                market_id="market2",
                outcome_id="yes",
                quantity=Decimal("50"),
                entry_price=Decimal("0.5"),
            ),
        ]
        
        # Target allocation with different weights
        target_allocation = PortfolioAllocation(
            allocations=[
                PositionAllocation(
                    market_id="market1",
                    outcome_id="yes",
                    size=Decimal("75"),
                    hrp_weight=0.50,  # 50%
                    kelly_fraction=0.10,
                ),
                PositionAllocation(
                    market_id="market2",
                    outcome_id="yes",
                    size=Decimal("75"),
                    hrp_weight=0.50,  # 50%
                    kelly_fraction=0.10,
                ),
            ],
            total_size=Decimal("150"),
            hrp_weights=np.array([0.5, 0.5]),
        )
        
        self.manager._last_allocation = target_allocation
        
        should_rebalance, reason = self.manager.should_rebalance(
            current_positions=current_positions,
            target_allocation=target_allocation,
            current_portfolio_variance=None,
        )
        
        # Current weights: 66.7% / 33.3%
        # Target weights: 50% / 50%
        # Drift: 16.7% > 10% threshold
        assert should_rebalance is True
        assert reason == "weight_drift"
    
    def test_record_rebalance(self):
        """Test recording rebalance state."""
        allocation = PortfolioAllocation(
            allocations=[],
            total_size=Decimal("100"),
            hrp_weights=np.array([]),
        )
        
        self.manager.record_rebalance(
            allocation=allocation,
            portfolio_variance=0.15,
        )
        
        assert self.manager._last_rebalance is not None
        assert self.manager._last_portfolio_variance == 0.15
        assert self.manager._last_allocation is allocation
    
    def test_reset(self):
        """Test resetting rebalancing state."""
        self.manager._last_rebalance = datetime.now(timezone.utc)
        self.manager._last_portfolio_variance = 0.10
        
        self.manager.reset()
        
        assert self.manager._last_rebalance is None
        assert self.manager._last_portfolio_variance is None
        assert self.manager._last_allocation is None
