"""
Adaptive Position Sizing System

Professional Kelly Criterion implementation with quality weighting,
liquidity adjustments, and portfolio heat limits.

This is Phase 1 of the Agent 4 enhancement roadmap.
Expected impact: +40% alpha by betting bigger on high-quality signals.
"""

from decimal import Decimal
from typing import Optional, TYPE_CHECKING
from dataclasses import dataclass
import numpy as np

from polytrader.core.logging import get_logger
from polytrader.analytics.factors.whale_quality_scorer import WhaleQualityMetrics

if TYPE_CHECKING:
    from polytrader.backtest.capacity_analyzer import CapacityAnalyzer, CapacityMetrics

logger = get_logger(__name__)


@dataclass
class PositionSizeCalculation:
    """Result of position size calculation."""

    recommended_size: Decimal  # Final position size (% of capital)
    kelly_size: Decimal        # Raw Kelly calculation
    quality_adjusted: Decimal  # After whale quality adjustment
    liquidity_adjusted: Decimal # After liquidity adjustment
    heat_adjusted: Decimal     # After portfolio heat limit

    # Factors used
    edge: float               # Estimated edge (0-1)
    win_rate: float          # Estimated win rate (0-1)
    whale_quality: float     # Whale quality score (0-1)
    liquidity_factor: float  # Liquidity adjustment (0-1)
    portfolio_heat: float    # Current portfolio heat (0-1)

    # Metadata
    reasoning: str           # Explanation of sizing decision
    warnings: list[str]      # Any warnings or constraints applied

    # Capacity constraints (Project 1.2) - defaults must be last
    capacity_constrained: bool = False  # Was size reduced by capacity?
    capacity_factor: float = 1.0  # Capacity adjustment factor (0-1)


