"""
Maker Rebates System - Track and optimize for Polymarket maker rebate program.

Polymarket provides rebates on maker orders to incentivize liquidity provision.
This system tracks rebates and adjusts strategy parameters to maximize profitability.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market

logger = get_logger(__name__)


class MakerRebateTracker:
    """Track and optimize for Polymarket maker rebate program.
    
    Maker rebates provide additional revenue on top of spread capture,
    allowing market makers to quote tighter spreads while maintaining profitability.
    
    Typical rebate structure:
    - Tier 1 (High volume): 5 bps (0.05%)
    - Tier 2 (Medium volume): 3 bps (0.03%)
    - Tier 3 (Low volume): 1 bp (0.01%)
    """

    # Default rebate rates by tier (can be updated from API)
    DEFAULT_REBATE_RATES = {
        "tier_1": Decimal("0.0005"),  # 5 basis points
        "tier_2": Decimal("0.0003"),  # 3 basis points
        "tier_3": Decimal("0.0001"),  # 1 basis point
        "default": Decimal("0.0001"),  # 1 basis point for unknown tiers
    }

    # Market volume thresholds for tier classification
    TIER_1_VOLUME_THRESHOLD = Decimal("1000000")  # $1M+ volume
    TIER_2_VOLUME_THRESHOLD = Decimal("100000")   # $100k+ volume
    # Below Tier 2 threshold = Tier 3

    def __init__(
        self,
        rebate_rates: Optional[dict[str, Decimal]] = None,
        aggressiveness_factor: Decimal = Decimal("0.8"),
    ):
        """Initialize rebate tracker.

        Args:
            rebate_rates: Custom rebate rates by tier (overrides defaults).
            aggressiveness_factor: How much of rebate to pass to tighter spreads (0-1).
                                  0.8 = use 80% of rebate for tighter quotes, keep 20% as extra profit.
        """
        self.rebate_rates = rebate_rates or self.DEFAULT_REBATE_RATES.copy()
        self.aggressiveness_factor = aggressiveness_factor

        # Tracking
        self.total_rebates_earned = Decimal("0")
        self.rebates_by_market: dict[str, Decimal] = {}
        self.rebates_by_tier: dict[str, Decimal] = {}
        self.last_updated = datetime.now(timezone.utc)

    def classify_market_tier(self, market: Market) -> str:
        """Classify market into rebate tier based on volume.

        Args:
            market: Market to classify.

        Returns:
            Tier string ("tier_1", "tier_2", or "tier_3").
        """
        volume_24h = market.volume_24h or Decimal("0")

        if volume_24h >= self.TIER_1_VOLUME_THRESHOLD:
            return "tier_1"
        elif volume_24h >= self.TIER_2_VOLUME_THRESHOLD:
            return "tier_2"
        else:
            return "tier_3"

    def get_rebate_rate(self, market: Market) -> Decimal:
        """Get rebate rate for a market.

        Args:
            market: Market to get rebate rate for.

        Returns:
            Rebate rate as decimal (e.g., 0.0005 = 0.05% = 5 bps).
        """
        tier = self.classify_market_tier(market)
        return self.rebate_rates.get(tier, self.rebate_rates["default"])

    def calculate_rebate_value(
        self,
        order_size: Decimal,
        market: Market,
    ) -> Decimal:
        """Calculate expected rebate from a maker order.

        Args:
            order_size: Size of the maker order in USD.
            market: Market for the order.

        Returns:
            Expected rebate value in USD.
        """
        rebate_rate = self.get_rebate_rate(market)
        rebate_value = order_size * rebate_rate

        logger.debug(
            "rebate_calculated",
            market_id=market.id[:12] + "...",
            order_size=str(order_size),
            rebate_rate=str(rebate_rate),
            rebate_value=str(rebate_value),
        )

        return rebate_value

    def adjust_spread_for_rebates(
        self,
        base_spread_pct: float,
        expected_rebate_pct: float,
    ) -> float:
        """Tighten spread to account for rebates.

        Args:
            base_spread_pct: Base minimum spread percentage (e.g., 0.01 = 1%).
            expected_rebate_pct: Expected rebate percentage (e.g., 0.0005 = 0.05%).

        Returns:
            Adjusted minimum spread percentage.
        """
        # Use aggressiveness_factor to determine how much to tighten
        rebate_adjustment = expected_rebate_pct * float(self.aggressiveness_factor)

        # Tighten spread by rebate amount
        adjusted_spread = base_spread_pct - rebate_adjustment

        # Ensure minimum spread (don't go negative or too tight)
        min_spread = 0.001  # 0.1% minimum
        adjusted_spread = max(adjusted_spread, min_spread)

        logger.debug(
            "spread_adjusted_for_rebate",
            base_spread=base_spread_pct,
            rebate_pct=expected_rebate_pct,
            adjusted_spread=adjusted_spread,
            tightening=base_spread_pct - adjusted_spread,
        )

        return adjusted_spread

    def record_rebate_earned(
        self,
        market_id: str,
        rebate_amount: Decimal,
        tier: Optional[str] = None,
    ) -> None:
        """Record a rebate that was earned.

        Args:
            market_id: Market ID where rebate was earned.
            rebate_amount: Amount of rebate earned in USD.
            tier: Market tier (optional, for tracking).
        """
        self.total_rebates_earned += rebate_amount

        # Track by market
        if market_id not in self.rebates_by_market:
            self.rebates_by_market[market_id] = Decimal("0")
        self.rebates_by_market[market_id] += rebate_amount

        # Track by tier
        if tier:
            if tier not in self.rebates_by_tier:
                self.rebates_by_tier[tier] = Decimal("0")
            self.rebates_by_tier[tier] += rebate_amount

        self.last_updated = datetime.now(timezone.utc)

        logger.info(
            "rebate_earned",
            market_id=market_id[:12] + "...",
            amount=str(rebate_amount),
            tier=tier,
            total_rebates=str(self.total_rebates_earned),
        )

    def get_effective_spread_with_rebates(
        self,
        spread_pct: float,
        market: Market,
    ) -> float:
        """Calculate effective spread after accounting for rebates.

        Args:
            spread_pct: Current spread percentage.
            market: Market to calculate for.

        Returns:
            Effective spread (what it "feels like" after rebates).
        """
        rebate_pct = float(self.get_rebate_rate(market))
        effective_spread = spread_pct + rebate_pct
        return effective_spread

    def should_quote_tighter(
        self,
        current_spread_pct: float,
        competitor_spread_pct: float,
        market: Market,
    ) -> bool:
        """Determine if we should quote tighter than competitors.

        Args:
            current_spread_pct: Our current spread.
            competitor_spread_pct: Competitor's spread.
            market: Market being quoted.

        Returns:
            True if we should tighten to compete.
        """
        # Calculate our effective spread after rebates
        our_effective_spread = self.get_effective_spread_with_rebates(
            current_spread_pct, market
        )

        # We can profitably undercut if competitor's spread > our effective spread
        can_undercut = competitor_spread_pct > our_effective_spread

        if can_undercut:
            logger.info(
                "can_undercut_competitor",
                our_spread=current_spread_pct,
                our_effective=our_effective_spread,
                competitor=competitor_spread_pct,
                advantage=our_effective_spread - competitor_spread_pct,
            )

        return can_undercut

    def get_stats(self) -> dict:
        """Get rebate tracker statistics.

        Returns:
            Statistics dictionary.
        """
        return {
            "total_rebates_earned": str(self.total_rebates_earned),
            "markets_traded": len(self.rebates_by_market),
            "rebates_by_tier": {k: str(v) for k, v in self.rebates_by_tier.items()},
            "avg_rebate_per_market": (
                str(self.total_rebates_earned / len(self.rebates_by_market))
                if self.rebates_by_market
                else "0"
            ),
            "last_updated": self.last_updated.isoformat(),
            "rebate_rates": {k: str(v) for k, v in self.rebate_rates.items()},
            "aggressiveness_factor": str(self.aggressiveness_factor),
        }

    def update_rebate_rates(self, new_rates: dict[str, Decimal]) -> None:
        """Update rebate rates (e.g., from API or program changes).

        Args:
            new_rates: New rebate rates by tier.
        """
        self.rebate_rates.update(new_rates)
        logger.info("rebate_rates_updated", rates={k: str(v) for k, v in new_rates.items()})

    def get_potential_additional_alpha(
        self,
        base_alpha_pct: float,
        trading_volume_24h: Decimal,
    ) -> float:
        """Calculate potential additional alpha from rebates.

        Args:
            base_alpha_pct: Base alpha without rebates (e.g., 0.08 = 8%).
            trading_volume_24h: Expected daily trading volume.

        Returns:
            Additional alpha percentage from rebates.
        """
        # Estimate average rebate rate (weighted by tier distribution)
        # Assume 20% tier 1, 30% tier 2, 50% tier 3
        avg_rebate_rate = (
            float(self.rebate_rates["tier_1"]) * 0.2
            + float(self.rebate_rates["tier_2"]) * 0.3
            + float(self.rebate_rates["tier_3"]) * 0.5
        )

        # Calculate rebate alpha (rebate% * volume * turnover)
        # Assume 10x turnover per day (capital * 10 = daily volume)
        rebate_alpha_pct = avg_rebate_rate * 10  # 10x turnover

        logger.info(
            "potential_rebate_alpha",
            base_alpha=base_alpha_pct,
            rebate_alpha=rebate_alpha_pct,
            total_alpha=base_alpha_pct + rebate_alpha_pct,
            improvement_pct=((base_alpha_pct + rebate_alpha_pct) / base_alpha_pct - 1) * 100,
        )

        return rebate_alpha_pct
