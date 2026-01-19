"""
Liquidity tier analyzer service.

Provides analysis and insights about market liquidity tiers,
helping with market selection and risk assessment.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from polytrader.core.liquidity_tiers import (
    LiquidityTier,
    LiquidityTierConfig,
    get_liquidity_tier,
    get_tier_config,
)
from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market

logger = get_logger(__name__)


@dataclass
class LiquidityAnalysis:
    """Analysis of market liquidity characteristics."""
    
    market_id: str
    """Market ID."""
    
    tier: LiquidityTier
    """Liquidity tier classification."""
    
    liquidity: Decimal
    """Current liquidity."""
    
    volume_24h: Decimal
    """24-hour volume."""
    
    config: LiquidityTierConfig
    """Tier-specific configuration."""
    
    recommended_max_size: Optional[Decimal]
    """Recommended maximum position size.
    
    Based on liquidity tier and market depth.
    Generally 5-10% of available liquidity.
    """
    
    warnings: list[str]
    """Warnings about liquidity conditions."""
    
    @property
    def is_tradeable(self) -> bool:
        """Whether market is tradeable (not filtered)."""
        return self.tier != LiquidityTier.FILTER
    
    @property
    def requires_caution(self) -> bool:
        """Whether market requires cautious trading approach."""
        return self.tier in [LiquidityTier.LOW, LiquidityTier.MEDIUM]


@dataclass
class PortfolioLiquidityProfile:
    """Liquidity profile of a portfolio or market universe."""
    
    total_markets: int
    """Total number of markets analyzed."""
    
    tier_distribution: dict[LiquidityTier, int]
    """Number of markets per tier."""
    
    total_liquidity: Decimal
    """Total liquidity across all markets."""
    
    average_liquidity: Decimal
    """Average liquidity per market."""
    
    filtered_count: int
    """Number of markets filtered due to low liquidity."""
    
    @property
    def filter_rate(self) -> float:
        """Percentage of markets filtered."""
        if self.total_markets == 0:
            return 0.0
        return self.filtered_count / self.total_markets
    
    @property
    def high_liquidity_rate(self) -> float:
        """Percentage of markets with high liquidity."""
        if self.total_markets == 0:
            return 0.0
        high_count = self.tier_distribution.get(LiquidityTier.HIGH, 0)
        return high_count / self.total_markets


class LiquidityTierAnalyzer:
    """Service for analyzing market liquidity and providing tier-based recommendations."""
    
    def __init__(self):
        """Initialize liquidity tier analyzer."""
        self._analysis_cache: dict[str, LiquidityAnalysis] = {}
    
    def analyze_market(self, market: Market, cache: bool = True) -> LiquidityAnalysis:
        """Analyze liquidity characteristics of a market.
        
        Args:
            market: Market to analyze.
            cache: Whether to cache the result (default: True).
        
        Returns:
            LiquidityAnalysis with tier classification and recommendations.
        """
        # Check cache
        if cache and market.id in self._analysis_cache:
            return self._analysis_cache[market.id]
        
        # Determine tier
        tier = get_liquidity_tier(market)
        
        # Get config (or None if filtered)
        config = None
        if tier != LiquidityTier.FILTER:
            config = get_tier_config(tier)
        
        # Calculate recommended max size
        recommended_max_size = self._calculate_recommended_max_size(market, tier, config)
        
        # Generate warnings
        warnings = self._generate_warnings(market, tier)
        
        # Create analysis
        analysis = LiquidityAnalysis(
            market_id=market.id,
            tier=tier,
            liquidity=market.liquidity or Decimal("0"),
            volume_24h=market.volume_24h or Decimal("0"),
            config=config,
            recommended_max_size=recommended_max_size,
            warnings=warnings,
        )
        
        # Cache if requested
        if cache:
            self._analysis_cache[market.id] = analysis
        
        logger.debug(
            "market_liquidity_analyzed",
            market_id=market.id,
            tier=tier.value,
            liquidity=str(market.liquidity),
            recommended_max_size=str(recommended_max_size) if recommended_max_size else None,
        )
        
        return analysis
    
    def analyze_portfolio(self, markets: list[Market]) -> PortfolioLiquidityProfile:
        """Analyze liquidity profile of a portfolio or market universe.
        
        Args:
            markets: List of markets to analyze.
        
        Returns:
            Portfolio liquidity profile.
        """
        if not markets:
            return PortfolioLiquidityProfile(
                total_markets=0,
                tier_distribution={},
                total_liquidity=Decimal("0"),
                average_liquidity=Decimal("0"),
                filtered_count=0,
            )
        
        # Count by tier
        tier_counts: dict[LiquidityTier, int] = defaultdict(int)
        total_liquidity = Decimal("0")
        filtered_count = 0
        
        for market in markets:
            tier = get_liquidity_tier(market)
            tier_counts[tier] += 1
            
            if tier == LiquidityTier.FILTER:
                filtered_count += 1
            
            liquidity = market.liquidity or market.volume_24h or Decimal("0")
            total_liquidity += liquidity
        
        avg_liquidity = total_liquidity / len(markets) if markets else Decimal("0")
        
        profile = PortfolioLiquidityProfile(
            total_markets=len(markets),
            tier_distribution=dict(tier_counts),
            total_liquidity=total_liquidity,
            average_liquidity=avg_liquidity,
            filtered_count=filtered_count,
        )
        
        logger.info(
            "portfolio_liquidity_analyzed",
            total_markets=profile.total_markets,
            high_liquidity_rate=f"{profile.high_liquidity_rate:.1%}",
            filter_rate=f"{profile.filter_rate:.1%}",
            average_liquidity=str(avg_liquidity),
        )
        
        return profile
    
    def get_tradeable_markets(self, markets: list[Market]) -> list[Market]:
        """Filter out markets that are too illiquid to trade.
        
        Args:
            markets: List of markets to filter.
        
        Returns:
            List of markets that pass liquidity filter.
        """
        tradeable = []
        
        for market in markets:
            analysis = self.analyze_market(market)
            if analysis.is_tradeable:
                tradeable.append(market)
        
        logger.info(
            "markets_filtered_by_liquidity",
            input_count=len(markets),
            output_count=len(tradeable),
            filter_rate=f"{1.0 - len(tradeable)/len(markets):.1%}" if markets else "0.0%",
        )
        
        return tradeable
    
    def clear_cache(self):
        """Clear analysis cache."""
        self._analysis_cache.clear()
    
    def _calculate_recommended_max_size(
        self,
        market: Market,
        tier: LiquidityTier,
        config: Optional[LiquidityTierConfig],
    ) -> Optional[Decimal]:
        """Calculate recommended maximum position size.
        
        Based on liquidity tier and market depth.
        General rule: Position should be 5-10% of available liquidity.
        """
        if tier == LiquidityTier.FILTER:
            return Decimal("0")
        
        liquidity = market.liquidity or market.volume_24h or Decimal("0")
        
        if liquidity == 0:
            return Decimal("0")
        
        # Tier-specific sizing
        if tier == LiquidityTier.HIGH:
            # Can size up to 10% of liquidity
            recommended = liquidity * Decimal("0.10")
        elif tier == LiquidityTier.MEDIUM:
            # Conservative: 5% of liquidity
            recommended = liquidity * Decimal("0.05")
        elif tier == LiquidityTier.LOW:
            # Very conservative: 2% of liquidity, capped at config max
            recommended = liquidity * Decimal("0.02")
            if config and config.max_position_size:
                recommended = min(recommended, config.max_position_size)
        else:
            return Decimal("0")
        
        return recommended
    
    def _generate_warnings(self, market: Market, tier: LiquidityTier) -> list[str]:
        """Generate warnings about liquidity conditions."""
        warnings = []
        
        liquidity = market.liquidity or Decimal("0")
        volume_24h = market.volume_24h or Decimal("0")
        
        if tier == LiquidityTier.FILTER:
            warnings.append("Market too illiquid to trade (< $500)")
        
        elif tier == LiquidityTier.LOW:
            warnings.append("Low liquidity - use limit orders, small positions only")
            warnings.append("Requires 10%+ edge to justify execution costs")
        
        elif tier == LiquidityTier.MEDIUM:
            warnings.append("Medium liquidity - use limit orders, moderate positions")
        
        # Check for volume/liquidity mismatch
        if liquidity > 0 and volume_24h > 0:
            ratio = float(volume_24h / liquidity)
            if ratio < 0.1:
                warnings.append("Low volume relative to liquidity - market may be stale")
            elif ratio > 10.0:
                warnings.append("High volume relative to liquidity - high turnover, verify data")
        
        return warnings
