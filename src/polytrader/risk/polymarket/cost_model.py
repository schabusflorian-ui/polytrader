"""
Execution cost modeling for prediction markets.

Models all costs that reduce realized edge: spread, slippage, fees, and opportunity cost.
Key principle: Costs are REAL and measurable - use conservative estimates.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, OrderbookSnapshot
from polytrader.risk.polymarket.edge_estimation_models import (
    CostBreakdown,
    CostEstimate,
)
from polytrader.risk.polymarket.liquidity_tiers import (
    LiquidityTier,
    LiquidityTierClassifier,
    LiquidityTierConfig,
)

logger = get_logger(__name__)


class ExecutionCostModel:
    """Model all costs that reduce realized edge.
    
    Conservative approach: Better to overestimate costs than underestimate.
    """
    
    def __init__(
        self,
        platform_fee_rate: float = 0.02,  # 2% on profits
        opportunity_cost_rate: float = 0.0001,  # Negligible for short holds
    ):
        """Initialize cost model.
        
        Args:
            platform_fee_rate: Platform fee as fraction (e.g., 0.02 = 2%).
            opportunity_cost_rate: Daily opportunity cost rate.
        """
        self.platform_fee_rate = platform_fee_rate
        self.opportunity_cost_rate = opportunity_cost_rate
        self.liquidity_classifier = LiquidityTierClassifier(LiquidityTierConfig())
    
    def estimate_spread_cost(
        self,
        market: Market,
        orderbook: Optional[OrderbookSnapshot] = None,
        liquidity_tier: Optional[LiquidityTier] = None,
    ) -> Decimal:
        """Estimate bid-ask spread cost as % of price.
        
        Args:
            market: Market to analyze.
            orderbook: Optional orderbook snapshot.
            liquidity_tier: Optional pre-computed liquidity tier.
        
        Returns:
            Spread cost as decimal (e.g., 0.01 = 1%).
        """
        # If we have actual orderbook data, use it
        if orderbook and orderbook.best_bid and orderbook.best_ask:
            bid = float(orderbook.best_bid)
            ask = float(orderbook.best_ask)
            
            if bid > 0 and ask > bid:
                mid = (bid + ask) / 2
                if mid > 0:
                    spread_pct = (ask - bid) / mid
                    logger.debug(
                        "spread_from_orderbook",
                        market_id=market.id,
                        spread_pct=f"{spread_pct:.4f}",
                    )
                    return Decimal(str(spread_pct))
        
        # Otherwise, estimate from liquidity tier
        if liquidity_tier is None:
            liquidity_tier = self.liquidity_classifier.classify_market(market)
        
        # Conservative estimates by tier
        spread_by_tier = {
            LiquidityTier.HIGH: Decimal("0.002"),   # 0.2%
            LiquidityTier.MEDIUM: Decimal("0.005"),  # 0.5%
            LiquidityTier.LOW: Decimal("0.015"),     # 1.5%
            LiquidityTier.LOW: Decimal("0.035"),    # 3.5%
            LiquidityTier.FILTER: Decimal("0.10"),  # 10% (avoid these)
        }
        
        spread_cost = spread_by_tier.get(liquidity_tier, Decimal("0.02"))
        
        logger.debug(
            "spread_from_tier",
            market_id=market.id,
            tier=liquidity_tier.value,
            spread_pct=str(spread_cost),
        )
        
        return spread_cost
    
    def estimate_slippage(
        self,
        market: Market,
        order_size: Decimal,
        liquidity_tier: Optional[LiquidityTier] = None,
        orderbook: Optional[OrderbookSnapshot] = None,
    ) -> Decimal:
        """Estimate price impact from order size.
        
        Simple model: slippage = (order_size / available_liquidity) * impact_factor
        
        Args:
            market: Market to analyze.
            order_size: Order size in dollars.
            liquidity_tier: Optional pre-computed liquidity tier.
            orderbook: Optional orderbook snapshot for precise calculation.
        
        Returns:
            Slippage as decimal (e.g., 0.01 = 1%).
        """
        # Get available liquidity
        available_liquidity = market.liquidity or market.volume_24h
        
        if available_liquidity <= 0:
            # No liquidity data - use conservative default
            logger.warning("no_liquidity_data", market_id=market.id)
            return Decimal("0.05")  # 5% default
        
        # Calculate order size as fraction of liquidity
        order_fraction = float(order_size) / float(available_liquidity)
        
        # Get impact factor by tier
        if liquidity_tier is None:
            liquidity_tier = self.liquidity_classifier.classify_market(market)
        
        # Impact factors (conservative): how much slippage per unit of liquidity used
        impact_by_tier = {
            LiquidityTier.HIGH: 0.05,    # 0.5% slippage per 10% of liquidity
            LiquidityTier.MEDIUM: 0.10,  # 1% slippage per 10% of liquidity
            LiquidityTier.LOW: 0.20,     # 2% slippage per 10% of liquidity
            LiquidityTier.LOW: 0.50,    # 5% slippage per 10% of liquidity
            LiquidityTier.FILTER: 1.0,   # 10% slippage per 10% of liquidity (avoid)
        }
        
        impact_factor = impact_by_tier.get(liquidity_tier, 0.3)
        
        # Calculate slippage (square root model - market impact grows nonlinearly)
        # Use sqrt to model that first units have less impact than later units
        slippage = Decimal(str(impact_factor * (order_fraction ** 0.5)))
        
        # Cap at reasonable maximum
        slippage = min(slippage, Decimal("0.20"))  # 20% max
        
        logger.debug(
            "slippage_estimated",
            market_id=market.id,
            order_size=str(order_size),
            liquidity=str(available_liquidity),
            order_fraction=f"{order_fraction:.4f}",
            slippage_pct=str(slippage),
        )
        
        return slippage
    
    def estimate_fee_cost(
        self,
        potential_profit: Decimal,
        entry_price: Decimal,
    ) -> Decimal:
        """Estimate platform fees.
        
        Polymarket charges fees on profits (not notional).
        
        Args:
            potential_profit: Expected profit if trade wins.
            entry_price: Entry price.
        
        Returns:
            Fee cost as decimal.
        """
        # Fees are charged on profits
        # For binary market: profit = (1 - entry_price) if win
        if potential_profit > 0:
            fee = potential_profit * Decimal(str(self.platform_fee_rate))
            return fee
        
        return Decimal("0")
    
    def estimate_opportunity_cost(
        self,
        order_size: Decimal,
        holding_time: timedelta,
    ) -> Decimal:
        """Estimate opportunity cost of capital.
        
        Typically negligible for short-term prediction market trades.
        
        Args:
            order_size: Order size in dollars.
            holding_time: Expected holding period.
        
        Returns:
            Opportunity cost as decimal.
        """
        days = holding_time.total_seconds() / 86400
        cost = order_size * Decimal(str(self.opportunity_cost_rate)) * Decimal(str(days))
        return cost
    
    def estimate_total_cost(
        self,
        market: Market,
        order_size: Decimal,
        entry_price: Decimal,
        holding_time: Optional[timedelta] = None,
        orderbook: Optional[OrderbookSnapshot] = None,
        liquidity_tier: Optional[LiquidityTier] = None,
    ) -> CostEstimate:
        """Estimate total execution costs for an order.
        
        Args:
            market: Market to trade.
            order_size: Order size in dollars.
            entry_price: Entry price (0-1).
            holding_time: Expected holding period (defaults to 24 hours).
            orderbook: Optional orderbook snapshot.
            liquidity_tier: Optional pre-computed liquidity tier.
        
        Returns:
            Complete cost estimate with breakdown.
        """
        if holding_time is None:
            holding_time = timedelta(hours=24)
        
        if liquidity_tier is None:
            liquidity_tier = self.liquidity_classifier.classify_market(market)
        
        # Estimate each cost component
        spread_cost = self.estimate_spread_cost(market, orderbook, liquidity_tier)
        slippage_cost = self.estimate_slippage(market, order_size, liquidity_tier, orderbook)
        
        # Calculate potential profit for fee estimation
        potential_profit = order_size * (Decimal("1") - entry_price)
        fee_cost = self.estimate_fee_cost(potential_profit, entry_price)
        
        opportunity_cost = self.estimate_opportunity_cost(order_size, holding_time)
        
        # Convert percentage costs to dollar amounts
        spread_cost_dollars = spread_cost * order_size
        slippage_cost_dollars = slippage_cost * order_size
        
        # Total cost
        total_cost = spread_cost_dollars + slippage_cost_dollars + fee_cost + opportunity_cost
        
        # Calculate effective price after costs
        # For a BUY: effective_price = entry_price + costs
        cost_per_unit = total_cost / (order_size / entry_price) if order_size > 0 else Decimal("0")
        effective_price = entry_price + cost_per_unit
        
        # Generate warnings
        warnings = []
        if spread_cost > Decimal("0.02"):
            warnings.append("high_spread_cost")
        if slippage_cost > Decimal("0.03"):
            warnings.append("high_slippage")
        if total_cost > order_size * Decimal("0.1"):
            warnings.append("total_cost_exceeds_10pct")
        
        breakdown = CostBreakdown(
            spread_cost=spread_cost,
            slippage_cost=slippage_cost,
            fee_cost=fee_cost,
            opportunity_cost=opportunity_cost,
            total_cost=total_cost,
        )
        
        estimate = CostEstimate(
            order_size=order_size,
            order_value=order_size,
            breakdown=breakdown,
            effective_price=effective_price,
            base_price=entry_price,
            warnings=warnings,
        )
        
        logger.debug(
            "cost_estimate_complete",
            market_id=market.id,
            order_size=str(order_size),
            total_cost=str(total_cost),
            cost_pct=f"{float(total_cost / order_size):.2%}" if order_size > 0 else "0%",
        )
        
        return estimate
    
    def calculate_cost_as_pct_of_edge(
        self,
        cost_estimate: CostEstimate,
        raw_edge: float,
    ) -> float:
        """Calculate costs as percentage of raw edge.
        
        Warning if >50% - costs are eating too much edge.
        
        Args:
            cost_estimate: Cost estimate.
            raw_edge: Raw edge before costs.
        
        Returns:
            Cost as percentage of edge (e.g., 0.5 = 50%).
        """
        if raw_edge <= 0:
            return float('inf')
        
        cost_dollars = float(cost_estimate.breakdown.total_cost)
        edge_dollars = float(cost_estimate.order_size) * raw_edge
        
        if edge_dollars <= 0:
            return float('inf')
        
        return cost_dollars / edge_dollars
