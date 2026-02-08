"""
Pre-trade compliance checks.

Validates market eligibility before placing orders:
- Resolution status (only trade on unresolved markets)
- Minimum liquidity requirements
- Time-to-close constraints
- Market quality filters
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.safety.config import SafetyConfig

logger = get_logger(__name__)


class ComplianceChecker:
    """Pre-trade compliance validation.

    Ensures trades only occur on eligible markets that meet quality standards.

    Example:
        checker = ComplianceChecker(SafetyConfig.production())

        allowed, reason = checker.check_market_eligibility(
            market=market,
            outcome_id="YES",
        )

        if not allowed:
            logger.warning(f"Market ineligible: {reason}")
            return
    """

    def __init__(self, config: SafetyConfig):
        """Initialize compliance checker.

        Args:
            config: Safety configuration with compliance thresholds.
        """
        self.config = config

    def check_market_eligibility(
        self,
        market: dict,
        outcome_id: str,
    ) -> tuple[bool, str]:
        """Check if market is eligible for trading.

        Args:
            market: Market data dictionary with keys:
                - id: str
                - status: str
                - end_date: Optional[datetime]
                - liquidity: float (USD)
                - volume_24h: float (USD)
                - outcomes: list[dict]
            outcome_id: Outcome ID for proposed trade.

        Returns:
            (eligible, reason) - True if eligible, False with reason if not.
        """
        # Check resolution status
        allowed, reason = self._check_resolution_status(market)
        if not allowed:
            return False, reason

        # Check end date / time to close
        allowed, reason = self._check_time_to_close(market)
        if not allowed:
            return False, reason

        # Check liquidity
        allowed, reason = self._check_liquidity(market)
        if not allowed:
            return False, reason

        # Check 24h volume
        allowed, reason = self._check_volume(market)
        if not allowed:
            return False, reason

        # Check outcome probability range
        allowed, reason = self._check_probability_range(market, outcome_id)
        if not allowed:
            return False, reason

        # Check spread (if orderbook available)
        allowed, reason = self._check_spread(market, outcome_id)
        if not allowed:
            return False, reason

        return True, "Market is eligible for trading"

    def _check_resolution_status(self, market: dict) -> tuple[bool, str]:
        """Check if market is unresolved and tradeable.

        Args:
            market: Market data.

        Returns:
            (allowed, reason)
        """
        status = market.get("status", "").lower()

        # Only trade on open/active markets
        if status not in ("open", "active"):
            return False, f"Market status is '{status}' (must be 'open' or 'active')"

        return True, ""

    def _check_time_to_close(self, market: dict) -> tuple[bool, str]:
        """Check if market has sufficient time before close.

        Args:
            market: Market data.

        Returns:
            (allowed, reason)
        """
        end_date = market.get("end_date")
        if end_date is None:
            # No end date means perpetual market (rare) - allow
            return True, ""

        # Ensure end_date is datetime
        if isinstance(end_date, str):
            try:
                end_date = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
            except (ValueError, AttributeError):
                logger.error(
                    "invalid_end_date_format",
                    market_id=market.get("id"),
                    end_date=end_date,
                )
                return False, "Invalid end_date format"

        now = datetime.now(timezone.utc)

        # Check if market already closed
        if end_date <= now:
            return False, f"Market already closed at {end_date.isoformat()}"

        # Check minimum time to close
        time_to_close_seconds = (end_date - now).total_seconds()
        if time_to_close_seconds < self.config.min_time_to_close_seconds:
            time_to_close_hours = time_to_close_seconds / 3600
            min_hours = self.config.min_time_to_close_hours
            return False, (
                f"Market closes in {time_to_close_hours:.1f} hours "
                f"(minimum: {min_hours:.1f} hours)"
            )

        return True, ""

    def _check_liquidity(self, market: dict) -> tuple[bool, str]:
        """Check if market has sufficient liquidity.

        Args:
            market: Market data.

        Returns:
            (allowed, reason)
        """
        liquidity = market.get("liquidity", 0.0)

        if liquidity < self.config.min_liquidity:
            return False, (
                f"Market liquidity ${liquidity:.2f} below minimum "
                f"${self.config.min_liquidity:.2f}"
            )

        return True, ""

    def _check_volume(self, market: dict) -> tuple[bool, str]:
        """Check if market has sufficient 24h volume.

        Args:
            market: Market data.

        Returns:
            (allowed, reason)
        """
        volume_24h = market.get("volume_24h", 0.0)

        if volume_24h < self.config.min_volume_24h:
            return False, (
                f"24h volume ${volume_24h:.2f} below minimum "
                f"${self.config.min_volume_24h:.2f}"
            )

        return True, ""

    def _check_probability_range(
        self,
        market: dict,
        outcome_id: str,
    ) -> tuple[bool, str]:
        """Check if outcome probability is in acceptable range.

        Args:
            market: Market data.
            outcome_id: Outcome ID.

        Returns:
            (allowed, reason)
        """
        # Find outcome
        outcomes = market.get("outcomes", [])
        outcome = None
        for o in outcomes:
            if o.get("id") == outcome_id:
                outcome = o
                break

        if outcome is None:
            return False, f"Outcome '{outcome_id}' not found in market"

        price = outcome.get("price")
        if price is None:
            return False, f"Outcome '{outcome_id}' has no price"

        # Check probability range
        if not (self.config.min_probability <= price <= self.config.max_probability):
            return False, (
                f"Outcome probability {price:.1%} outside allowed range "
                f"[{self.config.min_probability:.1%}, {self.config.max_probability:.1%}]"
            )

        return True, ""

    def _check_spread(
        self,
        market: dict,
        outcome_id: str,
    ) -> tuple[bool, str]:
        """Check if bid/ask spread is acceptable.

        Args:
            market: Market data.
            outcome_id: Outcome ID.

        Returns:
            (allowed, reason)
        """
        # Spread check requires orderbook data
        # If orderbook not available, skip this check (allow trade)
        outcomes = market.get("outcomes", [])
        outcome = None
        for o in outcomes:
            if o.get("id") == outcome_id:
                outcome = o
                break

        if outcome is None:
            return True, ""  # Already checked in probability range

        best_bid = outcome.get("best_bid")
        best_ask = outcome.get("best_ask")

        if best_bid is None or best_ask is None:
            # No orderbook data - skip spread check
            return True, ""

        # Calculate spread as percentage
        if best_bid > 0:
            spread_pct = (best_ask - best_bid) / best_bid
        else:
            spread_pct = 1.0  # Infinite spread if no bid

        if spread_pct > self.config.max_spread_pct:
            return False, (
                f"Spread {spread_pct:.1%} exceeds maximum {self.config.max_spread_pct:.1%} "
                f"(bid: {best_bid:.4f}, ask: {best_ask:.4f})"
            )

        return True, ""


# ============================================================================
# Global Instance
# ============================================================================

_compliance_checker: Optional[ComplianceChecker] = None


def get_compliance_checker(config: Optional[SafetyConfig] = None) -> ComplianceChecker:
    """Get global compliance checker instance.

    Args:
        config: Optional safety config (uses production config if not provided).

    Returns:
        ComplianceChecker singleton.
    """
    global _compliance_checker
    if _compliance_checker is None:
        if config is None:
            from polytrader.safety.config import SafetyConfig

            config = SafetyConfig.production()
        _compliance_checker = ComplianceChecker(config)
    return _compliance_checker
