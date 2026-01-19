"""
Liquidity analyzer for Kelly bet sizing.

Analyzes orderbook depth, calculates market impact and slippage,
and determines effective execution prices for position sizing.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.core.types import OrderSide
from polytrader.risk.polymarket.kelly.config import KellyConfig

logger = get_logger(__name__)


@dataclass
class LiquidityAnalysis:
    """Result of liquidity analysis."""

    effective_price: Decimal
    """Effective execution price including slippage."""
    
    slippage: Decimal
    """Slippage amount (positive = additional cost)."""
    
    market_impact: Decimal
    """Market impact (price movement due to order size)."""
    
    available_liquidity: Decimal
    """Available liquidity at acceptable price levels."""
    
    max_safe_size: Decimal
    """Maximum position size that won't move market significantly."""
    
    orderbook_depth_utilization: float
    """Fraction of orderbook depth that would be consumed."""


class LiquidityAnalyzer:
    """Analyze orderbook liquidity and calculate execution costs.
    
    Provides realistic execution price estimates by:
    - Walking the orderbook to calculate average fill price
    - Estimating market impact from order size
    - Calculating slippage
    - Determining maximum safe position size
    """

    def __init__(self, config: KellyConfig):
        """Initialize liquidity analyzer.
        
        Args:
            config: Kelly configuration.
        """
        self.config = config
        # Handle missing max_liquidity_utilization for backward compatibility
        self.max_liquidity_utilization = getattr(config, 'max_liquidity_utilization', 0.10)

    def analyze_liquidity(
        self,
        order_size: Decimal,
        orderbook: Optional[OrderbookSnapshot],
        side: OrderSide,
        base_price: Optional[Decimal] = None,
    ) -> LiquidityAnalysis:
        """Analyze liquidity and calculate effective execution price.
        
        Args:
            order_size: Desired order size.
            orderbook: Current orderbook snapshot.
            side: Order side (BUY or SELL).
            base_price: Base price (midpoint if not provided).
        
        Returns:
            Liquidity analysis with effective price and constraints.
        """
        if not orderbook:
            # No orderbook data, use base price with conservative slippage
            if base_price is None:
                base_price = Decimal("0.5")
            
            slippage = base_price * Decimal("0.01")  # Assume 1% slippage
            effective_price = base_price + slippage if side == OrderSide.BUY else base_price - slippage
            
            return LiquidityAnalysis(
                effective_price=effective_price,
                slippage=slippage,
                market_impact=Decimal("0"),
                available_liquidity=Decimal("1000000"),  # Assume infinite
                max_safe_size=order_size * Decimal("10"),  # No constraint
                orderbook_depth_utilization=0.0,
            )
        
        # Calculate base price (midpoint if available, else best bid/ask)
        if base_price is None:
            base_price = self._get_base_price(orderbook, side)
        
        # Calculate effective price by walking orderbook
        effective_price, slippage, market_impact = self.calculate_effective_price(
            order_size, orderbook, side, base_price
        )
        
        # Calculate available liquidity
        available_liquidity = self._calculate_available_liquidity(orderbook, side)
        
        # Calculate maximum safe size (don't use more than X% of orderbook)
        max_safe_size = available_liquidity * Decimal(str(self.max_liquidity_utilization))
        
        # Calculate orderbook depth utilization
        if available_liquidity > 0:
            utilization = float(order_size / available_liquidity)
        else:
            utilization = 1.0  # 100% if no liquidity
        
        return LiquidityAnalysis(
            effective_price=effective_price,
            slippage=slippage,
            market_impact=market_impact,
            available_liquidity=available_liquidity,
            max_safe_size=max_safe_size,
            orderbook_depth_utilization=utilization,
        )

    def calculate_effective_price(
        self,
        order_size: Decimal,
        orderbook: OrderbookSnapshot,
        side: OrderSide,
        base_price: Decimal,
    ) -> tuple[Decimal, Decimal, Decimal]:
        """Calculate effective execution price with slippage and market impact.
        
        Walks the orderbook to determine average fill price for the order size.
        
        Args:
            order_size: Order size.
            orderbook: Orderbook snapshot.
            side: Order side.
            base_price: Base price (midpoint or best bid/ask).
        
        Returns:
            Tuple of (effective_price, slippage, market_impact).
        """
        if side == OrderSide.BUY:
            return self._calculate_buy_price(order_size, orderbook, base_price)
        else:
            return self._calculate_sell_price(order_size, orderbook, base_price)

    def _calculate_buy_price(
        self, order_size: Decimal, orderbook: OrderbookSnapshot, base_price: Decimal
    ) -> tuple[Decimal, Decimal, Decimal]:
        """Calculate effective price for buying (consuming asks).
        
        Args:
            order_size: Order size.
            orderbook: Orderbook snapshot.
            base_price: Base price.
        
        Returns:
            Tuple of (effective_price, slippage, market_impact).
        """
        if not orderbook.asks or len(orderbook.asks) == 0:
            # No asks, use base price with conservative slippage
            slippage = base_price * Decimal("0.02")
            effective_price = base_price + slippage
            return effective_price, slippage, slippage
        
        # Walk the orderbook asks
        total_cost = Decimal("0")
        remaining_qty = order_size
        levels_consumed = 0
        
        for ask in orderbook.asks:
            if remaining_qty <= 0:
                break
            
            price = Decimal(str(ask.get("price", 0)))
            size = Decimal(str(ask.get("size", 0)))
            
            if price <= 0 or size <= 0:
                continue
            
            qty_to_take = min(remaining_qty, size)
            total_cost += price * qty_to_take
            remaining_qty -= qty_to_take
            levels_consumed += 1
        
        if order_size > 0:
            effective_price = total_cost / order_size
        else:
            effective_price = base_price
        
        # Slippage is difference from base price
        slippage = effective_price - base_price
        
        # Market impact is the price movement
        # For large orders, impact increases non-linearly
        market_impact = self._calculate_market_impact(
            order_size, orderbook, OrderSide.BUY, slippage
        )
        
        return effective_price, slippage, market_impact

    def _calculate_sell_price(
        self, order_size: Decimal, orderbook: OrderbookSnapshot, base_price: Decimal
    ) -> tuple[Decimal, Decimal, Decimal]:
        """Calculate effective price for selling (consuming bids).
        
        Args:
            order_size: Order size.
            orderbook: Orderbook snapshot.
            base_price: Base price.
        
        Returns:
            Tuple of (effective_price, slippage, market_impact).
        """
        if not orderbook.bids or len(orderbook.bids) == 0:
            # No bids, use base price with conservative slippage
            slippage = base_price * Decimal("0.02")
            effective_price = base_price - slippage
            return effective_price, slippage, slippage
        
        # Walk the orderbook bids
        total_proceeds = Decimal("0")
        remaining_qty = order_size
        levels_consumed = 0
        
        for bid in orderbook.bids:
            if remaining_qty <= 0:
                break
            
            price = Decimal(str(bid.get("price", 0)))
            size = Decimal(str(bid.get("size", 0)))
            
            if price <= 0 or size <= 0:
                continue
            
            qty_to_take = min(remaining_qty, size)
            total_proceeds += price * qty_to_take
            remaining_qty -= qty_to_take
            levels_consumed += 1
        
        if order_size > 0:
            effective_price = total_proceeds / order_size
        else:
            effective_price = base_price
        
        # Slippage is difference from base price (negative for sells)
        slippage = base_price - effective_price
        
        # Market impact
        market_impact = self._calculate_market_impact(
            order_size, orderbook, OrderSide.SELL, slippage
        )
        
        return effective_price, slippage, market_impact

    def _calculate_market_impact(
        self,
        order_size: Decimal,
        orderbook: OrderbookSnapshot,
        side: OrderSide,
        linear_slippage: Decimal,
    ) -> Decimal:
        """Calculate non-linear market impact.
        
        Market impact increases non-linearly with order size relative to
        orderbook depth. Uses square-root model: impact ∝ sqrt(size/depth).
        
        Args:
            order_size: Order size.
            orderbook: Orderbook snapshot.
            side: Order side.
            linear_slippage: Linear slippage from orderbook walk.
        
        Returns:
            Market impact (additional price movement).
        """
        available_liquidity = self._calculate_available_liquidity(orderbook, side)
        
        if available_liquidity <= 0:
            return linear_slippage * Decimal("2")  # High impact if no liquidity
        
        # Square-root model: impact increases with sqrt(size/depth)
        utilization = float(order_size / available_liquidity)
        impact_multiplier = Decimal(str(utilization ** 0.5))  # Square root
        
        # Base impact is linear slippage, scaled by utilization
        market_impact = linear_slippage * (Decimal("1") + impact_multiplier)
        
        return market_impact

    def _calculate_available_liquidity(
        self, orderbook: OrderbookSnapshot, side: OrderSide
    ) -> Decimal:
        """Calculate available liquidity in orderbook.
        
        Args:
            orderbook: Orderbook snapshot.
            side: Order side.
        
        Returns:
            Total available liquidity.
        """
        if side == OrderSide.BUY:
            # Sum all ask sizes
            if not orderbook.asks:
                return Decimal("0")
            
            total = Decimal("0")
            for ask in orderbook.asks:
                size = Decimal(str(ask.get("size", 0)))
                total += size
            return total
        else:
            # Sum all bid sizes
            if not orderbook.bids:
                return Decimal("0")
            
            total = Decimal("0")
            for bid in orderbook.bids:
                size = Decimal(str(bid.get("size", 0)))
                total += size
            return total

    def _get_base_price(
        self, orderbook: OrderbookSnapshot, side: OrderSide
    ) -> Decimal:
        """Get base price from orderbook.
        
        Uses midpoint if available, otherwise best bid/ask.
        
        Args:
            orderbook: Orderbook snapshot.
            side: Order side.
        
        Returns:
            Base price.
        """
        # Try midpoint first
        if orderbook.midpoint is not None:
            return orderbook.midpoint
        
        # Fall back to best bid/ask
        if side == OrderSide.BUY:
            if orderbook.best_ask_price is not None:
                return orderbook.best_ask_price
            elif orderbook.best_bid_price is not None:
                return orderbook.best_bid_price
        else:
            if orderbook.best_bid_price is not None:
                return orderbook.best_bid_price
            elif orderbook.best_ask_price is not None:
                return orderbook.best_ask_price
        
        # Default fallback
        return Decimal("0.5")

    def calculate_max_safe_size(
        self,
        orderbook: Optional[OrderbookSnapshot],
        side: OrderSide,
        max_utilization: float = 0.10,
    ) -> Decimal:
        """Calculate maximum safe position size.
        
        Maximum size that won't move the market significantly.
        
        Args:
            orderbook: Orderbook snapshot.
            side: Order side.
            max_utilization: Maximum fraction of orderbook to use.
        
        Returns:
            Maximum safe size.
        """
        if not orderbook:
            return Decimal("1000000")  # No constraint if no orderbook
        
        available = self._calculate_available_liquidity(orderbook, side)
        return available * Decimal(str(max_utilization))
