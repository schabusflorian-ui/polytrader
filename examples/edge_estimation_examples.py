"""
Example usage of the Edge Estimation system.

This module demonstrates how to use the enhanced edge estimation components
for robust Kelly bet sizing.
"""

from decimal import Decimal
from datetime import datetime, timedelta, timezone

from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.risk.polymarket.edge_integration import create_edge_integration
from polytrader.risk.polymarket.edge_estimation_models import EdgeContext
from polytrader.risk.polymarket.enhanced_edge_calculator import EnhancedEdgeCalculator
from polytrader.risk.polymarket.cost_model import ExecutionCostModel
from polytrader.risk.polymarket.bayesian_edge_calibration import BayesianEdgeCalibrator
from polytrader.risk.polymarket.liquidity_tiers import LiquidityTier
from polytrader.signals.polymarket.strategy_performance import (
    StrategyPerformance,
    StrategyPerformanceTracker,
)


def example_basic_edge_estimation():
    """Example 1: Basic edge estimation with uncertainty."""
    
    print("=" * 60)
    print("Example 1: Basic Edge Estimation")
    print("=" * 60)
    
    # Create calculator
    calculator = EnhancedEdgeCalculator()
    
    # Create a mock market
    market = Market(
        id="test_market_1",
        question="Will BTC hit $100k by EOY?",
        category="crypto",
        status=MarketStatus.OPEN,
        end_date=datetime.now(timezone.utc) + timedelta(days=30),
        volume_24h=Decimal("50000"),
        liquidity=Decimal("100000"),
    )
    
    # Create edge context
    context = EdgeContext(
        market=market,
        liquidity_tier=LiquidityTier.HIGH,
        historical_performance=None,  # No history yet
        regime="normal",
        recent_bot_activity=0.3,
        time_to_close_hours=720.0,  # 30 days
    )
    
    # Estimate edge
    edge_estimate = calculator.estimate_edge_with_uncertainty(
        strategy_name="value_hunter",
        strategy_probability=0.65,  # Strategy thinks 65% chance
        market_price=Decimal("0.55"),  # Market prices at 55%
        context=context,
        order_size=Decimal("1000"),  # $1000 order
    )
    
    print(f"\nRaw edge: {edge_estimate.raw_edge:.2%}")
    print(f"Adjusted edge: {edge_estimate.adjusted_edge:.2%}")
    print(f"Conservative estimate (5th %ile): {edge_estimate.lower_bound_95pct:.2%}")
    print(f"Mean estimate: {edge_estimate.mean:.2%}")
    print(f"Optimistic estimate (95th %ile): {edge_estimate.upper_bound_95pct:.2%}")
    print(f"Confidence score: {edge_estimate.confidence_score:.2f}")
    print(f"Sample size: {edge_estimate.sample_size}")
    
    if edge_estimate.warnings:
        print(f"\nWarnings: {', '.join(edge_estimate.warnings)}")
    
    # Decision making
    if edge_estimate.should_trade(min_edge=0.02):
        print("\n✓ Edge is sufficient for trading (>2%)")
    else:
        print("\n✗ Edge too small or unreliable for trading")
    
    print()


