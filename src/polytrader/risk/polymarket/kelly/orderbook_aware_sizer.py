"""
Orderbook-aware position sizing.

Optimizes order type selection, entry timing, and order splitting
based on orderbook analysis.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.core.types import OrderSide, OrderType
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.liquidity_analyzer import LiquidityAnalyzer

logger = get_logger(__name__)


@dataclass
class OptimalEntry:
    """Optimal entry strategy."""
    
    size: Decimal
    """Optimal position size."""
    
    price: Decimal
    """Optimal entry price."""
    
    order_type: OrderType
    """Recommended order type (MARKET or LIMIT)."""
    
    urgency: float
    """Urgency score [0.0, 1.0]. Higher = more urgent."""
    
    should_split: bool
    """Whether to split the order."""
    
    split_sizes: list[Decimal]
    """If splitting, sizes for each order."""
    
    expected_slippage: Decimal
    """Expected slippage for this strategy."""


class OrderbookAwareSizer:
    """Optimize entry strategy based on orderbook analysis.
    
    Determines:
    - Optimal order type (market vs limit)
    - Optimal entry timing
    - Whether to split orders
    - Expected execution cost
    """
    
    def __init__(self, config: KellyConfig, liquidity_analyzer: Optional[LiquidityAnalyzer] = None):
        """Initialize orderbook-aware sizer.
        
        Args:
            config: Kelly configuration.
            liquidity_analyzer: Optional liquidity analyzer (creates one if not provided).
        """
        self.config = config
        self.liquidity_analyzer = liquidity_analyzer or LiquidityAnalyzer(config)
        self.max_order_size_ratio = 0.05  # Don't use >5% of orderbook in single order
        self.split_threshold = 0.10  # Split if >10% of orderbook
    
    def calculate_optimal_entry(
        self,
        desired_size: Decimal,
        orderbook: Optional[OrderbookSnapshot],
        side: OrderSide,
        urgency: float = 0.5,
        base_price: Optional[Decimal] = None,
    ) -> OptimalEntry:
        """Calculate optimal entry strategy.
        
        Args:
            desired_size: Desired position size.
            orderbook: Current orderbook snapshot.
            side: Order side (BUY or SELL).
            urgency: Urgency score [0.0, 1.0]. 0=patient, 1=immediate.
            base_price: Base price (midpoint if not provided).
        
        Returns:
            Optimal entry strategy.
        """
        if not orderbook:
            # No orderbook, use market order
            if base_price is None:
                base_price = Decimal("0.5")
            
            return OptimalEntry(
                size=desired_size,
                price=base_price,
                order_type=OrderType.MARKET,
                urgency=urgency,
                should_split=False,
                split_sizes=[desired_size],
                expected_slippage=base_price * Decimal("0.01"),  # 1% conservative
            )
        
        # Analyze liquidity
        liquidity_analysis = self.liquidity_analyzer.analyze_liquidity(
            order_size=desired_size,
            orderbook=orderbook,
            side=side,
            base_price=base_price,
        )
        
        # Determine if we should split
        should_split = liquidity_analysis.orderbook_depth_utilization > self.split_threshold
        
        # Determine order type based on urgency and liquidity
        if urgency > 0.7 or liquidity_analysis.orderbook_depth_utilization < 0.05:
            # High urgency or good liquidity: use market order
            order_type = OrderType.MARKET
            price = liquidity_analysis.effective_price
            split_sizes = self._calculate_split_sizes(desired_size, orderbook, side) if should_split else [desired_size]
        else:
            # Low urgency and sufficient liquidity: use limit order
            order_type = OrderType.LIMIT
            # Set limit price slightly better than current best
            if side == OrderSide.BUY:
                if orderbook.best_bid_price:
                    price = orderbook.best_bid_price + (orderbook.best_ask_price - orderbook.best_bid_price) * Decimal("0.1")
                else:
                    price = liquidity_analysis.effective_price
            else:
                if orderbook.best_ask_price:
                    price = orderbook.best_ask_price - (orderbook.best_ask_price - orderbook.best_bid_price) * Decimal("0.1")
                else:
                    price = liquidity_analysis.effective_price
            # Split limit orders too if needed
            split_sizes = self._calculate_split_sizes(desired_size, orderbook, side) if should_split else [desired_size]
        
        return OptimalEntry(
            size=desired_size,
            price=price,
            order_type=order_type,
            urgency=urgency,
            should_split=should_split,
            split_sizes=split_sizes,
            expected_slippage=liquidity_analysis.slippage,
        )
    
    def _calculate_split_sizes(
        self,
        total_size: Decimal,
        orderbook: OrderbookSnapshot,
        side: OrderSide,
    ) -> list[Decimal]:
        """Calculate optimal split sizes for large orders.
        
        Splits order into multiple smaller orders to reduce market impact.
        
        Args:
            total_size: Total desired size.
            orderbook: Orderbook snapshot.
            side: Order side.
        
        Returns:
            List of split sizes.
        """
        # Simple strategy: split into 3-5 orders
        num_splits = min(5, max(3, int(float(total_size) / 100)))  # Adaptive number
        
        # Equal splits
        split_size = total_size / Decimal(str(num_splits))
        
        return [split_size] * num_splits
    
    def should_wait_for_better_price(
        self,
        desired_price: Decimal,
        current_price: Decimal,
        side: OrderSide,
        time_horizon: float = 300.0,  # 5 minutes
    ) -> bool:
        """Determine if we should wait for a better price.
        
        Args:
            desired_price: Desired entry price.
            current_price: Current market price.
            side: Order side.
            time_horizon: Time horizon in seconds.
        
        Returns:
            True if we should wait, False if we should enter now.
        """
        if side == OrderSide.BUY:
            # For buys, wait if current price is above desired
            price_diff = current_price - desired_price
            # Wait if price is >1% above desired
            return price_diff > desired_price * Decimal("0.01")
        else:
            # For sells, wait if current price is below desired
            price_diff = desired_price - current_price
            # Wait if price is >1% below desired
            return price_diff > desired_price * Decimal("0.01")
