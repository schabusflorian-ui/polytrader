"""
Polymarket-specific risk management.

Risk management for prediction markets:
- Binary outcome risk (max loss = position size)
- Portfolio exposure per category
- Time decay risk
- Liquidity risk
- Edge calculation (Thorp)
- Probability calibration (Thorp)
- Tail risk measurement (Taleb)
- Risk policy and enforcement
- Performance attribution and budgeting
- Dynamic limits and liquidity modeling
"""

from polytrader.risk.polymarket.edge_calculator import EdgeCalculator as BaseEdgeCalculator, EdgeCalculation
from polytrader.risk.polymarket.enhanced_edge_calculator import EnhancedEdgeCalculator
from polytrader.risk.polymarket.edge_estimation_models import EdgeEstimate, EdgeContext, CalibratedEdge
from polytrader.risk.polymarket.dynamic_limits import DynamicLimitAdjuster, MarketRegime, RegimeDetector
# CLV-based edge validation (recommended approach)
from polytrader.risk.polymarket.clv_service import (
    CLVService,
    CLVStatistics,
    EdgeValidationStatus,
    get_clv_service,
)
from polytrader.risk.polymarket.edge_types import (
    EdgeType,
    get_edge_type,
    get_strategies_by_edge_type,
    register_strategy_edge_type,
)

# Export EnhancedEdgeCalculator as default EdgeCalculator
EdgeCalculator = EnhancedEdgeCalculator
from polytrader.risk.polymarket.liquidity_modeling import LiquidityModel, MarketImpact
from polytrader.risk.polymarket.performance_attribution import PerformanceAttributor, PerformanceMetrics
from polytrader.risk.polymarket.risk_budgeting import RiskBudgetManager, StrategyRiskBudget
# RiskDashboard loaded lazily via __getattr__ to avoid circular import
from polytrader.risk.polymarket.risk_policy import RiskPolicy, RiskPolicyManager
from polytrader.risk.polymarket.risk_enforcer import RiskEnforcer
from polytrader.risk.polymarket.risk_limits import LimitSeverity, RiskLimitSet
from polytrader.risk.polymarket.unified_risk_validator import (
    UnifiedRiskValidator,
    UnifiedValidationResult,
    get_unified_risk_validator,
)

# Lazy imports to avoid issues during test collection:
# - tail_risk: avoids numpy segmentation fault
# - risk_manager: avoids SQLAlchemy model loading issues
# - risk_dashboard: avoids circular import with orchestration

def _get_tail_risk():
    """Lazy import for TailRiskCalculator and TailRiskMetrics."""
    from polytrader.risk.polymarket.tail_risk import TailRiskCalculator, TailRiskMetrics
    return TailRiskCalculator, TailRiskMetrics

def _get_risk_manager():
    """Lazy import for PolymarketRiskManager."""
    from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager
    return PolymarketRiskManager

# Make available for direct import but lazy-loaded
def __getattr__(name: str):
    """Lazy attribute access for components that trigger heavy imports."""
    if name in ("TailRiskCalculator", "TailRiskMetrics"):
        TailRiskCalculator, TailRiskMetrics = _get_tail_risk()
        if name == "TailRiskCalculator":
            return TailRiskCalculator
        elif name == "TailRiskMetrics":
            return TailRiskMetrics
    elif name == "PolymarketRiskManager":
        return _get_risk_manager()
    elif name == "RiskDashboard":
        from polytrader.risk.polymarket.risk_dashboard import RiskDashboard
        return RiskDashboard
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

# Note: Probability calibration is provided by Kelly engine:
# from polytrader.risk.polymarket.kelly.probability_calibrator import ProbabilityCalibrator

__all__ = [
    "PolymarketRiskManager",
    # Edge calculators (legacy - kept for backward compatibility)
    "EdgeCalculator",  # Now points to EnhancedEdgeCalculator
    "BaseEdgeCalculator",  # Original simple calculator
    "EnhancedEdgeCalculator",
    "EdgeCalculation",
    "EdgeEstimate",
    "EdgeContext",
    "CalibratedEdge",
    # CLV-based edge validation (RECOMMENDED approach)
    "CLVService",
    "CLVStatistics",
    "EdgeValidationStatus",
    "get_clv_service",
    # Edge type classification
    "EdgeType",
    "get_edge_type",
    "get_strategies_by_edge_type",
    "register_strategy_edge_type",
    # Tail risk
    "TailRiskCalculator",
    "TailRiskMetrics",
    # Risk policy
    "RiskPolicy",
    "RiskPolicyManager",
    "RiskEnforcer",
    "LimitSeverity",
    "RiskLimitSet",
    # Performance
    "PerformanceAttributor",
    "PerformanceMetrics",
    "RiskBudgetManager",
    "StrategyRiskBudget",
    # Regime and limits
    "DynamicLimitAdjuster",
    "MarketRegime",
    "RegimeDetector",
    "LiquidityModel",
    "MarketImpact",
    "RiskDashboard",
    # Unified risk validation (consolidated entry point)
    "UnifiedRiskValidator",
    "UnifiedValidationResult",
    "get_unified_risk_validator",
]
