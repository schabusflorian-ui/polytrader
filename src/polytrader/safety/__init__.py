"""
Safety controls and compliance checks for live trading.

This module provides critical safety mechanisms to prevent catastrophic losses:
- Kill switch: Emergency stop for all trading
- Position limits: Prevent overexposure
- Circuit breaker: Halt trading on excessive drawdown
- Order rate limiting: Prevent runaway orders
- Compliance checks: Validate market eligibility

Example:
    from polytrader.safety import get_safety_controls

    safety = get_safety_controls()

    # Check before placing order
    allowed, reason = safety.check_pre_trade_safety(
        signal=signal,
        current_positions=positions,
        portfolio_value=portfolio_value,
    )

    if not allowed:
        logger.warning(f"Trade rejected: {reason}")
        return

    # Place order...
"""

from polytrader.safety.config import SafetyConfig
from polytrader.safety.safety_controls import SafetyControls, get_safety_controls

__all__ = [
    "SafetyConfig",
    "SafetyControls",
    "get_safety_controls",
]
