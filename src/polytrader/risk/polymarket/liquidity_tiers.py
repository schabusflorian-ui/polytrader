"""
Backward compatibility wrapper for liquidity tier system in Kelly engine.

The Kelly engine was built with liquidity tier support but using a different API.
This module provides a compatibility layer.
"""

from decimal import Decimal
from typing import Optional

from polytrader.core.liquidity_tiers import (
    LiquidityTier,
    get_liquidity_tier,
    get_tier_config,
)
from polytrader.core.models_polymarket import Market


class LiquidityTierClassifier:
    """Compatibility wrapper for Kelly engine's liquidity tier integration.
    
    Provides the same API that Kelly engine expects, but uses the new
    liquidity tier system under the hood.
    """
    
    def __init__(self, config=None):
        """Initialize classifier (config ignored for backward compatibility)."""
        pass
    
    def classify_market(self, market: Market) -> LiquidityTier:
        """Classify market into liquidity tier.
        
        Args:
            market: Market to classify.
        
        Returns:
            Liquidity tier.
        """
        return get_liquidity_tier(market)
    
    def adjust_kelly_for_liquidity(
        self,
        base_kelly_fraction: float,
        tier: LiquidityTier,
        market_liquidity: Optional[Decimal],
        spread_cost: float,
    ) -> tuple[float, list[str]]:
        """Adjust Kelly fraction based on liquidity tier.
        
        Args:
            base_kelly_fraction: Base Kelly fraction before adjustment.
            tier: Liquidity tier.
            market_liquidity: Market liquidity (ignored, tier already has this info).
            spread_cost: Spread cost as decimal (e.g., 0.05 = 5%).
        
        Returns:
            Tuple of (adjusted_kelly, warnings).
        """
        if tier == LiquidityTier.FILTER:
            return 0.0, ["Market filtered due to very low liquidity (< $500)"]
        
        config = get_tier_config(tier)
        warnings = []
        
        # Apply tier multiplier
        adjusted = base_kelly_fraction * config.kelly_multiplier
        
        if config.kelly_multiplier < 1.0:
            warnings.append(
                f"Kelly reduced {config.kelly_multiplier:.0%} due to {tier.value} liquidity tier"
            )
        
        # Apply spread penalty
        if spread_cost > 0:
            spread_penalty = max(0.0, 1.0 - (spread_cost * config.spread_penalty_factor))
            
            if spread_penalty < 1.0:
                adjusted *= spread_penalty
                warnings.append(
                    f"Kelly reduced {spread_penalty:.0%} due to {spread_cost:.1%} spread cost"
                )
        
        return adjusted, warnings
    
    def get_max_position_size(
        self,
        tier: LiquidityTier,
        market_liquidity: Optional[Decimal],
    ) -> Decimal:
        """Get maximum position size for a tier.
        
        Args:
            tier: Liquidity tier.
            market_liquidity: Market liquidity.
        
        Returns:
            Maximum position size.
        """
        if tier == LiquidityTier.FILTER:
            return Decimal("0")
        
        config = get_tier_config(tier)
        
        # If tier has hard cap, use it
        if config.max_position_size:
            return config.max_position_size
        
        # Otherwise calculate based on liquidity
        if not market_liquidity or market_liquidity == 0:
            return Decimal("0")
        
        # Tier-specific sizing
        if tier == LiquidityTier.HIGH:
            return market_liquidity * Decimal("0.10")  # 10% of liquidity
        elif tier == LiquidityTier.MEDIUM:
            return market_liquidity * Decimal("0.05")  # 5% of liquidity
        elif tier == LiquidityTier.LOW:
            # 2% of liquidity, capped at config max
            recommended = market_liquidity * Decimal("0.02")
            if config.max_position_size:
                return min(recommended, config.max_position_size)
            return recommended
        
        return Decimal("0")


class LiquidityTierConfig:
    """Empty config class for backward compatibility."""
    pass
