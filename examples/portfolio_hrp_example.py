"""
Integration example for Portfolio HRP system.

This example shows how to use the HRP portfolio optimizer with the existing
Kelly engine and risk management infrastructure.
"""

from decimal import Decimal
from datetime import datetime
import asyncio

from polytrader.portfolio.hrp_engine import HRPEngine
from polytrader.portfolio.optimizer_service import PortfolioOptimizerService
from polytrader.portfolio.rebalancing_manager import RebalancingManager
from polytrader.portfolio.category_diversification import CategoryDiversificationFilter
from polytrader.portfolio.models import PortfolioConstraints

from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
from polytrader.risk.polymarket.kelly.config import KellyConfig


async def example_hrp_portfolio_construction():
    """
    Example: Construct a diversified portfolio using HRP.
    
    This demonstrates the full workflow:
    1. Initialize HRP components
    2. Generate signals
    3. Optimize portfolio
    4. Apply category limits
    5. Check rebalancing
    """
    
    # Initialize components
    kelly_config = KellyConfig()
    
    hrp_engine = HRPEngine()
    correlation_estimator = CorrelationEstimator(kelly_config)
    kelly_engine = KellyBetSizingEngine(kelly_config)
    
    constraints = PortfolioConstraints(
        min_weight=0.02,  # 2% min
        max_weight=0.25,  # 25% max
    )
    
    optimizer = PortfolioOptimizerService(
        hrp_engine=hrp_engine,
        correlation_estimator=correlation_estimator,
        kelly_engine=kelly_engine,
        constraints=constraints,
    )
    
    category_filter = CategoryDiversificationFilter(
        max_category_exposure={'politics': 0.40, 'crypto': 0.35},
        default_max_exposure=0.40,
    )
    
    rebalancing_manager = RebalancingManager(
        rebalance_interval_days=7,
        variance_threshold=0.20,
        drift_threshold=0.10,
    )
    
    # Example signals (mock data)
    from polytrader.core.models_polymarket import Signal
    from polytrader.core.models import Market
    
    signals = [
        Signal(
            market_id="market1",
            outcome_id="yes",
            probability=0.60,
            entry_price=0.55,
            confidence=0.8,
        ),
        Signal(
            market_id="market2",
            outcome_id="yes",
            probability=0.55,
            entry_price=0.50,
            confidence=0.7,
        ),
        Signal(
            market_id="market3",
            outcome_id="yes",
            probability=0.65,
            entry_price=0.58,
            confidence=0.75,
        ),
    ]
    
    markets = {
        "market1": Market(
            id="market1",
            question="Trump wins 2024?",
            category="politics",
            active=True,
        ),
        "market2": Market(
            id="market2",
            question="Bitcoin > 100k?",
            category="crypto",
            active=True,
        ),
        "market3": Market(
            id="market3",
            question="Lakers win NBA?",
            category="sports",
            active=True,
        ),
    }
    
    bankroll = Decimal("10000")
    current_positions = []
    
    # Step 1: Optimize portfolio
    print("\\n=== Portfolio Optimization ===")
    allocation = await optimizer.optimize_portfolio(
        signals=signals,
        markets=markets,
        current_positions=current_positions,
        bankroll=bankroll,
        price_history=None,  # Would use real price history
    )
    
    print(f"Total allocation: ${allocation.total_size}")
    print(f"Number of positions: {len(allocation.allocations)}")
    print("\\nPositions:")
    for alloc in allocation.allocations:
        market = markets[alloc.market_id]
        print(
            f"  {market.question}: ${alloc.size:.2f} "
            f"(HRP: {alloc.hrp_weight:.1%}, Kelly: {alloc.kelly_fraction:.1%})"
        )
    
    # Step 2: Apply category limits
    print("\\n=== Category Diversification ===")
    filtered_allocation = category_filter.apply_category_limits(
        allocation,
        markets,
    )
    
    exposures = category_filter.get_category_exposures(filtered_allocation, markets)
    print("Category exposures:")
    for category, exposure in exposures.items():
        print(f"  {category}: {exposure:.1%}")
    
    is_valid, violations = category_filter.validate_exposures(
        filtered_allocation,
        markets,
    )
    if is_valid:
        print("✓ All category limits satisfied")
    else:
        print("✗ Violations:", violations)
    
    # Step 3: Check rebalancing
    print("\\n=== Rebalancing Check ===")
    should_rebalance, reason = rebalancing_manager.should_rebalance(
        current_positions=current_positions,
        target_allocation=filtered_allocation,
        current_portfolio_variance=None,
    )
    
    if should_rebalance:
        print(f"✓ Rebalancing triggered: {reason}")
        rebalancing_manager.record_rebalance(
            allocation=filtered_allocation,
            portfolio_variance=0.05,  # Example variance
        )
    else:
        print("✗ No rebalancing needed")
    
    print("\\n=== Portfolio Construction Complete ===")
    return filtered_allocation


def example_hrp_weights_calculation():
    """
    Example: Calculate HRP weights directly.
    
    Shows low-level HRP engine usage.
    """
    import numpy as np
    
    # Create correlation matrix (example with 5 assets)
    # Assets 0,1 are correlated (politics)
    # Assets 2,3 are correlated (crypto)
    # Asset 4 is uncorrelated (sports)
    correlation_matrix = np.array([
        [1.0, 0.8, 0.1, 0.1, 0.0],  # Politics 1
        [0.8, 1.0, 0.1, 0.1, 0.0],  # Politics 2
        [0.1, 0.1, 1.0, 0.7, 0.0],  # Crypto 1
        [0.1, 0.1, 0.7, 1.0, 0.0],  # Crypto 2
        [0.0, 0.0, 0.0, 0.0, 1.0],  # Sports 1
    ])
    
    # Volatilities (standard deviations)
    volatilities = np.array([0.2, 0.25, 0.3, 0.35, 0.15])
    
    # Convert to covariance matrix
    covariance_matrix = np.zeros((5, 5))
    for i in range(5):
        for j in range(5):
            covariance_matrix[i, j] = (
                correlation_matrix[i, j] * volatilities[i] * volatilities[j]
            )
    
    # Calculate HRP weights
    engine = HRPEngine()
    expected_returns = np.ones(5) * 0.1  # Not used by HRP, but required for API
    
    weights = engine.calculate_weights(
        expected_returns=expected_returns,
        covariance_matrix=covariance_matrix,
    )
    
    print("\\n=== HRP Weight Calculation ===")
    print("Asset weights:")
    print(f"  Politics 1: {weights[0]:.2%}")
    print(f"  Politics 2: {weights[1]:.2%}")
    print(f"  Crypto 1: {weights[2]:.2%}")
    print(f"  Crypto 2: {weights[3]:.2%}")
    print(f"  Sports 1: {weights[4]:.2%}")
    print(f"\\nTotal weight: {weights.sum():.4f}")
    
    # Category weights
    politics_weight = weights[0] + weights[1]
    crypto_weight = weights[2] + weights[3]
    sports_weight = weights[4]
    
    print("\\nCategory weights:")
    print(f"  Politics: {politics_weight:.2%}")
    print(f"  Crypto: {crypto_weight:.2%}")
    print(f"  Sports: {sports_weight:.2%}")


if __name__ == "__main__":
    # Run examples
    print("=" * 60)
    print("Portfolio HRP Integration Example")
    print("=" * 60)
    
    # Example 1: Direct HRP weights
    example_hrp_weights_calculation()
    
    # Example 2: Full portfolio construction
    asyncio.run(example_hrp_portfolio_construction())