def example_with_historical_performance():
    """Example 2: Edge estimation with historical performance data."""
    
    print("=" * 60)
    print("Example 2: Edge Estimation with Historical Performance")
    print("=" * 60)
    
    # Create performance tracker
    tracker = StrategyPerformanceTracker()
    
    # Simulate historical performance
    performance = StrategyPerformance(
        strategy_name="value_hunter",
        total_trades=50,
        profitable_trades=30,
        total_pnl=Decimal("5000"),
        win_rate=0.6,
        average_pnl=Decimal("100"),
    )
    
    # Add regime-specific performance
    performance.performance_by_condition["normal"] = {
        "trades": 30,
        "profitable": 20,
        "pnl": 3500.0,
    }
    
    tracker._performances["value_hunter"] = performance
    
    # Create calculator with performance data
    integration = create_edge_integration(performance_tracker=tracker)
    
    # Create market
    market = Market(
        id="test_market_2",
        question="Will Democrats win Senate?",
        category="politics",
        status=MarketStatus.OPEN,
        end_date=datetime.now(timezone.utc) + timedelta(hours=48),
        volume_24h=Decimal("200000"),
        liquidity=Decimal("500000"),
    )
    
    # Get edge estimate
    edge_estimate = integration.estimate_edge_for_bet(
        strategy_name="value_hunter",
        strategy_probability=0.58,
        market=market,
        entry_price=Decimal("0.50"),
        order_size=Decimal("5000"),
        regime="normal",
    )
    
    print(f"\nStrategy: value_hunter")
    print(f"Historical trades: {performance.total_trades}")
    print(f"Historical win rate: {performance.win_rate:.1%}")
    print(f"Historical avg P&L: ${float(performance.average_pnl):.2f}")
    print(f"\nRaw edge: {edge_estimate.raw_edge:.2%}")
    print(f"Adjusted edge (after costs & calibration): {edge_estimate.adjusted_edge:.2%}")
    print(f"Conservative estimate: {edge_estimate.lower_bound_95pct:.2%}")
    print(f"Confidence: {edge_estimate.confidence_score:.2f}")
    print(f"\nShrinkage factor: {edge_estimate.sample_adjustment:.2f}")
    print(f"Regime adjustment: {edge_estimate.regime_adjustment:.2f}x")
    print(f"Cost adjustment: {float(edge_estimate.cost_adjustment):.2%}")
    
    # Check if should trade
    should_trade = integration.should_trade_on_edge(
        edge_estimate,
        min_edge=0.02,
        min_confidence=0.5,
    )
    
    print(f"\nShould trade? {'✓ YES' if should_trade else '✗ NO'}")
    print()


def example_cost_modeling():
    """Example 3: Detailed cost modeling."""
    
    print("=" * 60)
    print("Example 3: Cost Modeling")
    print("=" * 60)
    
    # Create cost model
    cost_model = ExecutionCostModel()
    
    # Create market scenarios
    scenarios = [
        ("High liquidity, small order", Decimal("1000000"), Decimal("1000")),
        ("Medium liquidity, medium order", Decimal("100000"), Decimal("5000")),
        ("Low liquidity, large order", Decimal("10000"), Decimal("5000")),
    ]
    
    for scenario_name, liquidity, order_size in scenarios:
        market = Market(
            id=f"market_{scenario_name}",
            question=f"Test market: {scenario_name}",
            status=MarketStatus.OPEN,
            volume_24h=liquidity,
            liquidity=liquidity,
        )
        
        entry_price = Decimal("0.50")
        
        cost_estimate = cost_model.estimate_total_cost(
            market=market,
            order_size=order_size,
            entry_price=entry_price,
            holding_time=timedelta(hours=24),
        )
        
        print(f"\n{scenario_name}:")
        print(f"  Order size: ${float(order_size):.0f}")
        print(f"  Market liquidity: ${float(liquidity):.0f}")
        print(f"  Spread cost: {float(cost_estimate.breakdown.spread_cost):.2%}")
        print(f"  Slippage cost: {float(cost_estimate.breakdown.slippage_cost):.2%}")
        print(f"  Fee cost: ${float(cost_estimate.breakdown.fee_cost):.2f}")
        print(f"  Total cost: ${float(cost_estimate.breakdown.total_cost):.2f} ({float(cost_estimate.breakdown.total_cost / order_size):.2%})")
        
        if cost_estimate.warnings:
            print(f"  ⚠ Warnings: {', '.join(cost_estimate.warnings)}")
    
    print()


