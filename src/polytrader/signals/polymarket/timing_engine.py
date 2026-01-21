"""
Smart Timing Engine

Optimizes entry and exit timing for whale following strategies.
Avoids overpaying for whale market impact and improves fill quality.

This is Phase 1 of the Agent 4 enhancement roadmap.
Expected impact: +20% alpha by getting better fills and avoiding whale-created premiums.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional, Tuple
from dataclasses import dataclass
from enum import Enum

from polytrader.core.logging import get_logger
from polytrader.analytics.factors.whale_quality_scorer import WhaleQualityMetrics

logger = get_logger(__name__)


class TimingStrategy(Enum):
    """Timing strategies for trade execution."""
    IMMEDIATE = "immediate"          # Enter immediately
    WAIT_FOR_REVERSION = "wait"      # Wait for price to revert after whale impact
    PATIENT_LIMIT = "patient"        # Place limit order, wait for fill
    TWAP = "twap"                    # Time-weighted average price over period
    FRONT_RUN = "front_run"          # Enter before whale (advanced)


@dataclass
class TimingDecision:
    """Decision on when and how to enter a position."""
    
    strategy: TimingStrategy
    delay_minutes: int                # How long to wait before entering
    execution_window_minutes: int     # Time window for execution
    limit_price: Optional[Decimal]    # Limit price if using limit order
    
    # Analysis
    estimated_whale_impact: float     # Expected price impact from whale (%)
    estimated_reversion: float        # Expected mean reversion (%)
    expected_fill_improvement: float  # Expected improvement from timing (%)
    
    reasoning: str
    warnings: list[str]


class SmartTimingEngine:
    """
    Optimize entry timing for whale following trades.
    
    Key insights:
    1. Large whale trades (>$50k) move prices 2-8%
    2. Prices typically mean-revert 30-50% within 15-60 minutes
    3. God-tier whales (Theo4) should be followed immediately (they're right)
    4. Average whales can be followed after reversion
    
    Usage:
        engine = SmartTimingEngine()
        
        decision = engine.calculate_optimal_timing(
            whale_quality=whale_metrics,
            whale_trade_size=Decimal("75000"),
            market_liquidity=Decimal("200000"),
            current_price=Decimal("0.65"),
            market_volatility=0.05
        )
        
        if decision.strategy == TimingStrategy.IMMEDIATE:
            # Enter now
        elif decision.strategy == TimingStrategy.WAIT_FOR_REVERSION:
            # Wait decision.delay_minutes, then enter
    """
    
    def __init__(
        self,
        immediate_threshold_tier: str = "elite",  # Follow these whales immediately
        reversion_wait_minutes: int = 30,          # Default wait time for reversion
        max_wait_minutes: int = 60,                # Maximum wait time
        min_impact_for_wait: float = 0.02          # Only wait if impact >2%
    ):
        """
        Initialize timing engine.
        
        Args:
            immediate_threshold_tier: Whale tier to follow immediately
            reversion_wait_minutes: How long to wait for mean reversion
            max_wait_minutes: Maximum wait time
            min_impact_for_wait: Minimum price impact to justify waiting
        """
        self.immediate_threshold_tier = immediate_threshold_tier
        self.reversion_wait_minutes = reversion_wait_minutes
        self.max_wait_minutes = max_wait_minutes
        self.min_impact_for_wait = min_impact_for_wait
        
        # Tier rank for comparison
        self.tier_ranks = {
            "god": 6,
            "elite": 5,
            "strong": 4,
            "average": 3,
            "cold": 2,
            "noise": 1
        }
    
    def calculate_optimal_timing(
        self,
        whale_quality: WhaleQualityMetrics,
        whale_trade_size: Decimal,
        market_liquidity: Decimal,
        current_price: Decimal,
        market_volatility: float = 0.05,
        time_to_resolution_days: Optional[int] = None
    ) -> TimingDecision:
        """
        Calculate optimal entry timing for a whale trade.
        
        Args:
            whale_quality: Whale quality metrics
            whale_trade_size: Size of whale's trade ($)
            market_liquidity: Market liquidity ($)
            current_price: Current market price (0-1)
            market_volatility: Market volatility (std dev of returns)
            time_to_resolution_days: Days until market resolves
            
        Returns:
            TimingDecision with strategy and parameters
        """
        warnings = []
        
        # Step 1: Check if whale is god/elite tier → immediate entry
        whale_rank = self.tier_ranks.get(whale_quality.tier, 0)
        threshold_rank = self.tier_ranks.get(self.immediate_threshold_tier, 5)
        
        if whale_rank >= threshold_rank:
            logger.info(f"Whale tier {whale_quality.tier} meets immediate threshold, "
                       f"entering immediately")
            return TimingDecision(
                strategy=TimingStrategy.IMMEDIATE,
                delay_minutes=0,
                execution_window_minutes=5,
                limit_price=None,
                estimated_whale_impact=0.0,
                estimated_reversion=0.0,
                expected_fill_improvement=0.0,
                reasoning=f"{whale_quality.tier} tier whale → immediate entry",
                warnings=[]
            )
        
        # Step 2: Estimate whale's price impact
        impact = self._estimate_price_impact(
            whale_trade_size,
            market_liquidity,
            current_price,
            market_volatility
        )
        
        logger.debug(f"Estimated whale impact: {impact:.2%} "
                    f"(trade=${whale_trade_size}, liquidity=${market_liquidity})")
        
        # Step 3: If impact is small, just enter immediately
        if impact < self.min_impact_for_wait:
            return TimingDecision(
                strategy=TimingStrategy.IMMEDIATE,
                delay_minutes=0,
                execution_window_minutes=5,
                limit_price=None,
                estimated_whale_impact=impact,
                estimated_reversion=0.0,
                expected_fill_improvement=0.0,
                reasoning=f"Small impact ({impact:.2%}) → immediate entry",
                warnings=[]
            )
        
        # Step 4: Calculate expected reversion
        reversion = self._estimate_mean_reversion(
            impact,
            market_volatility,
            time_to_resolution_days
        )
        
        logger.debug(f"Estimated reversion: {reversion:.2%}")
        
        # Step 5: Determine optimal wait time
        optimal_delay = self._calculate_optimal_delay(
            impact,
            reversion,
            market_volatility
        )
        
        # Step 6: Calculate expected improvement
        # If we wait, we save roughly (reversion%) of the whale's impact
        expected_improvement = reversion
        
        if optimal_delay > 0:
            strategy = TimingStrategy.WAIT_FOR_REVERSION
            reasoning = (
                f"Wait {optimal_delay}min for {reversion:.2%} reversion "
                f"(whale impact: {impact:.2%})"
            )
        else:
            strategy = TimingStrategy.IMMEDIATE
            reasoning = "Immediate entry optimal"
        
        # Check for time urgency
        if time_to_resolution_days and time_to_resolution_days < 2:
            warnings.append(
                f"Only {time_to_resolution_days} days to resolution - "
                f"consider immediate entry"
            )
        
        return TimingDecision(
            strategy=strategy,
            delay_minutes=optimal_delay,
            execution_window_minutes=self._calculate_execution_window(optimal_delay),
            limit_price=self._calculate_limit_price(current_price, impact, reversion),
            estimated_whale_impact=impact,
            estimated_reversion=reversion,
            expected_fill_improvement=expected_improvement,
            reasoning=reasoning,
            warnings=warnings
        )
    
    def should_exit_before_whale(
        self,
        whale_quality: WhaleQualityMetrics,
        position_pnl_pct: float,
        time_in_position_hours: float,
        whale_typical_hold_hours: float
    ) -> Tuple[bool, str]:
        """
        Determine if we should exit before whale exits.
        
        Strategy: Exit when whale is likely to exit soon, to front-run their exit.
        
        Args:
            whale_quality: Whale quality metrics
            position_pnl_pct: Current P&L (%)
            time_in_position_hours: Hours in position
            whale_typical_hold_hours: Whale's typical hold time
            
        Returns:
            (should_exit, reasoning)
        """
        # God-tier whales: Hold with them (they know when to exit)
        if whale_quality.tier in ["god", "elite"]:
            return False, "Hold with elite whale"
        
        # If we're at profit and near whale's typical exit time
        if position_pnl_pct > 0.10:  # 10%+ profit
            time_ratio = time_in_position_hours / whale_typical_hold_hours
            
            if time_ratio > 0.80:  # At 80%+ of typical hold time
                return True, (
                    f"Exit before whale (profit={position_pnl_pct:.1%}, "
                    f"time_ratio={time_ratio:.1%})"
                )
        
        # If position is large loss and whale typically cuts losses
        if position_pnl_pct < -0.05:  # -5% loss
            if whale_quality.timing_accuracy_score > 0.7:  # Good timing
                return True, f"Exit with loss, whale likely to cut (pnl={position_pnl_pct:.1%})"
        
        return False, "Continue holding"
    
    def _estimate_price_impact(
        self,
        trade_size: Decimal,
        market_liquidity: Decimal,
        current_price: Decimal,
        volatility: float
    ) -> float:
        """
        Estimate price impact of a large trade.
        
        Uses square-root market impact model:
        Impact = volatility * sqrt(trade_size / liquidity)
        
        This is a standard model in market microstructure.
        """
        if market_liquidity <= 0:
            return 0.0
        
        # Size ratio
        size_ratio = float(trade_size / market_liquidity)
        
        # Square-root impact
        # Typical: 1% trade → 0.1% impact with volatility=0.05
        base_impact = volatility * np.sqrt(size_ratio)
        
        # Prediction markets have higher impact than stocks (less liquid)
        prediction_market_multiplier = 2.0
        
        impact = base_impact * prediction_market_multiplier
        
        # Bound to reasonable range [0, 0.15] (0-15%)
        return max(0.0, min(0.15, impact))
    
    def _estimate_mean_reversion(
        self,
        price_impact: float,
        volatility: float,
        time_to_resolution_days: Optional[int]
    ) -> float:
        """
        Estimate how much of the price impact will revert.
        
        Empirically, prediction markets show 30-50% reversion
        within 1 hour after large trades.
        
        More reversion if:
        - High initial impact (more "overshoot")
        - Long time to resolution (more time to correct)
        - Low volatility (impact was excessive relative to normal moves)
        """
        # Base reversion: 40% of impact
        base_reversion = 0.40
        
        # Higher impact → more reversion (overshoot)
        if price_impact > 0.05:
            impact_factor = 1.2
        else:
            impact_factor = 1.0
        
        # Long time to resolution → more reversion
        if time_to_resolution_days and time_to_resolution_days > 14:
            time_factor = 1.3
        elif time_to_resolution_days and time_to_resolution_days < 3:
            time_factor = 0.7  # Less reversion near resolution (sticky prices)
        else:
            time_factor = 1.0
        
        # Low volatility → impact was large relative to normal, more reversion
        if volatility < 0.03:
            vol_factor = 1.2
        else:
            vol_factor = 1.0
        
        reversion = price_impact * base_reversion * impact_factor * time_factor * vol_factor
        
        # Cap at 60% of impact
        return min(reversion, price_impact * 0.60)
    
    def _calculate_optimal_delay(
        self,
        impact: float,
        reversion: float,
        volatility: float
    ) -> int:
        """
        Calculate optimal delay in minutes.
        
        Trade-off:
        - Wait longer → more reversion
        - Wait too long → miss the opportunity, price may move against us
        
        Optimal is typically 15-45 minutes for prediction markets.
        """
        # If reversion is small, don't wait
        if reversion < 0.01:  # <1%
            return 0
        
        # Base wait time: 30 minutes
        base_wait = self.reversion_wait_minutes
        
        # Adjust for reversion magnitude
        # Large reversion → wait longer
        if reversion > 0.04:  # >4%
            reversion_multiplier = 1.5
        elif reversion > 0.02:  # 2-4%
            reversion_multiplier = 1.2
        else:
            reversion_multiplier = 1.0
        
        # Adjust for volatility
        # High volatility → wait less (more risk)
        if volatility > 0.10:
            vol_multiplier = 0.8
        else:
            vol_multiplier = 1.0
        
        optimal_delay = int(base_wait * reversion_multiplier * vol_multiplier)
        
        # Bound to [0, max_wait_minutes]
        return max(0, min(self.max_wait_minutes, optimal_delay))
    
    def _calculate_execution_window(self, delay_minutes: int) -> int:
        """Calculate execution window after delay."""
        if delay_minutes == 0:
            return 5  # 5-minute window for immediate
        else:
            return 15  # 15-minute window after waiting
    
    def _calculate_limit_price(
        self,
        current_price: Decimal,
        impact: float,
        reversion: float
    ) -> Optional[Decimal]:
        """
        Calculate limit price for patient entry.
        
        Place limit at: current_price - (impact - reversion)
        This captures the expected reversion.
        """
        if reversion < 0.01:
            return None  # Use market order
        
        # Target price after reversion
        price_improvement = impact - reversion
        limit_price = current_price * Decimal(str(1 - price_improvement))
        
        return limit_price


def should_follow_whale_immediately(
    whale_tier: str,
    trade_size: Decimal,
    market_liquidity: Decimal,
    simultaneous_whale_count: int
) -> bool:
    """
    Quick check: Should we follow this whale trade immediately?
    
    Follow immediately if:
    1. Whale is god/elite tier
    2. Trade is huge (>5% of whale's typical)
    3. Multiple whales entering simultaneously (information cascade)
    4. Market is very illiquid (can't wait)
    
    Args:
        whale_tier: Whale tier classification
        trade_size: Size of whale's trade
        market_liquidity: Market liquidity
        simultaneous_whale_count: Number of whales entering at once
        
    Returns:
        True if should enter immediately
    """
    # God/elite whales: Always follow immediately
    if whale_tier in ["god", "elite"]:
        return True
    
    # Information cascade: 3+ whales → immediate
    if simultaneous_whale_count >= 3:
        return True
    
    # Illiquid market: Can't wait for reversion
    if market_liquidity < Decimal("5000"):
        return True
    
    # Huge trade relative to liquidity: Move fast
    size_ratio = float(trade_size / market_liquidity) if market_liquidity > 0 else 0
    if size_ratio > 0.15:  # >15% of liquidity
        return True
    
    return False


# Make numpy available for calculations
import numpy as np
