"""
Portfolio construction and optimization.

This module provides Hierarchical Risk Parity (HRP) portfolio optimization
and related portfolio construction tools.
"""

from polytrader.portfolio.category_diversification import CategoryDiversificationFilter
from polytrader.portfolio.hrp_engine import HRPEngine
from polytrader.portfolio.hrp_trade_planner import HRPTradePlanner
from polytrader.portfolio.models import (
    PortfolioAllocation,
    PortfolioConstraints,
    PositionAllocation,
)
from polytrader.portfolio.monitoring import HRPMonitor, hrp_monitor
from polytrader.portfolio.optimizer_service import PortfolioOptimizerService
from polytrader.portfolio.rebalancing_manager import RebalancingManager
from polytrader.portfolio.strategy_context import (
    AllocationFeedback,
    PortfolioState,
    StrategyFeedbackManager,
    feedback_manager,
    get_portfolio_state_from_positions,
)

__all__ = [
    # Models
    "PortfolioAllocation",
    "PortfolioConstraints",
    "PositionAllocation",
    # Core components
    "HRPEngine",
    "PortfolioOptimizerService",
    "RebalancingManager",
    "CategoryDiversificationFilter",
    # Integration
    "HRPTradePlanner",
    # Monitoring
    "HRPMonitor",
    "hrp_monitor",
    # Strategy Context
    "PortfolioState",
    "AllocationFeedback",
    "StrategyFeedbackManager",
    "feedback_manager",
    "get_portfolio_state_from_positions",
]