def example_bayesian_calibration():
    """Example 4: Bayesian calibration for small samples."""
    
    print("=" * 60)
    print("Example 4: Bayesian Calibration")
    print("=" * 60)
    
    # Create calibrator
    calibrator = BayesianEdgeCalibrator(
        prior_edge=0.0,  # Assume no edge as prior
        prior_strength=20.0,  # Weight of 20 observations
    )
    
    # Test different sample sizes with same observed edge
    observed_edge = 0.08  # 8% observed edge
    sample_sizes = [5, 10, 20, 50, 100]
    
    print("\nObserved edge: 8% (from historical data)")
    print(f"Prior: 0% edge with strength of 20 observations\n")
    print(f"{'Sample Size':<15} {'Calibrated':<15} {'Shrinkage':<15} {'Uncertainty':<15}")
    print("-" * 60)
    
    for sample_size in sample_sizes:
        calibrated = calibrator.calibrate_with_prior(
            observed_edge=observed_edge,
            sample_size=sample_size,
        )
        
        print(f"{sample_size:<15} {calibrated.calibrated_edge:>6.2%}{' '*8} "
              f"{calibrated.shrinkage_factor:>6.1%}{' '*8} "
              f"±{calibrated.uncertainty:>5.2%}")
    
    print("\n→ Notice how smaller samples are shrunk more toward prior (0%)")
    print("→ This prevents overconfidence in lucky streaks!\n")


def example_kelly_integration():
    """Example 5: Integration with Kelly sizing."""
    
    print("=" * 60)
    print("Example 5: Kelly Sizing Integration")
    print("=" * 60)
    
    # Create integration
    integration = create_edge_integration()
    
    # Market setup
    market = Market(
        id="kelly_example",
        question="Will it rain tomorrow?",
        status=MarketStatus.OPEN,
        end_date=datetime.now(timezone.utc) + timedelta(hours=24),
        volume_24h=Decimal("50000"),
        liquidity=Decimal("100000"),
    )
    
    # Strategy says 60% chance, market prices at 45%
    strategy_prob = 0.60
    market_price = Decimal("0.45")
    
    # Get edge estimate
    edge_estimate = integration.estimate_edge_for_bet(
        strategy_name="weather_expert",
        strategy_probability=strategy_prob,
        market=market,
        entry_price=market_price,
        order_size=Decimal("1000"),
    )
    
    print(f"\nStrategy probability: {strategy_prob:.1%}")
    print(f"Market price: {float(market_price):.1%}")
    print(f"Conservative edge: {edge_estimate.lower_bound_95pct:.2%}")
    
    # Calculate Kelly fraction
    # For binary bet: f = edge / odds_ratio
    # Using conservative edge
    conservative_edge = edge_estimate.lower_bound_95pct
    price = float(market_price)
    
    if conservative_edge > 0 and price > 0 and price < 1:
        odds_ratio = (1.0 - price) / price
        kelly_fraction = conservative_edge / odds_ratio
        
        print(f"\nKelly fraction (conservative edge): {kelly_fraction:.2%}")
        
        # Adjust for uncertainty
        adjusted_kelly = integration.adjust_kelly_for_edge_uncertainty(
            kelly_fraction=kelly_fraction,
            edge_estimate=edge_estimate,
        )
        
        print(f"Kelly fraction (uncertainty-adjusted): {adjusted_kelly:.2%}")
        
        # Recommend fractional Kelly (25-50%)
        fractional_kelly_25 = adjusted_kelly * 0.25
        fractional_kelly_50 = adjusted_kelly * 0.50
        
        print(f"\nRecommended position sizes:")
        print(f"  Quarter Kelly (25%): {fractional_kelly_25:.2%} of bankroll")
        print(f"  Half Kelly (50%): {fractional_kelly_50:.2%} of bankroll")
        
        # With $10,000 bankroll
        bankroll = 10000
        print(f"\nWith ${bankroll:,.0f} bankroll:")
        print(f"  Quarter Kelly: ${bankroll * fractional_kelly_25:,.2f}")
        print(f"  Half Kelly: ${bankroll * fractional_kelly_50:,.2f}")
    
    print()


if __name__ == "__main__":
    """Run all examples."""
    
    print("\n" + "=" * 60)
    print("EDGE ESTIMATION SYSTEM EXAMPLES")
    print("=" * 60 + "\n")
    
    example_basic_edge_estimation()
    example_with_historical_performance()
    example_cost_modeling()
    example_bayesian_calibration()
    example_kelly_integration()
    
    print("=" * 60)
    print("All examples completed!")
    print("=" * 60 + "\n")
