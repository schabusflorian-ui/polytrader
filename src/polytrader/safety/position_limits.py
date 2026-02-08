"""
Position limits enforcement.

Prevents overexposure by enforcing:
- Per-market position limits
- Total portfolio exposure limits
- Category concentration limits
- Single position concentration limits
"""

from __future__ import annotations

from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.safety.config import SafetyConfig

logger = get_logger(__name__)


class PositionLimits:
    """Enforce position size limits."""

    def __init__(self, config: SafetyConfig):
        """Initialize position limits.

        Args:
            config: Safety configuration.
        """
        self.config = config

    def check(
        self,
        signal_market_id: str,
        signal_outcome_id: str,
        proposed_position_size: float,
        current_positions: list[dict],
        portfolio_value: float,
    ) -> tuple[bool, str]:
        """Check if proposed position satisfies all limits.

        Args:
            signal_market_id: Market ID for proposed trade.
            signal_outcome_id: Outcome ID for proposed trade.
            proposed_position_size: Proposed position size (USD).
            current_positions: List of current positions with keys:
                - market_id: str
                - outcome_id: str
                - value: float (USD)
                - category: Optional[str]
            portfolio_value: Current portfolio value (USD).

        Returns:
            (allowed, reason) - True if within limits, False with reason if not.
        """
        # Check per-market limit
        allowed, reason = self._check_market_limit(
            signal_market_id,
            signal_outcome_id,
            proposed_position_size,
            current_positions,
        )
        if not allowed:
            return False, reason

        # Check total exposure limit
        allowed, reason = self._check_total_exposure(
            proposed_position_size,
            current_positions,
        )
        if not allowed:
            return False, reason

        # Check category concentration limit
        allowed, reason = self._check_category_concentration(
            signal_market_id,
            proposed_position_size,
            current_positions,
            portfolio_value,
        )
        if not allowed:
            return False, reason

        # Check single position concentration limit
        allowed, reason = self._check_position_concentration(
            proposed_position_size,
            portfolio_value,
        )
        if not allowed:
            return False, reason

        return True, "All position limits satisfied"

    def _check_market_limit(
        self,
        signal_market_id: str,
        signal_outcome_id: str,
        proposed_position_size: float,
        current_positions: list[dict],
    ) -> tuple[bool, str]:
        """Check per-market position limit.

        Args:
            signal_market_id: Market ID for proposed trade.
            signal_outcome_id: Outcome ID for proposed trade.
            proposed_position_size: Proposed position size (USD).
            current_positions: List of current positions.

        Returns:
            (allowed, reason)
        """
        # Calculate current exposure in this market
        market_exposure = sum(
            pos["value"]
            for pos in current_positions
            if pos["market_id"] == signal_market_id
        )

        # Add proposed position
        total_market_exposure = market_exposure + proposed_position_size

        if total_market_exposure > self.config.max_position_size_per_market:
            return False, (
                f"Market position limit exceeded: ${total_market_exposure:.2f} > "
                f"${self.config.max_position_size_per_market:.2f} "
                f"(current: ${market_exposure:.2f}, proposed: ${proposed_position_size:.2f})"
            )

        return True, ""

    def _check_total_exposure(
        self,
        proposed_position_size: float,
        current_positions: list[dict],
    ) -> tuple[bool, str]:
        """Check total portfolio exposure limit.

        Args:
            proposed_position_size: Proposed position size (USD).
            current_positions: List of current positions.

        Returns:
            (allowed, reason)
        """
        # Calculate current total exposure
        total_exposure = sum(pos["value"] for pos in current_positions)

        # Add proposed position
        new_total_exposure = total_exposure + proposed_position_size

        if new_total_exposure > self.config.max_total_exposure:
            return False, (
                f"Total exposure limit exceeded: ${new_total_exposure:.2f} > "
                f"${self.config.max_total_exposure:.2f} "
                f"(current: ${total_exposure:.2f}, proposed: ${proposed_position_size:.2f})"
            )

        return True, ""

    def _check_category_concentration(
        self,
        signal_market_id: str,
        proposed_position_size: float,
        current_positions: list[dict],
        portfolio_value: float,
    ) -> tuple[bool, str]:
        """Check category concentration limit.

        Args:
            signal_market_id: Market ID for proposed trade.
            proposed_position_size: Proposed position size (USD).
            current_positions: List of current positions.
            portfolio_value: Current portfolio value (USD).

        Returns:
            (allowed, reason)
        """
        if portfolio_value <= 0:
            return True, ""  # No restriction if no portfolio value

        # Find category for this market
        # (Assumes current_positions includes category for each position)
        market_category = None
        for pos in current_positions:
            if pos["market_id"] == signal_market_id:
                market_category = pos.get("category")
                break

        if not market_category:
            # Category unknown - allow (conservative: could reject instead)
            return True, ""

        # Calculate current category exposure
        category_exposure = sum(
            pos["value"]
            for pos in current_positions
            if pos.get("category") == market_category
        )

        # Add proposed position
        new_category_exposure = category_exposure + proposed_position_size

        # Check against percentage limit
        max_category_exposure = portfolio_value * self.config.max_category_exposure_pct
        if new_category_exposure > max_category_exposure:
            return False, (
                f"Category concentration limit exceeded for {market_category}: "
                f"${new_category_exposure:.2f} > ${max_category_exposure:.2f} "
                f"({self.config.max_category_exposure_pct:.1%} of portfolio) "
                f"(current: ${category_exposure:.2f}, proposed: ${proposed_position_size:.2f})"
            )

        return True, ""

    def _check_position_concentration(
        self,
        proposed_position_size: float,
        portfolio_value: float,
    ) -> tuple[bool, str]:
        """Check single position concentration limit.

        Args:
            proposed_position_size: Proposed position size (USD).
            portfolio_value: Current portfolio value (USD).

        Returns:
            (allowed, reason)
        """
        if portfolio_value <= 0:
            return True, ""  # No restriction if no portfolio value

        # Check if single position exceeds percentage limit
        position_pct = proposed_position_size / portfolio_value
        if position_pct > self.config.max_single_position_pct:
            max_position_size = portfolio_value * self.config.max_single_position_pct
            return False, (
                f"Single position concentration limit exceeded: "
                f"${proposed_position_size:.2f} is {position_pct:.1%} of portfolio "
                f"(max: {self.config.max_single_position_pct:.1%} = ${max_position_size:.2f})"
            )

        return True, ""