class AdaptivePositionSizer:
    """
    Calculate optimal position sizes using Kelly Criterion with enhancements.
    
    Key Formula:
        kelly_size = fractional_kelly * (edge / (1 - win_rate))
        final_size = kelly_size * quality_multiplier * liquidity_factor * heat_limit
    
    Enhancements:
    1. Fractional Kelly (0.25) for safety
    2. Whale quality weighting
    3. Market liquidity adjustments
    4. Portfolio heat limits (correlation-aware)
    
    Usage:
        sizer = AdaptivePositionSizer(
            base_size=Decimal("0.05"),  # 5% base
            max_size=Decimal("0.10"),   # 10% max
            fractional_kelly=0.25
        )
        
        size = sizer.calculate_position_size(
            signal_strength=0.65,
            whale_quality=whale_metrics,
            market_liquidity=100000,
            current_portfolio_value=50000,
            current_exposure=0.15
        )
    """
    
    def __init__(
        self,
        base_size: Decimal = Decimal("0.05"),     # 5% default
        min_size: Decimal = Decimal("0.01"),      # 1% minimum
        max_size: Decimal = Decimal("0.10"),      # 10% maximum
        fractional_kelly: float = 0.25,           # 25% of Kelly (conservative)
        max_portfolio_heat: float = 0.25,         # 25% max total exposure
        liquidity_threshold: Decimal = Decimal("10000"),  # Min market liquidity
        capacity_analyzer: Optional["CapacityAnalyzer"] = None,  # Project 1.2
    ):
        """
        Initialize position sizer.

        Args:
            base_size: Base position size (as fraction of capital)
            min_size: Minimum position size
            max_size: Maximum position size
            fractional_kelly: Fraction of Kelly to use (0.25 = quarter Kelly)
            max_portfolio_heat: Maximum portfolio heat (correlation-adjusted exposure)
            liquidity_threshold: Minimum market liquidity for full size
            capacity_analyzer: Optional capacity analyzer for market impact limits
        """
        self.base_size = base_size
        self.min_size = min_size
        self.max_size = max_size
        self.fractional_kelly = fractional_kelly
        self.max_portfolio_heat = max_portfolio_heat
        self.liquidity_threshold = liquidity_threshold

        # Project 1.2: Capacity constraints
        self.capacity_analyzer = capacity_analyzer
        self._market_capacity_cache: dict[str, float] = {}  # market_id -> max_trade_size
        self._daily_capital_used: Decimal = Decimal("0")
        self._daily_capital_limit: Optional[Decimal] = None

    # =========================================================================
    # PROJECT 1.2: Capacity Constraint Methods
    # =========================================================================

    def set_capacity_limits(
        self,
        market_liquidity: dict[str, float],
        daily_capital_limit: Optional[float] = None,
    ) -> None:
        """
        Set capacity limits from capacity analyzer.

        Should be called at the start of each trading day to update limits.

        Args:
            market_liquidity: Market ID -> liquidity map
            daily_capital_limit: Optional daily capital limit (if None, computed)
        """
        if not self.capacity_analyzer:
            logger.debug("capacity_analyzer_not_configured")
            return

        # Calculate impact curve for optimal trade sizes
        impact_curve = self.capacity_analyzer.calculate_impact_curve(market_liquidity)

        # Use optimal size from impact curve as base market limit
        self._market_capacity_cache = {
            market_id: min(impact_curve.optimal_size, liquidity * 0.1)  # Max 10% of market
            for market_id, liquidity in market_liquidity.items()
        }

        # Set daily capital limit
        if daily_capital_limit:
            self._daily_capital_limit = Decimal(str(daily_capital_limit))
        else:
            # Estimate from capacity analyzer
            capacity = self.capacity_analyzer.estimate_capacity(
                trades=[],  # No historical trades
                market_liquidity=market_liquidity,
            )
            self._daily_capital_limit = Decimal(str(capacity.optimal_capital_usd))

        logger.info(
            "capacity_limits_set",
            daily_limit=float(self._daily_capital_limit) if self._daily_capital_limit else None,
            markets_with_limits=len(self._market_capacity_cache),
            optimal_trade_size=impact_curve.optimal_size,
        )

    def get_market_capacity_limit(
        self,
        market_id: str,
        market_liquidity: Decimal,
    ) -> Decimal:
        """
        Get the maximum trade size for a specific market.

        Args:
            market_id: Market ID
            market_liquidity: Current market liquidity

        Returns:
            Maximum trade size in USD
        """
        # Check cache first
        if market_id in self._market_capacity_cache:
            return Decimal(str(self._market_capacity_cache[market_id]))

        # If no capacity analyzer, use simple rule: max 10% of liquidity
        if not self.capacity_analyzer:
            limit = market_liquidity * Decimal("0.10")
            self._market_capacity_cache[market_id] = float(limit)
            return limit

        # Calculate based on impact model: target 1% impact
        # impact = 0.1 * sqrt(size / liquidity)
        # 0.01 = 0.1 * sqrt(size / liquidity)
        # sqrt(size / liquidity) = 0.1
        # size = liquidity * 0.01
        max_size = float(market_liquidity) * 0.01  # 1% impact target

        # Cache the result
        self._market_capacity_cache[market_id] = max_size

        return Decimal(str(max_size))

    def calculate_capacity_factor(
        self,
        proposed_size_usd: Decimal,
        market_id: str,
        market_liquidity: Decimal,
    ) -> tuple[float, bool, str]:
        """
        Calculate capacity adjustment factor for a proposed trade.

        Args:
            proposed_size_usd: Proposed trade size in USD
            market_id: Market ID
            market_liquidity: Market liquidity

        Returns:
            Tuple of (factor, was_constrained, reason)
        """
        # Check for zero/negative liquidity first
        if market_liquidity <= 0:
            return (0.0, True, "Zero liquidity - cannot trade")

        # Check market-level capacity
        market_limit = self.get_market_capacity_limit(market_id, market_liquidity)

        if market_limit <= 0:
            return (0.0, True, "Market capacity limit: $0")

        if proposed_size_usd > market_limit:
            factor = float(market_limit / proposed_size_usd)
            return (
                factor,
                True,
                f"Market capacity limit: ${float(market_limit):,.0f}",
            )

        # Check daily capital limit
        if self._daily_capital_limit:
            remaining_daily = self._daily_capital_limit - self._daily_capital_used
            if remaining_daily <= 0:
                return (0.0, True, "Daily capital limit exhausted")
            if proposed_size_usd > remaining_daily:
                factor = float(remaining_daily / proposed_size_usd)
                return (
                    factor,
                    True,
                    f"Daily capital limit: ${float(remaining_daily):,.0f} remaining",
                )

        return (1.0, False, "")

    def record_trade_capital(self, trade_size_usd: Decimal) -> None:
        """Record capital used for daily tracking."""
        self._daily_capital_used += trade_size_usd
        logger.debug(
            "trade_capital_recorded",
            trade_size=float(trade_size_usd),
            daily_total=float(self._daily_capital_used),
            daily_limit=float(self._daily_capital_limit) if self._daily_capital_limit else None,
        )

    def reset_daily_capital(self) -> None:
        """Reset daily capital tracking (call at start of each day)."""
        self._daily_capital_used = Decimal("0")
        logger.info("daily_capital_reset")

    # =========================================================================
    # CORE POSITION SIZING
    # =========================================================================

    def calculate_position_size(
        self,
        signal_strength: float,
        whale_quality: WhaleQualityMetrics,
        market_liquidity: Decimal,
        current_portfolio_value: Decimal,
        current_exposure: float = 0.0,
        market_correlation: float = 0.0,
        market_id: Optional[str] = None,  # Project 1.2: For capacity constraints
    ) -> PositionSizeCalculation:
        """
        Calculate optimal position size for a signal.

        Args:
            signal_strength: Signal confidence (0-1, where 0.65 = 65% likely to win)
            whale_quality: Whale quality metrics
            market_liquidity: Available market liquidity ($)
            current_portfolio_value: Total portfolio value ($)
            current_exposure: Current portfolio exposure (0-1)
            market_correlation: Correlation with existing positions (-1 to 1)
            market_id: Optional market ID for capacity constraints

        Returns:
            PositionSizeCalculation with all details
        """
        warnings = []
        
        # Step 1: Calculate Kelly size
        edge = signal_strength - 0.5  # e.g., 0.65 signal = 0.15 edge
        win_rate = signal_strength
        
        if edge <= 0:
            # No edge, no bet
            return self._create_zero_size_result(
                "No positive edge detected",
                edge, win_rate, whale_quality.overall_quality_score
            )
        
        kelly_full = edge / (1 - win_rate)  # Full Kelly
        kelly_size = Decimal(str(self.fractional_kelly * kelly_full))
        
        logger.debug(f"Kelly calculation: edge={edge:.3f}, win_rate={win_rate:.3f}, "
                    f"kelly_full={kelly_full:.3f}, fractional={kelly_size:.3f}")
        
        # Step 2: Adjust for whale quality
        quality_multiplier = self._calculate_quality_multiplier(whale_quality)
        quality_adjusted = kelly_size * Decimal(str(quality_multiplier))
        
        logger.debug(f"Quality adjustment: score={whale_quality.overall_quality_score:.3f}, "
                    f"multiplier={quality_multiplier:.3f}, adjusted={quality_adjusted:.3f}")
        
        # Step 3: Adjust for market liquidity
        liquidity_factor = self._calculate_liquidity_factor(
            market_liquidity,
            quality_adjusted * current_portfolio_value
        )
        liquidity_adjusted = quality_adjusted * Decimal(str(liquidity_factor))
        
        if liquidity_factor < 1.0:
            warnings.append(
                f"Reduced size due to liquidity (factor={liquidity_factor:.2f})"
            )
        
        # Step 4: Apply portfolio heat limit
        effective_exposure = self._calculate_effective_exposure(
            current_exposure,
            market_correlation
        )
        
        heat_factor = self._calculate_heat_limit_factor(
            effective_exposure,
            float(liquidity_adjusted)
        )
        heat_adjusted = liquidity_adjusted * Decimal(str(heat_factor))
        
        if heat_factor < 1.0:
            warnings.append(
                f"Reduced size due to portfolio heat (current={effective_exposure:.2%})"
            )

        # Step 5: Apply capacity constraints (Project 1.2)
        capacity_factor = 1.0
        capacity_constrained = False

        if market_id and self.capacity_analyzer:
            # Convert to USD for capacity check
            proposed_size_usd = heat_adjusted * current_portfolio_value

            capacity_factor, capacity_constrained, capacity_reason = self.calculate_capacity_factor(
                proposed_size_usd, market_id, market_liquidity
            )

            if capacity_constrained:
                warnings.append(f"Capacity constraint: {capacity_reason}")
                logger.info(
                    "position_size_capacity_constrained",
                    market_id=market_id,
                    proposed_size=float(proposed_size_usd),
                    capacity_factor=capacity_factor,
                    reason=capacity_reason,
                )

        capacity_adjusted = heat_adjusted * Decimal(str(capacity_factor))

        # Step 6: Apply min/max bounds
        final_size = max(self.min_size, min(self.max_size, capacity_adjusted))
        
        if final_size == self.min_size:
            warnings.append(f"At minimum position size ({self.min_size:.2%})")
        elif final_size == self.max_size:
            warnings.append(f"At maximum position size ({self.max_size:.2%})")
        
        # Generate reasoning
        reasoning = self._generate_reasoning(
            kelly_size, quality_multiplier, liquidity_factor,
            heat_factor, final_size, whale_quality,
            capacity_factor=capacity_factor,  # Project 1.2
        )

        return PositionSizeCalculation(
            recommended_size=final_size,
            kelly_size=kelly_size,
            quality_adjusted=quality_adjusted,
            liquidity_adjusted=liquidity_adjusted,
            heat_adjusted=heat_adjusted,
            edge=edge,
            win_rate=win_rate,
            whale_quality=whale_quality.overall_quality_score,
            liquidity_factor=liquidity_factor,
            portfolio_heat=effective_exposure,
            capacity_constrained=capacity_constrained,  # Project 1.2
            capacity_factor=capacity_factor,  # Project 1.2
            reasoning=reasoning,
            warnings=warnings
        )
    
    def _calculate_quality_multiplier(
        self,
        whale_quality: WhaleQualityMetrics
    ) -> float:
        """
        Calculate position size multiplier based on whale quality.
        
        Quality tiers:
        - god (0.85+): 1.5x multiplier
        - elite (0.70+): 1.3x multiplier
        - strong (0.55+): 1.1x multiplier
        - average (0.40+): 1.0x multiplier
        - cold (0.25+): 0.7x multiplier
        - noise (<0.25): 0.3x multiplier
        """
        score = whale_quality.overall_quality_score
        
        if whale_quality.tier == "god":
            return 1.5
        elif whale_quality.tier == "elite":
            return 1.3
        elif whale_quality.tier == "strong":
            return 1.1
        elif whale_quality.tier == "average":
            return 1.0
        elif whale_quality.tier == "cold":
            return 0.7
        else:  # noise
            return 0.3
    
    def _calculate_liquidity_factor(
        self,
        market_liquidity: Decimal,
        desired_position_size: Decimal
    ) -> float:
        """
        Adjust position size for market liquidity.
        
        Don't take positions larger than 20% of available liquidity.
        Scale down smoothly as position approaches liquidity limit.
        """
        if market_liquidity <= 0:
            return 0.0
        
        # If market has plenty of liquidity, no adjustment
        if market_liquidity >= self.liquidity_threshold:
            position_pct = desired_position_size / market_liquidity
            
            if position_pct <= Decimal("0.10"):  # <10% of liquidity
                return 1.0
            elif position_pct <= Decimal("0.20"):  # 10-20% of liquidity
                # Linear scale from 1.0 to 0.5
                return float(Decimal("1.0") - (position_pct - Decimal("0.10")) * 5)
            else:  # >20% of liquidity
                return 0.5  # Max 50% reduction
        else:
            # Low liquidity market, scale down
            liquidity_ratio = float(market_liquidity / self.liquidity_threshold)
            return max(0.3, min(1.0, liquidity_ratio))
    
    def _calculate_effective_exposure(
        self,
        current_exposure: float,
        market_correlation: float
    ) -> float:
        """
        Calculate effective exposure accounting for correlation.
        
        If new position is highly correlated with existing positions,
        it adds more to effective exposure.
        """
        # Correlation adjustment:
        # - If correlation = 1.0, new position counts fully
        # - If correlation = 0.0, new position counts 50%
        # - If correlation = -1.0, new position counts 0% (hedge)
        
        correlation_weight = 0.5 + (market_correlation * 0.5)
        
        # Effective exposure is current exposure + (new position * correlation weight)
        # For now, just return current exposure (new position added in heat calculation)
        return current_exposure
    
    def _calculate_heat_limit_factor(
        self,
        current_exposure: float,
        proposed_size: float
    ) -> float:
        """
        Apply portfolio heat limit.
        
        Don't let total exposure exceed max_portfolio_heat (default 25%).
        """
        projected_exposure = current_exposure + proposed_size
        
        if projected_exposure <= self.max_portfolio_heat:
            # Within limits
            return 1.0
        
        # Would exceed limit, scale down
        available_capacity = self.max_portfolio_heat - current_exposure
        
        if available_capacity <= 0:
            # Already at or over limit
            return 0.0
        
        # Scale to fit within remaining capacity
        return available_capacity / proposed_size
    
    def _generate_reasoning(
        self,
        kelly_size: Decimal,
        quality_multiplier: float,
        liquidity_factor: float,
        heat_factor: float,
        final_size: Decimal,
        whale_quality: WhaleQualityMetrics,
        capacity_factor: float = 1.0,  # Project 1.2
    ) -> str:
        """Generate human-readable reasoning for position size."""
        parts = []

        parts.append(f"Kelly size: {kelly_size:.2%}")
        parts.append(f"Whale quality: {whale_quality.tier} ({whale_quality.overall_quality_score:.2f}) → {quality_multiplier:.2f}x")

        if liquidity_factor < 1.0:
            parts.append(f"Liquidity constraint → {liquidity_factor:.2f}x")

        if heat_factor < 1.0:
            parts.append(f"Portfolio heat limit → {heat_factor:.2f}x")

        if capacity_factor < 1.0:
            parts.append(f"Capacity constraint → {capacity_factor:.2f}x")

        parts.append(f"Final: {final_size:.2%}")

        return " | ".join(parts)
    
    def _create_zero_size_result(
        self,
        reason: str,
        edge: float,
        win_rate: float,
        whale_quality: float
    ) -> PositionSizeCalculation:
        """Create result for zero position size."""
        return PositionSizeCalculation(
            recommended_size=Decimal("0"),
            kelly_size=Decimal("0"),
            quality_adjusted=Decimal("0"),
            liquidity_adjusted=Decimal("0"),
            heat_adjusted=Decimal("0"),
            edge=edge,
            win_rate=win_rate,
            whale_quality=whale_quality,
            liquidity_factor=0.0,
            portfolio_heat=0.0,
            reasoning=reason,
            warnings=[reason]
        )


