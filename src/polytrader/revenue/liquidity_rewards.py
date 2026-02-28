"""
Liquidity Rewards System - Track and optimize for Polymarket liquidity reward programs.

Polymarket incentivizes market makers to provide liquidity through reward programs.
This system tracks eligibility, calculates expected rewards, and optimizes market selection.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market

logger = get_logger(__name__)


class LiquidityRewardTracker:
    """Track and optimize for Polymarket liquidity reward programs.
    
    Liquidity rewards provide additional revenue on top of spread capture and rebates,
    incentivizing consistent liquidity provision across markets.
    
    Typical reward structure:
    - Requires minimum liquidity share (e.g., 5% of market)
    - Paid out based on time-weighted liquidity provision
    - Varies by market and program
    """

    # Default reward parameters (can be updated from API/program announcements)
    MIN_LIQUIDITY_SHARE = Decimal("0.05")  # 5% of market minimum
    MIN_UPTIME_PCT = 0.90  # 90% uptime required
    REWARD_RATE_PER_HOUR = Decimal("0.0001")  # 0.01% per hour of liquidity provision

    def __init__(
        self,
        min_liquidity_share: Optional[Decimal] = None,
        min_uptime_pct: Optional[float] = None,
    ):
        """Initialize liquidity reward tracker.

        Args:
            min_liquidity_share: Minimum share of market liquidity required.
            min_uptime_pct: Minimum uptime percentage required.
        """
        self.min_liquidity_share = min_liquidity_share or self.MIN_LIQUIDITY_SHARE
        self.min_uptime_pct = min_uptime_pct or self.MIN_UPTIME_PCT

        # Active reward programs by market
        self.active_programs: dict[str, dict] = {}

        # Tracking
        self.total_rewards_earned = Decimal("0")
        self.rewards_by_market: dict[str, Decimal] = {}
        self.liquidity_provision_time: dict[str, timedelta] = {}
        self.last_updated = datetime.now(timezone.utc)

    def register_reward_program(
        self,
        market_id: str,
        reward_pool: Decimal,
        start_date: datetime,
        end_date: datetime,
        min_liquidity_share: Optional[Decimal] = None,
    ) -> None:
        """Register a new liquidity reward program.

        Args:
            market_id: Market ID with reward program.
            reward_pool: Total reward pool in USD.
            start_date: Program start date.
            end_date: Program end date.
            min_liquidity_share: Minimum liquidity share required (overrides default).
        """
        self.active_programs[market_id] = {
            "reward_pool": reward_pool,
            "start_date": start_date,
            "end_date": end_date,
            "min_liquidity_share": min_liquidity_share or self.min_liquidity_share,
            "registered_at": datetime.now(timezone.utc),
        }

        logger.info(
            "reward_program_registered",
            market_id=market_id[:12] + "...",
            reward_pool=str(reward_pool),
            duration_days=(end_date - start_date).days,
        )

    def has_active_program(self, market_id: str) -> bool:
        """Check if market has an active reward program.

        Args:
            market_id: Market ID to check.

        Returns:
            True if market has active program.
        """
        if market_id not in self.active_programs:
            return False

        program = self.active_programs[market_id]
        now = datetime.now(timezone.utc)

        return program["start_date"] <= now <= program["end_date"]

    def check_reward_eligibility(
        self,
        market_id: str,
        our_liquidity: Decimal,
        total_liquidity: Decimal,
        uptime_pct: float,
    ) -> tuple[bool, str]:
        """Check if eligible for rewards on a market.

        Args:
            market_id: Market ID.
            our_liquidity: Our liquidity provision in USD.
            total_liquidity: Total market liquidity in USD.
            uptime_pct: Our uptime percentage (0-1).

        Returns:
            Tuple of (is_eligible, reason).
        """
        # Check if program exists
        if not self.has_active_program(market_id):
            return False, "no_active_program"

        program = self.active_programs[market_id]

        # Check liquidity share requirement
        if total_liquidity > 0:
            our_share = our_liquidity / total_liquidity
        else:
            our_share = Decimal("0")

        min_share = program["min_liquidity_share"]

        if our_share < min_share:
            return False, f"insufficient_liquidity_share_{our_share:.2%}_<_{min_share:.2%}"

        # Check uptime requirement
        if uptime_pct < self.min_uptime_pct:
            return False, f"insufficient_uptime_{uptime_pct:.1%}_<_{self.min_uptime_pct:.1%}"

        # Eligible!
        return True, "eligible"

    def calculate_expected_rewards(
        self,
        market_id: str,
        our_liquidity: Decimal,
        total_liquidity: Decimal,
        duration_hours: int,
    ) -> Decimal:
        """Estimate expected rewards from liquidity provision.

        Args:
            market_id: Market ID.
            our_liquidity: Our liquidity provision in USD.
            total_liquidity: Total market liquidity in USD.
            duration_hours: Expected provision duration in hours.

        Returns:
            Expected reward value in USD.
        """
        if not self.has_active_program(market_id):
            return Decimal("0")

        program = self.active_programs[market_id]

        # Calculate our share of rewards
        if total_liquidity > 0:
            our_share = our_liquidity / total_liquidity
        else:
            return Decimal("0")

        # Estimate reward (simplified linear model)
        # Actual rewards depend on program specifics
        total_program_hours = (program["end_date"] - program["start_date"]).total_seconds() / 3600
        hourly_reward_pool = program["reward_pool"] / Decimal(str(total_program_hours))

        expected_rewards = hourly_reward_pool * our_share * Decimal(str(duration_hours))

        logger.debug(
            "expected_rewards_calculated",
            market_id=market_id[:12] + "...",
            our_liquidity=str(our_liquidity),
            our_share=f"{our_share:.2%}",
            duration_hours=duration_hours,
            expected_rewards=str(expected_rewards),
        )

        return expected_rewards

    def get_reward_roi(
        self,
        market_id: str,
        capital_deployed: Decimal,
        duration_hours: int,
    ) -> float:
        """Calculate ROI from liquidity rewards.

        Args:
            market_id: Market ID.
            capital_deployed: Capital deployed for liquidity.
            duration_hours: Duration of liquidity provision.

        Returns:
            ROI as percentage (e.g., 0.05 = 5%).
        """
        if capital_deployed == 0:
            return 0.0

        # Estimate expected rewards (assume we have 10% market share)
        estimated_total_liquidity = capital_deployed * Decimal("10")
        expected_rewards = self.calculate_expected_rewards(
            market_id,
            capital_deployed,
            estimated_total_liquidity,
            duration_hours,
        )

        roi = float(expected_rewards / capital_deployed)
        return roi

    def rank_markets_by_rewards(
        self,
        markets: list[Market],
        capital_per_market: Decimal,
        duration_hours: int = 24,
    ) -> list[tuple[str, float]]:
        """Rank markets by expected reward ROI.

        Args:
            markets: List of markets to rank.
            capital_per_market: Capital to deploy per market.
            duration_hours: Expected duration of provision.

        Returns:
            List of (market_id, roi) tuples, sorted by ROI descending.
        """
        market_rois = []

        for market in markets:
            if not self.has_active_program(market.id):
                continue

            roi = self.get_reward_roi(market.id, capital_per_market, duration_hours)
            market_rois.append((market.id, roi))

        # Sort by ROI descending
        market_rois.sort(key=lambda x: x[1], reverse=True)

        logger.info(
            "markets_ranked_by_rewards",
            total_markets=len(markets),
            reward_markets=len(market_rois),
            top_roi=f"{market_rois[0][1]:.2%}" if market_rois else "none",
        )

        return market_rois

    def record_reward_earned(
        self,
        market_id: str,
        reward_amount: Decimal,
        period_hours: float,
    ) -> None:
        """Record a reward that was earned.

        Args:
            market_id: Market ID where reward was earned.
            reward_amount: Amount of reward earned in USD.
            period_hours: Hours of liquidity provision.
        """
        self.total_rewards_earned += reward_amount

        # Track by market
        if market_id not in self.rewards_by_market:
            self.rewards_by_market[market_id] = Decimal("0")
        self.rewards_by_market[market_id] += reward_amount

        # Track liquidity provision time
        if market_id not in self.liquidity_provision_time:
            self.liquidity_provision_time[market_id] = timedelta(0)
        self.liquidity_provision_time[market_id] += timedelta(hours=period_hours)

        self.last_updated = datetime.now(timezone.utc)

        logger.info(
            "reward_earned",
            market_id=market_id[:12] + "...",
            amount=str(reward_amount),
            period_hours=period_hours,
            total_rewards=str(self.total_rewards_earned),
        )

    def get_potential_additional_alpha(
        self,
        base_alpha_pct: float,
        avg_capital_deployed: Decimal,
        active_markets: int,
    ) -> float:
        """Calculate potential additional alpha from liquidity rewards.

        Args:
            base_alpha_pct: Base alpha without rewards (e.g., 0.08 = 8%).
            avg_capital_deployed: Average capital deployed per market.
            active_markets: Number of active markets.

        Returns:
            Additional alpha percentage from rewards.
        """
        # Estimate reward alpha based on typical program parameters
        # Assume 50% of markets have reward programs
        markets_with_rewards = active_markets * 0.5

        # Assume average reward of 0.5% per month (6% APR)
        avg_monthly_reward_pct = 0.005

        # Calculate additional alpha
        reward_alpha_pct = avg_monthly_reward_pct * 12  # Annualized

        logger.info(
            "potential_reward_alpha",
            base_alpha=base_alpha_pct,
            reward_alpha=reward_alpha_pct,
            total_alpha=base_alpha_pct + reward_alpha_pct,
            improvement_pct=((base_alpha_pct + reward_alpha_pct) / base_alpha_pct - 1) * 100,
        )

        return reward_alpha_pct

    def get_stats(self) -> dict:
        """Get liquidity reward tracker statistics.

        Returns:
            Statistics dictionary.
        """
        return {
            "total_rewards_earned": str(self.total_rewards_earned),
            "active_programs": len(self.active_programs),
            "markets_provided_liquidity": len(self.rewards_by_market),
            "total_provision_hours": sum(
                td.total_seconds() / 3600 for td in self.liquidity_provision_time.values()
            ),
            "avg_reward_per_market": (
                str(self.total_rewards_earned / len(self.rewards_by_market))
                if self.rewards_by_market
                else "0"
            ),
            "last_updated": self.last_updated.isoformat(),
            "min_liquidity_share": str(self.min_liquidity_share),
            "min_uptime_pct": f"{self.min_uptime_pct:.1%}",
        }
