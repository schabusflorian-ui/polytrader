"""
Integration tests for HRP portfolio optimization in TradePlanner.

Tests end-to-end workflow:
- HRP initialization
- Portfolio variance calculation
- Rebalancing logic
- Category diversification
- Integration with Kelly engine
"""

import pytest
from decimal import Decimal
from datetime import datetime

from polytrader.core.models import Position, Order
from polytrader.core.models_polymarket import Market
from polytrader.data.storage.database import Database
from polytrader.signals.polymarket.trade_planner import TradePlanner

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db



class TestHRPPortfolioOptimization:
    """Test HRP integration in TradePlanner."""
    
    @pytest.fixture
    def hrp_config(self):
        """HRP configuration for testing."""
        return {
            'min_weight': 0.02,
            'max_weight': 0.25,
            'rebalancing': {
                'interval_days': 7,
                'variance_threshold': 0.20,
                'drift_threshold': 0.10,
            },
            'category_limits': {
                'politics': 0.40,
                'crypto': 0.35,
                'sports': 0.30,
            },
        }
    
    @pytest.fixture
    def mock_markets(self):
        """Create mock markets for testing."""
        return [
            Market(
                id="market1",
                question="Trump wins?",
                category="politics",
                active=True,
            ),
            Market(
                id="market2",
                question="Bitcoin > 100k?",
                category="crypto",
                active=True,
            ),
            Market(
                id="market3",
                question="Lakers win?",
                category="sports",
                active=True,
            ),
        ]
    
    @pytest.fixture
    def mock_positions(self):
        """Create mock positions."""
        return {
            "market1": Position(
                market_id="market1",
                outcome_id="yes",
                quantity=Decimal("100"),
                entry_price=Decimal("0.55"),
                current_price=Decimal("0.58"),
            ),
        }
    
    def test_hrp_initialization(self, hrp_config):
        """Test TradePlanner initializes with HRP enabled."""
        planner = TradePlanner(
            database=None,  # Use default
            enable_hrp=True,
            hrp_config=hrp_config,
        )
        
        assert planner.enable_hrp is True
        assert hasattr(planner, 'hrp_engine')
        assert hasattr(planner, 'correlation_estimator')
        assert hasattr(planner, 'rebalancing_manager')
        assert hasattr(planner, 'category_filter')
        assert planner.hrp_constraints.min_weight == 0.02
        assert planner.hrp_constraints.max_weight == 0.25
    
    def test_portfolio_variance_calculation(self, hrp_config, mock_positions, mock_markets):
        """Test portfolio variance calculation."""
        planner = TradePlanner(
            database=None,
            enable_hrp=True,
            hrp_config=hrp_config,
        )
        
        markets_dict = {m.id: m for m in mock_markets}
        variance = planner._calculate_portfolio_variance(mock_positions, markets_dict)
        
        # Should return a number (may be 0 if correlation estimation fails)
        assert isinstance(variance, float)
        assert variance >= 0.0
    
    def test_rebalancing_trigger_initial(self, hrp_config, mock_positions):
        """Test that initial rebalance is triggered."""
        planner = TradePlanner(
            database=None,
            enable_hrp=True,
            hrp_config=hrp_config,
        )
        
        positions_list = list(mock_positions.values())
        should_rebalance, reason = planner.rebalancing_manager.should_rebalance(
            current_positions=positions_list,
        )
        
        assert should_rebalance is True
        assert reason == "initial_rebalance"
    
    def test_category_exposure_calculation(self, hrp_config, mock_markets):
        """Test category exposure calculation."""
        from polytrader.portfolio.models import PortfolioAllocation, PositionAllocation
        import numpy as np
        
        planner = TradePlanner(
            database=None,
            enable_hrp=True,
            hrp_config=hrp_config,
        )
        
        # Create test allocation
        allocations = [
            PositionAllocation(
                market_id="market1",
                outcome_id="yes",
                size=Decimal("4000"),  # 40% of 10k
                hrp_weight=0.40,
                kelly_fraction=0.10,
                category="politics",
            ),
            PositionAllocation(
                market_id="market2",
                outcome_id="yes",
                size=Decimal("3500"),  # 35%
                hrp_weight=0.35,
                kelly_fraction=0.10,
                category="crypto",
            ),
            PositionAllocation(
                market_id="market3",
                outcome_id="yes",
                size=Decimal("2500"),  # 25%
                hrp_weight=0.25,
                kelly_fraction=0.10,
                category="sports",
            ),
        ]
        
        allocation = PortfolioAllocation(
            allocations=allocations,
            total_size=Decimal("10000"),
            hrp_weights=np.array([0.40, 0.35, 0.25]),
        )
        
        markets_dict = {m.id: m for m in mock_markets}
        exposures = planner.category_filter.get_category_exposures(allocation, markets_dict)
        
        # Check exposures
        assert 0.39 <= exposures.get('politics', 0) <= 0.41
        assert 0.34 <= exposures.get('crypto', 0) <= 0.36
        assert 0.24 <= exposures.get('sports', 0) <= 0.26
    
    def test_category_limit_enforcement(self, hrp_config, mock_markets):
        """Test that category limits are enforced."""
        from polytrader.portfolio.models import PortfolioAllocation, PositionAllocation
        import numpy as np
        
        planner = TradePlanner(
            database=None,
            enable_hrp=True,
            hrp_config=hrp_config,
        )
        
        # Create allocation that exceeds politics limit (40%)
        allocations = [
            PositionAllocation(
                market_id="market1",
                outcome_id="yes",
                size=Decimal("5000"),  # 50% politics - exceeds 40% limit!
                hrp_weight=0.50,
                kelly_fraction=0.10,
                category="politics",
            ),
            PositionAllocation(
                market_id="market2",
                outcome_id="yes",
                size=Decimal("3000"),  # 30% crypto
                hrp_weight=0.30,
                kelly_fraction=0.10,
                category="crypto",
            ),
            PositionAllocation(
                market_id="market3",
                outcome_id="yes",
                size=Decimal("2000"),  # 20% sports
                hrp_weight=0.20,
                kelly_fraction=0.10,
                category="sports",
            ),
        ]
        
        allocation = PortfolioAllocation(
            allocations=allocations,
            total_size=Decimal("10000"),
            hrp_weights=np.array([0.50, 0.30, 0.20]),
        )
        
        markets_dict = {m.id: m for m in mock_markets}
        
        # Apply category limits
        filtered = planner.category_filter.apply_category_limits(allocation, markets_dict)
        
        # Politics should be scaled down to 40%
        exposures = planner.category_filter.get_category_exposures(filtered, markets_dict)
        assert exposures.get('politics', 0) <= 0.41  # Within limit + small tolerance
    
    def test_portfolio_state_in_strategy_context(self, hrp_config, mock_positions):
        """Test that portfolio state is included in strategy context when HRP enabled."""
        planner = TradePlanner(
            database=None,
            enable_hrp=True,
            hrp_config=hrp_config,
        )
        
        from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
        
        # Simulate creating context (as done in _plan_trades_new_framework)
        from polytrader.portfolio.strategy_context import get_portfolio_state_from_positions
        
        positions_list = list(mock_positions.values())
        portfolio_state = get_portfolio_state_from_positions(
            positions=positions_list,
            category_limits=planner.category_filter.max_category_exposure,
        )
        
        context = StrategyContext(
            account_equity=Decimal("10000"),
            current_positions=mock_positions,
            risk_limits=RiskLimits(
                max_position_size=Decimal("1000"),
                max_category_exposure=Decimal("5000"),
                risk_per_trade=Decimal("0.02"),
                max_drawdown=Decimal("0.20"),
            ),
            available_capital=Decimal("9000"),
            portfolio_state=portfolio_state,
        )
        
        # Verify portfolio state is present
        assert context.portfolio_state is not None
        assert context.portfolio_state.n_positions == 1
        assert isinstance(context.portfolio_state.category_exposure, dict)
    
    def test_hrp_with_empty_orders(self, hrp_config, mock_positions):
        """Test HRP handles empty order list gracefully."""
        planner = TradePlanner(
            database=None,
            enable_hrp=True,
            hrp_config=hrp_config,
        )
        
        # Empty orders list
        result = planner._apply_hrp_reweighting(
            orders=[],
            account_equity=Decimal("10000"),
            current_positions=mock_positions,
        )
        
        # Should return empty list unchanged
        assert result == []
    
    def test_hrp_with_single_order(self, hrp_config, mock_positions):
        """Test HRP bypasses single order (no optimization needed)."""
        planner = TradePlanner(
            database=None,
            enable_hrp=True,
            hrp_config=hrp_config,
        )
        
        single_order = Order(
            market_id="market2",
            outcome_id="yes",
            side="buy",
            quantity=Decimal("100"),
            price=Decimal("0.50"),
        )
        
        result = planner._apply_hrp_reweighting(
            orders=[single_order],
            account_equity=Decimal("10000"),
            current_positions=mock_positions,
        )
        
        # Should return unchanged (no optimization for single order)
        assert len(result) == 1
        assert result[0].quantity == Decimal("100")