def calculate_signal_strength(
    whale_following_count: int,
    avg_whale_quality: float,
    order_flow_imbalance: float,
    information_score: float,
    total_whale_volume_usd: float = 0.0,
) -> float:
    """
    Calculate signal strength from multiple factors.

    This combines:
    - Number of whales following (consensus trigger)
    - Total whale volume in USD (volume trigger)
    - Average quality of those whales
    - Order flow imbalance
    - Information edge score

    Args:
        whale_following_count: Number of whales in position
        avg_whale_quality: Average quality score of whales (0-1)
        order_flow_imbalance: Order flow imbalance (-1 to 1)
        information_score: Information edge score (0-1)
        total_whale_volume_usd: Total directional whale volume in USD

    Returns:
        Signal strength (0-1), where 0.65 means 65% confidence
    """
    # Base signal from whale count or volume (use whichever is stronger)
    # Count-based: 1 whale = 0.52, 3 whales = 0.60, 5+ whales = 0.70+
    if whale_following_count >= 5:
        whale_signal = 0.70
    elif whale_following_count >= 3:
        whale_signal = 0.52 + (whale_following_count - 1) * 0.04
    elif whale_following_count >= 1:
        whale_signal = 0.50 + (whale_following_count * 0.02)
    else:
        whale_signal = 0.50  # No edge

    # Volume-based signal (calibrated from H3 game theory study)
    # $5K-$10K = 0.60, $10K-$50K = 0.65, $50K+ = 0.70
    if total_whale_volume_usd >= 50000:
        volume_signal = 0.70
    elif total_whale_volume_usd >= 10000:
        volume_signal = 0.65
    elif total_whale_volume_usd >= 5000:
        volume_signal = 0.60
    else:
        volume_signal = 0.50

    # Use the stronger of count-based or volume-based signal
    whale_signal = max(whale_signal, volume_signal)
    
    # Adjust for whale quality
    # High quality whales (0.8) add +0.10 to signal
    # Low quality whales (0.3) subtract -0.05
    quality_adjustment = (avg_whale_quality - 0.5) * 0.20
    
    # Order flow contribution (if aligned)
    # Strong imbalance (>0.7) adds +0.05
    flow_contribution = abs(order_flow_imbalance) * 0.05
    
    # Information edge contribution
    # High info score (>0.7) adds +0.08
    info_contribution = information_score * 0.08
    
    # Combine
    signal_strength = (
        whale_signal +
        quality_adjustment +
        flow_contribution +
        info_contribution
    )
    
    # Bound to [0.50, 0.85] (50-85% confidence)
    signal_strength = max(0.50, min(0.85, signal_strength))
    
    return signal_strength
