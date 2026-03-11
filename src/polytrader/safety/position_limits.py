"""
Position limits enforcement.

Prevents overexposure by enforcing:
- Per-market position limits (percentage of portfolio)
- Total portfolio exposure limits (percentage of portfolio)
- Category concentration limits
- Single position concentration limits

Instead of rejecting oversized orders, returns remaining capacity so callers
can cap order size to what's allowed. Only returns False when remaining
capacity is below min_order_size.
"""

from __future__ import annotations

from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.safety.config import SafetyConfig

logger = get_logger(__name__)


class PositionLimits:
    """Enforce position size limits.

    Returns remaining capacity so callers can cap orders instead of rejecting.
    """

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
    ) -> tuple[bool, float, str]:
        """Check if proposed position satisfies all limits.

        Returns remaining capacity so callers can cap order size instead of
        rejecting entirely. Only returns False when no viable order is possible
        (remaining capacity < min_order_size).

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
            (allowed, remaining_capacity, reason):
                - allowed: True if at least min_order_size capacity remains.
                - remaining_capacity: Maximum USD that can still be allocated
                  (minimum across all limit checks). 0.0 if no capacity.
                - reason: Explanation when not allowed, empty string otherwise.
        """
        # Collect remaining capacity from each limit check.
        # The effective capacity is the minimum across all checks.
        remaining = float("inf")

        # Per-market limit
        market_remaining, reason = self._check_market_limit(
            signal_market_id,
            signal_outcome_id,
            current_positions,
            portfolio_value,
        )
        if market_remaining < self.config.min_order_size:
            return False, 0.0, reason
        remaining = min(remaining, market_remaining)

        # Anti-martingale: block adding to losing positions
        loser_remaining, reason = self._check_add_to_loser(
            signal_market_id,
            current_positions,
        )
        if loser_remaining < self.config.min_order_size:
            return False, 0.0, reason
        remaining = min(remaining, loser_remaining)

        # Total exposure limit
        exposure_remaining, reason = self._check_total_exposure(
            current_positions,
            portfolio_value,
        )
        if exposure_remaining < self.config.min_order_size:
            return False, 0.0, reason
        remaining = min(remaining, exposure_remaining)

        # Category concentration limit
        category_remaining, reason = self._check_category_concentration(
            signal_market_id,
            current_positions,
            portfolio_value,
        )
        if category_remaining < self.config.min_order_size:
            return False, 0.0, reason
        remaining = min(remaining, category_remaining)

        # Single position concentration limit
        position_remaining, reason = self._check_position_concentration(
            portfolio_value,
        )
        if position_remaining < self.config.min_order_size:
            return False, 0.0, reason
        remaining = min(remaining, position_remaining)

        return True, remaining, ""

    def get_remaining_capacity(
        self,
        signal_market_id: str,
        current_positions: list[dict],
        portfolio_value: float,
    ) -> float:
        """Get remaining capacity for a market without a specific order in mind.

        Convenience method for pre-checks (e.g., before running Kelly).

        Args:
            signal_market_id: Market ID to check.
            current_positions: Current positions list.
            portfolio_value: Current portfolio equity.

        Returns:
            Remaining capacity in USD. 0.0 if market is full.
        """
        allowed, remaining, _ = self.check(
            signal_market_id=signal_market_id,
            signal_outcome_id="",  # Not used for capacity check
            proposed_position_size=0.0,  # Not used for capacity calculation
            current_positions=current_positions,
            portfolio_value=portfolio_value,
        )
        return remaining if allowed else 0.0

    def _effective_market_limit(self, portfolio_value: float) -> float:
        """Compute effective per-market limit from percentage + ceiling.

        Args:
            portfolio_value: Current portfolio equity.

        Returns:
            Effective per-market limit in USD.
        """
        pct_limit = portfolio_value * self.config.max_position_size_pct
        return min(pct_limit, self.config.max_position_size_ceiling)

    def _effective_total_exposure_limit(self, portfolio_value: float) -> float:
        """Compute effective total exposure limit from percentage.

        Args:
            portfolio_value: Current portfolio equity.

        Returns:
            Effective total exposure limit in USD.
        """
        return portfolio_value * self.config.max_total_exposure_pct

    def _check_market_limit(
        self,
        signal_market_id: str,
        signal_outcome_id: str,
        current_positions: list[dict],
        portfolio_value: float,
    ) -> tuple[float, str]:
        """Check per-market position limit.

        Args:
            signal_market_id: Market ID for proposed trade.
            signal_outcome_id: Outcome ID for proposed trade.
            current_positions: List of current positions.
            portfolio_value: Current portfolio equity.

        Returns:
            (remaining_capacity, reason) - remaining USD capacity for this market.
        """
        effective_limit = self._effective_market_limit(portfolio_value)

        market_exposure = sum(
            pos["value"]
            for pos in current_positions
            if pos["market_id"] == signal_market_id
        )

        remaining = max(0.0, effective_limit - market_exposure)

        if remaining < self.config.min_order_size:
            return 0.0, (
                f"Market {signal_market_id} at capacity: "
                f"${market_exposure:.2f} / ${effective_limit:.2f} "
                f"({self.config.max_position_size_pct:.0%} of ${portfolio_value:.0f})"
            )

        return remaining, ""

    def _check_total_exposure(
        self,
        current_positions: list[dict],
        portfolio_value: float,
    ) -> tuple[float, str]:
        """Check total portfolio exposure limit.

        Args:
            current_positions: List of current positions.
            portfolio_value: Current portfolio equity.

        Returns:
            (remaining_capacity, reason) - remaining total exposure capacity.
        """
        effective_limit = self._effective_total_exposure_limit(portfolio_value)
        total_exposure = sum(pos["value"] for pos in current_positions)
        remaining = max(0.0, effective_limit - total_exposure)

        if remaining < self.config.min_order_size:
            return 0.0, (
                f"Total exposure at capacity: "
                f"${total_exposure:.2f} / ${effective_limit:.2f} "
                f"({self.config.max_total_exposure_pct:.0%} of ${portfolio_value:.0f})"
            )

        return remaining, ""

    def _check_category_concentration(
        self,
        signal_market_id: str,
        current_positions: list[dict],
        portfolio_value: float,
    ) -> tuple[float, str]:
        """Check category concentration limit.

        Args:
            signal_market_id: Market ID for proposed trade.
            current_positions: List of current positions.
            portfolio_value: Current portfolio value (USD).

        Returns:
            (remaining_capacity, reason)
        """
        if portfolio_value <= 0:
            return float("inf"), ""

        # Find category for this market
        market_category = None
        for pos in current_positions:
            if pos["market_id"] == signal_market_id:
                market_category = pos.get("category")
                break

        if not market_category:
            return float("inf"), ""  # Category unknown — no limit

        category_exposure = sum(
            pos["value"]
            for pos in current_positions
            if pos.get("category") == market_category
        )

        max_category_exposure = portfolio_value * self.config.max_category_exposure_pct
        remaining = max(0.0, max_category_exposure - category_exposure)

        if remaining < self.config.min_order_size:
            return 0.0, (
                f"Category {market_category} at capacity: "
                f"${category_exposure:.2f} / ${max_category_exposure:.2f} "
                f"({self.config.max_category_exposure_pct:.0%} of portfolio)"
            )

        return remaining, ""

    def _check_position_concentration(
        self,
        portfolio_value: float,
    ) -> tuple[float, str]:
        """Check single position concentration limit.

        Args:
            portfolio_value: Current portfolio value (USD).

        Returns:
            (remaining_capacity, reason) - max size for any single position.
        """
        if portfolio_value <= 0:
            return float("inf"), ""

        max_position = portfolio_value * self.config.max_single_position_pct
        if max_position < self.config.min_order_size:
            return 0.0, (
                f"Portfolio too small for min order: "
                f"${max_position:.2f} max position < ${self.config.min_order_size:.2f} min"
            )

        return max_position, ""

    def _check_add_to_loser(
        self,
        signal_market_id: str,
        current_positions: list[dict],
    ) -> tuple[float, str]:
        """Anti-martingale: block adding to positions with large unrealized losses.

        Prevents the dangerous behavior of averaging down on losers. This is the
        targeted replacement for portfolio-level cost-basis exposure (which caused
        equity death spirals by locking the entire portfolio).

        Args:
            signal_market_id: Market ID for proposed trade.
            current_positions: List of current positions with optional keys:
                - entry_price: float (original entry price)
                - current_price: float (current mark-to-market price)

        Returns:
            (remaining_capacity, reason) - inf if no existing position or position
            is within loss threshold, 0.0 if position is a loser beyond threshold.
        """
        threshold = self.config.max_add_to_loser_pnl_pct

        for pos in current_positions:
            if pos["market_id"] != signal_market_id:
                continue

            entry = pos.get("entry_price")
            current = pos.get("current_price")
            if entry is None or current is None or entry <= 0:
                continue

            pnl_pct = (current - entry) / entry

            if pnl_pct < threshold:
                return 0.0, (
                    f"Anti-martingale: {signal_market_id} position down "
                    f"{pnl_pct:.1%} (threshold {threshold:.0%}), "
                    f"blocking additional exposure"
                )

        return float("inf"), ""
