"""
Agent 10: Edge Estimation & Calibration System

This agent provides robust edge estimation with uncertainty quantification
for Kelly bet sizing in prediction markets.
"""

from polytrader.risk.polymarket.edge_integration import (
    EdgeEstimationIntegration,
    create_edge_integration,
)
from polytrader.risk.polymarket.enhanced_edge_calculator import EnhancedEdgeCalculator
from polytrader.risk.polymarket.cost_model import ExecutionCostModel
from polytrader.risk.polymarket.bayesian_edge_calibration import BayesianEdgeCalibrator
from polytrader.risk.polymarket.edge_estimation_models import (
    EdgeEstimate,
    EdgeContext,
    CostBreakdown,
    CostEstimate,
    CalibratedEdge,
)


__all__ = [
    # Main integration
    "EdgeEstimationIntegration",
    "create_edge_integration",
    
    # Core components
    "EnhancedEdgeCalculator",
    "ExecutionCostModel",
    "BayesianEdgeCalibrator",
    
    # Data models
    "EdgeEstimate",
    "EdgeContext",
    "CostBreakdown",
    "CostEstimate",
    "CalibratedEdge",
]


# Agent metadata
AGENT_NAME = "edge_estimation"
AGENT_VERSION = "1.0.0"
AGENT_DESCRIPTION = "Edge estimation with uncertainty quantification for Kelly sizing"
AGENT_SPECIALIZATION = "risk-management"


def get_agent_info() -> dict:
    """Get agent information.
    
    Returns:
        Dictionary with agent metadata.
    """
    return {
        "name": AGENT_NAME,
        "version": AGENT_VERSION,
        "description": AGENT_DESCRIPTION,
        "specialization": AGENT_SPECIALIZATION,
        "components": [
            "EnhancedEdgeCalculator",
            "ExecutionCostModel",
            "BayesianEdgeCalibrator",
            "EdgeEstimationIntegration",
        ],
        "status": "production-ready",
        "implementation_date": "2026-01",
    }


# Quick start example
def quick_start_example():
    """Quick start example for edge estimation.
    
    Usage:
        from polytrader.agents.edge_estimation import quick_start_example
        quick_start_example()
    """
    from decimal import Decimal
    from datetime import datetime, timedelta, timezone
    from polytrader.core.models_polymarket import Market, MarketStatus
    
    print("=" * 60)
    print("Edge Estimation Agent - Quick Start")
    print("=" * 60)
    
    # 1. Create integration
    integration = create_edge_integration()
    print("\n✓ Created edge estimation integration")
    
    # 2. Create a mock market
    market = Market(
        id="example_market",
        question="Will BTC hit $100k by EOY?",
        category="crypto",
        status=MarketStatus.OPEN,
        end_date=datetime.now(timezone.utc) + timedelta(days=30),
        volume_24h=Decimal("50000"),
        liquidity=Decimal("100000"),
    )
    print("✓ Created example market")
    
    # 3. Estimate edge
    edge_estimate = integration.estimate_edge_for_bet(
        strategy_name="example_strategy",
        strategy_probability=0.65,  # Strategy thinks 65%
        market=market,
        entry_price=Decimal("0.55"),  # Market at 55%
        order_size=Decimal("1000"),
    )
    print("✓ Calculated edge estimate")
    
    # 4. Display results
    print(f"\nResults:")
    print(f"  Raw edge: {edge_estimate.raw_edge:.2%}")
    print(f"  Adjusted edge: {edge_estimate.adjusted_edge:.2%}")
    print(f"  Conservative (5th %ile): {edge_estimate.lower_bound_95pct:.2%}")
    print(f"  Confidence: {edge_estimate.confidence_score:.2f}")
    
    # 5. Trade decision
    should_trade = integration.should_trade_on_edge(edge_estimate, min_edge=0.02)
    print(f"\n  Should trade? {'✓ YES' if should_trade else '✗ NO'}")
    
    print("\n" + "=" * 60)
    print("For more examples, see: examples/edge_estimation_examples.py")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    quick_start_example()
