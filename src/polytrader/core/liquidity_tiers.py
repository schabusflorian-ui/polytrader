"""
Liquidity tier system for market classification.

Classifies markets by liquidity level and provides tier-specific
configuration for position sizing, execution strategy, and risk management.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Optional

from polytrader.core.models_polymarket import Market


class LiquidityTier(str, Enum):
    """Liquidity tier classification for markets.
    
    Markets are classified into tiers based on liquidity to enable
    tier-specific trading strategies and risk management.
    """
    
    HIGH = "high"
    """High liquidity markets ($50k+ volume).
    
    Characteristics:
    - Large volume and liquidity
    - Tight spreads
    - Can execute large positions quickly
    - Lower price impact
    
    Trading approach:
    - Full Kelly sizing (0.5x Kelly)
    - All strategies enabled
    - Market orders acceptable
    - Tight stop losses
    """
    
    MEDIUM = "medium"
    """Medium liquidity markets ($5k-$50k volume).
    
    Characteristics:
    - Moderate volume and liquidity
    - Reasonable spreads
    - Can execute medium positions
    - Some price impact
    
    Trading approach:
    - Reduced Kelly sizing (0.25x Kelly)
    - Conservative strategies only
    - Limit orders preferred
    - Wide stop losses or none
    """
    
    LOW = "low"
    """Low liquidity markets ($500-$5k volume).
    
    Characteristics:
    - Low volume and liquidity
    - Wide spreads
    - Small positions only
    - Significant price impact
    
    Trading approach:
    - Minimal sizing (max $500)
    - Opportunistic only (10%+ edge required)
    - Patient limit orders
    - No stop losses (hold to expiry)
    """
    
    FILTER = "filter"
    """Very low liquidity markets (< $500 volume).
    
    These markets are too illiquid to trade profitably.
    Filter out completely to avoid execution risk.
    """


@dataclass
class LiquidityTierConfig:
    """Configuration for a liquidity tier.
    
    Defines the rules and constraints for trading in a specific liquidity tier.
    """
    
    tier: LiquidityTier
    """The tier this config applies to."""
    
    kelly_multiplier: float
    """Multiplier for Kelly fraction (0.0 to 1.0).
    
    Applied to base Kelly calculation:
    - HIGH: 1.0 (full 0.5x Kelly)
    - MEDIUM: 0.5 (quarter Kelly)
    - LOW: 0.2 (minimal sizing)
    """
    
    min_edge_threshold: float
    """Minimum edge required to trade (as decimal, e.g., 0.05 = 5%).
    
    Higher thresholds for lower liquidity tiers to compensate for:
    - Wider spreads
    - Higher execution risk
    - Potential manipulation
    """
    
    max_position_size: Optional[Decimal]
    """Maximum position size regardless of Kelly calculation.
    
    Hard cap to prevent oversizing in illiquid markets.
    """
    
    allow_market_orders: bool
    """Whether market orders are acceptable.
    
    - HIGH: True (spreads are tight)
    - MEDIUM/LOW: False (use limit orders only)
    """
    
    use_stop_losses: bool
    """Whether to use stop losses.
    
    - HIGH/MEDIUM: True (can exit quickly)
    - LOW: False (hold to expiry due to illiquidity)
    """
    
    spread_penalty_factor: float
    """Factor to penalize wide spreads (0.0 to 1.0).
    
    Reduces position size based on spread width:
    penalty = 1.0 - (spread_cost * spread_penalty_factor)
    """


# Default tier configurations
DEFAULT_TIER_CONFIGS = {
    LiquidityTier.HIGH: LiquidityTierConfig(
        tier=LiquidityTier.HIGH,
        kelly_multiplier=1.0,  # Full half-Kelly
        min_edge_threshold=0.01,  # 1% minimum edge
        max_position_size=None,  # No hard cap (Kelly determines size)
        allow_market_orders=True,
        use_stop_losses=True,
        spread_penalty_factor=5.0,  # Penalize spreads > 5%
    ),
    LiquidityTier.MEDIUM: LiquidityTierConfig(
        tier=LiquidityTier.MEDIUM,
        kelly_multiplier=0.7,  # Raised from 0.5 for paper trading
        min_edge_threshold=0.02,  # 2% minimum edge (lowered from 3%)
        max_position_size=None,  # Kelly determines, but reduced by multiplier
        allow_market_orders=False,  # Limit orders only
        use_stop_losses=False,  # Wide stops or none
        spread_penalty_factor=2.0,  # Lowered from 3.0 for paper trading
    ),
    LiquidityTier.LOW: LiquidityTierConfig(
        tier=LiquidityTier.LOW,
        kelly_multiplier=0.4,  # Raised from 0.2 for paper trading
        min_edge_threshold=0.05,  # 5% minimum edge (lowered from 10%)
        max_position_size=None,  # Removed: Kelly max_bet_fraction + safety pct limits handle this
        allow_market_orders=False,  # Patient limit orders only
        use_stop_losses=False,  # Hold to expiry
        spread_penalty_factor=1.0,  # Very tolerant (expect wide spreads)
    ),
}


def get_liquidity_tier(market: Market) -> LiquidityTier:
    """Determine liquidity tier for a market.

    Classification based on 24-hour volume and liquidity:
    - HIGH: >= $50,000
    - MEDIUM: $5,000 - $50,000
    - LOW: $1 - $5,000  (TEMPORARILY LOWERED from $500)
    - FILTER: < $1      (TEMPORARILY LOWERED from $500)

    TEMPORARY: Aggressively lowered thresholds to allow trading while
    market data collection is being fixed. Markets with >$1 liquidity
    can trade with reduced Kelly sizing (0.2x, max $500 position).

    Args:
        market: Market to classify.

    Returns:
        Liquidity tier for the market.
    """
    # Use liquidity as primary metric (more stable than volume)
    liquidity = market.liquidity or Decimal("0")

    # Fallback to volume if liquidity not available
    if liquidity == 0:
        liquidity = market.volume_24h or Decimal("0")

    if liquidity >= 50000:
        return LiquidityTier.HIGH
    elif liquidity >= 5000:
        return LiquidityTier.MEDIUM
    elif liquidity >= 1:  # TEMPORARILY LOWERED from 500
        return LiquidityTier.LOW
    else:
        return LiquidityTier.FILTER


def get_tier_config(tier: LiquidityTier) -> LiquidityTierConfig:
    """Get configuration for a liquidity tier.
    
    Args:
        tier: Liquidity tier.
    
    Returns:
        Configuration for the tier.
    
    Raises:
        ValueError: If tier is FILTER (should be filtered out before config needed).
    """
    if tier == LiquidityTier.FILTER:
        raise ValueError("Cannot get config for FILTER tier - market should be filtered out")
    
    return DEFAULT_TIER_CONFIGS[tier]


def should_filter_market(market: Market) -> bool:
    """Check if market should be filtered out due to low liquidity.
    
    Args:
        market: Market to check.
    
    Returns:
        True if market should be filtered out, False otherwise.
    """
    tier = get_liquidity_tier(market)
    return tier == LiquidityTier.FILTER


def calculate_spread_cost(bid: float, ask: float) -> float:
    """Calculate spread cost as percentage of mid price.
    
    Args:
        bid: Best bid price.
        ask: Best ask price.
    
    Returns:
        Spread cost as decimal (e.g., 0.05 = 5%).
    """
    if bid <= 0 or ask <= 0:
        return 0.0
    
    mid_price = (bid + ask) / 2.0
    if mid_price == 0:
        return 0.0
    
    spread = ask - bid
    spread_cost = spread / mid_price
    
    return max(0.0, spread_cost)  # Ensure non-negative


def adjust_kelly_for_liquidity(
    kelly_fraction: float,
    market: Market,
    spread_cost: Optional[float] = None,
) -> tuple[float, LiquidityTier, list[str]]:
    """Adjust Kelly fraction based on market liquidity.
    
    Applies tier-specific adjustments:
    1. Kelly multiplier (tier-based)
    2. Spread penalty (if spread > threshold)
    
    Args:
        kelly_fraction: Base Kelly fraction (before adjustments).
        market: Market being analyzed.
        spread_cost: Optional spread cost (as decimal). If None, no spread penalty applied.
    
    Returns:
        Tuple of (adjusted_kelly, tier, warnings).
    """
    warnings = []
    
    # Get tier and config
    tier = get_liquidity_tier(market)
    
    if tier == LiquidityTier.FILTER:
        return 0.0, tier, ["Market filtered due to very low liquidity"]
    
    config = get_tier_config(tier)
    
    # Apply tier multiplier
    adjusted = kelly_fraction * config.kelly_multiplier
    
    if config.kelly_multiplier < 1.0:
        warnings.append(
            f"Kelly reduced {config.kelly_multiplier:.0%} due to {tier.value} liquidity tier"
        )
    
    # Apply spread penalty if provided
    if spread_cost is not None and spread_cost > 0:
        # Calculate penalty: reduces size if spread exceeds threshold
        # penalty = 1.0 - (spread_cost * penalty_factor)
        # If spread = 5% and penalty_factor = 5.0: penalty = 1.0 - 0.25 = 0.75
        spread_penalty = max(0.0, 1.0 - (spread_cost * config.spread_penalty_factor))
        
        if spread_penalty < 1.0:
            adjusted *= spread_penalty
            warnings.append(
                f"Kelly reduced {spread_penalty:.0%} due to {spread_cost:.1%} spread cost"
            )
    
    return adjusted, tier, warnings
