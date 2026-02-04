"""
Advanced Liquidity Modeling.

Estimates market impact, slippage, and optimal position sizing based on liquidity.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market
from polytrader.core.types import OrderType

logger = get_logger(__name__)


@dataclass
class MarketImpact:
    """Market impact estimation."""

    expected_price_impact_bps: float
    """Expected price impact in basis points (bps)."""

    expected_slippage_bps: float
    """Expected slippage in basis points."""

    optimal_execution_size: Decimal
    """Optimal execution size given liquidity."""

    estimated_fill_time_seconds: float
    """Estimated time to fill order (seconds)."""

    confidence: float
    """Confidence in estimation (0.0 to 1.0)."""


class LiquidityModel:
    """Advanced liquidity modeling for position sizing.

    Estimates market impact and slippage to optimize position sizes.
    """

    def __init__(
        self,
        max_impact_bps: float = 10.0,  # Max 10 bps impact
        min_liquidity_ratio: float = 0.1,  # Position < 10% of liquidity
    ):
        """Initialize liquidity model.

        Args:
            max_impact_bps: Maximum acceptable price impact (basis points).
            min_liquidity_ratio: Minimum liquidity ratio (position / liquidity).
        """
        self.max_impact_bps = max_impact_bps
        self.min_liquidity_ratio = min_liquidity_ratio

    def estimate_market_impact(
        self,
        position_size: Decimal,
        market: Market,
        order_type: OrderType,
    ) -> MarketImpact:
        """Estimate market impact of trade.

        Args:
            position_size: Proposed position size.
            market: Market being traded.
            order_type: Order type (market vs limit).

        Returns:
            MarketImpact with impact estimates.
        """
        if market.liquidity <= 0:
            # No liquidity - maximum impact
            return MarketImpact(
                expected_price_impact_bps=1000.0,  # 10% impact
                expected_slippage_bps=1000.0,
                optimal_execution_size=Decimal("0"),
                estimated_fill_time_seconds=3600.0,  # 1 hour
                confidence=0.5,
            )

        # Calculate position size as fraction of liquidity
        utilization = float(position_size / market.liquidity)

        # Estimate price impact (simplified square-root model)
        # Impact increases with square root of utilization
        base_impact_bps = 5.0  # Base impact at low utilization
        impact_bps = base_impact_bps * (utilization**0.5) * 100  # Scale to bps

        # Market orders have higher impact than limit orders
        if order_type == OrderType.MARKET:
            impact_bps *= 1.5
        else:
            impact_bps *= 0.7  # Limit orders have less impact

        # Estimate slippage (typically 0.5x to 1.0x of impact)
        slippage_bps = impact_bps * 0.75

        # Calculate optimal size (max size for target impact)
        # target_impact = base_impact * sqrt(optimal_utilization)
        # optimal_utilization = (target_impact / base_impact)^2
        target_impact_ratio = self.max_impact_bps / (base_impact_bps * 100)
        optimal_utilization = min(target_impact_ratio**2, self.min_liquidity_ratio)
        optimal_execution_size = market.liquidity * Decimal(str(optimal_utilization))

        # Estimate fill time (simplified - based on liquidity)
        if order_type == OrderType.MARKET:
            fill_time_seconds = 1.0  # Instant for market orders
        else:
            # Limit orders take longer (estimate based on utilization)
            fill_time_seconds = 60.0 * (1.0 + utilization * 10)  # 1 min to 11 min

        # Calculate confidence (higher if more liquidity)
        confidence = min(1.0, float(market.liquidity / Decimal("10000")))  # More liquidity = higher confidence

        return MarketImpact(
            expected_price_impact_bps=impact_bps,
            expected_slippage_bps=slippage_bps,
            optimal_execution_size=optimal_execution_size,
            estimated_fill_time_seconds=fill_time_seconds,
            confidence=confidence,
        )

    def calculate_liquidity_adjusted_size(
        self,
        desired_size: Decimal,
        market: Market,
        max_impact_bps: Optional[float] = None,
        order_type: OrderType = OrderType.LIMIT,
    ) -> Decimal:
        """Calculate position size adjusted for liquidity.

        Args:
            desired_size: Desired position size.
            market: Market being traded.
            max_impact_bps: Maximum acceptable impact (uses default if None).
            order_type: Order type.

        Returns:
            Liquidity-adjusted position size.
        """
        if max_impact_bps is None:
            max_impact_bps = self.max_impact_bps

        # Estimate impact for desired size
        impact = self.estimate_market_impact(desired_size, market, order_type)

        # If impact is acceptable, return desired size
        if impact.expected_price_impact_bps <= max_impact_bps:
            return desired_size

        # Otherwise, use optimal size
        optimal_size = impact.optimal_execution_size

        logger.debug(
            "position_size_adjusted_for_liquidity",
            desired_size=str(desired_size),
            optimal_size=str(optimal_size),
            impact_bps=impact.expected_price_impact_bps,
            market_id=market.id,
        )

        return optimal_size

    def calculate_max_position_size(
        self,
        market: Market,
        max_impact_bps: Optional[float] = None,
    ) -> Decimal:
        """Calculate maximum position size given liquidity constraints.

        Args:
            market: Market being traded.
            max_impact_bps: Maximum acceptable impact (uses default if None).

        Returns:
            Maximum position size.
        """
        if max_impact_bps is None:
            max_impact_bps = self.max_impact_bps

        # Use liquidity ratio
        max_size = market.liquidity * Decimal(str(self.min_liquidity_ratio))

        # Also check impact-based limit
        from polytrader.core.types import OrderSide
        dummy_order = Order(
            market_id=market.id,
            outcome_id="dummy",
            side=OrderSide.BUY,  # Use buy side for max position estimation
            order_type=OrderType.LIMIT,
            quantity=max_size,
            price=Decimal("0.5"),
        )
        impact = self.estimate_market_impact(max_size, market, OrderType.LIMIT)

        if impact.expected_price_impact_bps > max_impact_bps:
            # Reduce size to meet impact constraint
            scale_factor = max_impact_bps / impact.expected_price_impact_bps
            max_size = max_size * Decimal(str(scale_factor))

        return max_size

