"""
Dynamic transaction cost modeling.

"Transaction costs are NOT fixed. You need to model spread costs, slippage,
timing costs, and opportunity costs. Your 2% assumption is naive." - Ed Thorp

Implements realistic transaction cost models for prediction markets.
"""

from __future__ import annotations

import math
import statistics
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class TransactionCostModel:
    """Model all-in transaction costs for prediction market trading.
    
    Total Cost = Base Fee + Spread Cost + Slippage + Timing Cost + Opportunity Cost
    
    Ed Thorp: "If you don't account for all costs, you don't have an edge."
    """

    # Default cost parameters
    BASE_FEE_RATE = 0.02  # 2% platform fee (Polymarket standard)
    SPREAD_MULTIPLIER = 1.5  # Spread is typically 1.5x the quoted spread when crossing
    
    def __init__(self):
        """Initialize transaction cost model."""
        self.historical_spreads = []
        self.historical_slippage = []

    def calculate_base_fee(self, trade_size: float) -> float:
        """Calculate base platform fee.
        
        Args:
            trade_size: Size of trade in dollars.
            
        Returns:
            Base fee in dollars.
        """
        return trade_size * self.BASE_FEE_RATE

    def calculate_spread_cost(
        self,
        bid: float,
        ask: float,
        trade_size: float,
        side: str = 'buy'
    ) -> float:
        """Calculate bid-ask spread cost.
        
        When buying, you cross the spread by paying the ask.
        When selling, you cross the spread by hitting the bid.
        
        Effective spread is often wider than quoted spread due to:
        - Price improvement unavailability
        - Hidden costs
        - Adverse selection
        
        Args:
            bid: Bid price.
            ask: Ask price.
            trade_size: Size of trade.
            side: 'buy' or 'sell'.
            
        Returns:
            Spread cost in dollars.
        """
        if bid >= ask or bid <= 0 or ask <= 0:
            return 0.0
        
        mid = (bid + ask) / 2.0
        half_spread = (ask - bid) / 2.0
        
        # Effective spread (often worse than quoted)
        effective_spread = half_spread * self.SPREAD_MULTIPLIER
        
        # Cost per unit
        if side == 'buy':
            cost_per_unit = effective_spread / mid
        else:  # sell
            cost_per_unit = effective_spread / mid
        
        total_cost = trade_size * cost_per_unit
        
        logger.debug(
            "spread_cost_calculated",
            cost=total_cost,
            half_spread=half_spread,
            effective_spread=effective_spread
        )
        
        return total_cost

    def estimate_slippage(
        self,
        trade_size: float,
        market_depth: float,
        volatility: float = 0.10
    ) -> float:
        """Estimate price slippage for trade size.
        
        Slippage = price moves against you as you execute large order.
        
        Factors:
        - Trade size relative to market depth
        - Market volatility
        - Order book thickness
        
        Slippage Model: slippage ≈ (trade_size / depth)^0.5 * volatility
        
        Args:
            trade_size: Size of trade.
            market_depth: Available liquidity within 5% of mid.
            volatility: Market volatility (std of returns).
            
        Returns:
            Estimated slippage cost.
        """
        if market_depth <= 0 or trade_size <= 0:
            return 0.0
        
        # Market impact: square root function (standard in finance)
        # This is the Kyle/Obizhaeva market impact model
        impact_ratio = (trade_size / market_depth) ** 0.5
        
        # Scale by volatility (higher volatility = more slippage)
        slippage_rate = impact_ratio * volatility
        
        # Cap at reasonable level (20%)
        slippage_rate = min(slippage_rate, 0.20)
        
        slippage_cost = trade_size * slippage_rate
        
        logger.debug(
            "slippage_estimated",
            cost=slippage_cost,
            rate=slippage_rate,
            impact_ratio=impact_ratio
        )
        
        return slippage_cost

    def calculate_timing_cost(
        self,
        delay_minutes: float,
        price_velocity: float
    ) -> float:
        """Calculate cost of execution delay.
        
        If price is moving against you, delay is costly.
        
        Timing Cost = |price_velocity| * delay
        
        Args:
            delay_minutes: Execution delay in minutes.
            price_velocity: Rate of price change (per minute).
            
        Returns:
            Timing cost (positive = cost, negative = benefit).
        """
        if delay_minutes <= 0:
            return 0.0
        
        # Cost of price moving during delay
        timing_cost = abs(price_velocity) * delay_minutes
        
        logger.debug(
            "timing_cost_calculated",
            cost=timing_cost,
            delay=delay_minutes,
            velocity=price_velocity
        )
        
        return timing_cost

    def calculate_opportunity_cost(
        self,
        waiting_return: float,
        alternative_return: float,
        time_horizon_days: float
    ) -> float:
        """Calculate opportunity cost of capital.
        
        If you could earn better returns elsewhere, there's an opportunity cost.
        
        Opportunity Cost = (alternative_return - waiting_return) * time
        
        Args:
            waiting_return: Expected return while waiting for this trade.
            alternative_return: Return from next best alternative.
            time_horizon_days: Time until trade resolves.
            
        Returns:
            Opportunity cost.
        """
        if time_horizon_days <= 0:
            return 0.0
        
        daily_opportunity_cost = alternative_return - waiting_return
        
        # Only count if alternative is better
        if daily_opportunity_cost <= 0:
            return 0.0
        
        total_opportunity_cost = daily_opportunity_cost * time_horizon_days
        
        logger.debug(
            "opportunity_cost_calculated",
            cost=total_opportunity_cost,
            daily_cost=daily_opportunity_cost,
            horizon=time_horizon_days
        )
        
        return total_opportunity_cost

    def calculate_total_friction(
        self,
        trade_size: float,
        bid: float,
        ask: float,
        market_depth: float,
        volatility: float = 0.10,
        delay_minutes: float = 0.0,
        price_velocity: float = 0.0,
        side: str = 'buy'
    ) -> dict:
        """Calculate total all-in transaction costs.
        
        Args:
            trade_size: Size of trade.
            bid: Bid price.
            ask: Ask price.
            market_depth: Market depth.
            volatility: Volatility.
            delay_minutes: Execution delay.
            price_velocity: Price velocity.
            side: 'buy' or 'sell'.
            
        Returns:
            Dictionary with breakdown of all costs.
        """
        costs = {}
        
        # Base fee (always charged)
        costs['base_fee'] = self.calculate_base_fee(trade_size)
        
        # Spread cost (always incurred when crossing)
        costs['spread_cost'] = self.calculate_spread_cost(bid, ask, trade_size, side)
        
        # Slippage (for large trades)
        costs['slippage'] = self.estimate_slippage(trade_size, market_depth, volatility)
        
        # Timing cost (if delayed)
        costs['timing_cost'] = self.calculate_timing_cost(delay_minutes, price_velocity)
        
        # Total friction
        costs['total_friction'] = sum(costs.values())
        
        # Effective cost rate
        if trade_size > 0:
            costs['effective_cost_rate'] = costs['total_friction'] / trade_size
        else:
            costs['effective_cost_rate'] = 0.0
        
        # Breakdown percentages
        if costs['total_friction'] > 0:
            costs['base_fee_pct'] = costs['base_fee'] / costs['total_friction']
            costs['spread_pct'] = costs['spread_cost'] / costs['total_friction']
            costs['slippage_pct'] = costs['slippage'] / costs['total_friction']
            costs['timing_pct'] = costs['timing_cost'] / costs['total_friction']
        
        logger.info(
            "total_friction_calculated",
            total=costs['total_friction'],
            rate=costs['effective_cost_rate'],
            breakdown=f"fee={costs['base_fee']:.2f}, spread={costs['spread_cost']:.2f}, "
                     f"slippage={costs['slippage']:.2f}, timing={costs['timing_cost']:.2f}"
        )
        
        return costs

    def calculate_market_impact_curve(
        self,
        market_depth: float,
        volatility: float,
        trade_sizes: list[float]
    ) -> dict:
        """Calculate market impact for various trade sizes.
        
        Shows how slippage scales with size.
        
        Args:
            market_depth: Available market depth.
            volatility: Market volatility.
            trade_sizes: List of trade sizes to evaluate.
            
        Returns:
            Dictionary mapping trade size to impact.
        """
        impact_curve = {}
        
        for size in trade_sizes:
            slippage = self.estimate_slippage(size, market_depth, volatility)
            impact_rate = slippage / size if size > 0 else 0.0
            impact_curve[size] = {
                'slippage_dollars': slippage,
                'impact_rate': impact_rate,
                'impact_bps': impact_rate * 10000
            }
        
        logger.debug(
            "market_impact_curve_calculated",
            n_sizes=len(trade_sizes),
            max_impact=max((v['impact_bps'] for v in impact_curve.values()), default=0)
        )
        
        return impact_curve

    def calculate_break_even_edge(
        self,
        trade_size: float,
        bid: float,
        ask: float,
        market_depth: float,
        volatility: float = 0.10
    ) -> float:
        """Calculate minimum edge needed to break even after costs.
        
        This is the edge required just to cover transaction costs.
        
        Your true edge must exceed this to be profitable.
        
        Args:
            trade_size: Trade size.
            bid: Bid price.
            ask: Ask price.
            market_depth: Market depth.
            volatility: Volatility.
            
        Returns:
            Break-even edge (as fraction, e.g., 0.03 for 3%).
        """
        costs = self.calculate_total_friction(
            trade_size=trade_size,
            bid=bid,
            ask=ask,
            market_depth=market_depth,
            volatility=volatility
        )
        
        # Break-even edge = total costs / trade size
        break_even = costs['total_friction'] / trade_size if trade_size > 0 else 0.0
        
        logger.info(
            "break_even_edge_calculated",
            break_even=break_even,
            break_even_pct=break_even * 100
        )
        
        return break_even

    def optimize_trade_size(
        self,
        edge: float,
        kelly_fraction: float,
        bid: float,
        ask: float,
        market_depth: float,
        volatility: float,
        bankroll: float
    ) -> dict:
        """Find optimal trade size accounting for costs.
        
        Reduces Kelly bet size if transaction costs eat into edge.
        
        Args:
            edge: Your estimated edge.
            kelly_fraction: Kelly fraction.
            bid: Bid price.
            ask: Ask price.
            market_depth: Market depth.
            volatility: Volatility.
            bankroll: Current bankroll.
            
        Returns:
            Dictionary with optimal size and analysis.
        """
        # Start with Kelly-suggested size
        kelly_size = bankroll * kelly_fraction
        
        # Calculate costs at Kelly size
        costs = self.calculate_total_friction(
            trade_size=kelly_size,
            bid=bid,
            ask=ask,
            market_depth=market_depth,
            volatility=volatility
        )
        
        # Net edge after costs
        net_edge = edge - costs['effective_cost_rate']
        
        result = {
            'kelly_size': kelly_size,
            'total_costs': costs['total_friction'],
            'cost_rate': costs['effective_cost_rate'],
            'gross_edge': edge,
            'net_edge': net_edge,
            'profitable': net_edge > 0,
        }
        
        # If costs eat entire edge, reduce size
        if net_edge <= 0:
            result['recommended_size'] = 0.0
            result['recommendation'] = 'NO_TRADE'
            result['reason'] = 'Transaction costs exceed edge'
        elif costs['effective_cost_rate'] > edge * 0.5:
            # Costs are > 50% of edge, trade smaller
            reduction_factor = 0.5
            result['recommended_size'] = kelly_size * reduction_factor
            result['recommendation'] = 'REDUCE_SIZE'
            result['reason'] = 'High transaction costs, trade smaller'
        else:
            result['recommended_size'] = kelly_size
            result['recommendation'] = 'TRADE_KELLY_SIZE'
            result['reason'] = 'Costs acceptable'
        
        logger.info(
            "trade_size_optimized",
            recommendation=result['recommendation'],
            kelly_size=kelly_size,
            recommended_size=result['recommended_size'],
            net_edge=net_edge
        )
        
        return result
