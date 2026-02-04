"""
Portfolio construction and optimization.

This module provides Hierarchical Risk Parity (HRP) portfolio optimization
and related portfolio construction tools.

Also includes Universa-style barbell portfolio construction and theta decay management
for tail risk strategies.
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

# Universa-style barbell portfolio construction (Cross-Domain Alpha)
from polytrader.portfolio.barbell_constructor import (
    BarbellPortfolioConstructor,
    BarbellAllocation,
    PositionType,
)
from polytrader.portfolio.theta_decay_manager import (
    ThetaDecayManager,
    ThetaAnalysis,
    PortfolioThetaMetrics,
)
from polytrader.portfolio.loss_reserving import (
    LossReserving,
    ReserveAnalysis,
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
    # Universa-style Barbell Portfolio (Cross-Domain Alpha)
    "BarbellPortfolioConstructor",
    "BarbellAllocation",
    "PositionType",
    # Theta Decay Management
    "ThetaDecayManager",
    "ThetaAnalysis",
    "PortfolioThetaMetrics",
    # Loss Reserving (Insurance Concepts)
    "LossReserving",
    "ReserveAnalysis",
]
