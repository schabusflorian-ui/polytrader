"""
Smart Money Momentum Calculator for Polymarket.

Measures recent changes in whale positioning - timing matters!
Professional quant approach: Recent whale entry > stale positions.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class PositionChange:
    """Individual position change event."""
    trader_id: str
    trader_tier: str
    size_delta: Decimal  # Positive = increase, negative = decrease
    timestamp: datetime
    change_type: str  # 'new_position', 'increase', 'decrease', 'closed'


@dataclass
class SmartMoneyMomentum:
    """Smart money momentum metrics for a market."""
    
    momentum: float  # -1 to 1, positive = net accumulation
    confidence: float  # 0 to 1, based on number of actions
    net_flow: Decimal  # Net dollar flow from smart money
    whale_actions: int  # Number of position changes
    increases: int  # Number of position increases
    decreases: int  # Number of position decreases
    consensus: float  # -1 to 1, agreement on direction


class SmartMoneyMomentumCalculator:
    """
    Measures recent changes in whale positioning.
    
    Theory: Recent whale activity is more predictive than
    static position size. Fresh information matters most.
    
    Key Insight from Quant Research:
    - Whale entry within 24h = Strong signal (decay = 1.0)
    - Whale entry 48h ago = Weaker signal (decay = 0.5)
    - Whale entry 7d ago = Stale (decay = 0.1)
    
    Why This Matters:
    - Whales act on new information
    - Old positions may be exit targets, not new opportunities
    - Timing of accumulation/distribution is crucial
    
    Uses: whale_position_snapshots to detect changes
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize the smart money momentum calculator.
        
        Args:
            session: Database session for querying position data
        """
        self.session = session
        self.logger = logger
    
    async def calculate_momentum(
        self,
        market_id: str,
        lookback_hours: int = 24
    ) -> SmartMoneyMomentum:
        """
        Calculate smart money momentum for a market.
        
        Args:
            market_id: Market to analyze
            lookback_hours: Hours to look back for changes
            
        Returns:
            SmartMoneyMomentum with metrics
        """
        cutoff_time = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
        
        # Get position changes from smart money (whales + profitable traders)
        recent_changes = await self._get_position_changes(
            market_id,
            cutoff_time=cutoff_time,
            tier_filter=['whale', 'profitable']
        )
        
        if not recent_changes:
            self.logger.debug(
                "no_smart_money_activity",
                market_id=market_id,
                lookback_hours=lookback_hours
            )
            return SmartMoneyMomentum(
                momentum=0.0,
                confidence=0.0,
                net_flow=Decimal("0"),
                whale_actions=0,
                increases=0,
                decreases=0,
                consensus=0.0
            )
        
        # Net flow in lookback period
        net_flow = sum(change.size_delta for change in recent_changes)
        
        # Count increasing vs decreasing positions
        increases = len([c for c in recent_changes if c.size_delta > 0])
        decreases = len([c for c in recent_changes if c.size_delta < 0])
        
        # Direction consensus (-1 to 1)
        # +1 = all increasing, -1 = all decreasing, 0 = mixed
        if increases + decreases > 0:
            consensus = (increases - decreases) / (increases + decreases)
        else:
            consensus = 0.0
        
        # Magnitude (normalized by a reasonable threshold)
        # $50k of net flow = 1.0 magnitude
        magnitude = min(abs(float(net_flow)) / 50000, 1.0)
        
        # Momentum = direction × magnitude
        momentum = consensus * magnitude
        
        # Confidence based on number of actions
        # More actions = more reliable signal
        # 10+ actions = full confidence
        confidence = min(len(recent_changes) / 10, 1.0)
        
        self.logger.info(
            "smart_money_momentum_calculated",
            market_id=market_id,
            momentum=f"{momentum:.3f}",
            confidence=f"{confidence:.3f}",
            net_flow=float(net_flow),
            whale_actions=len(recent_changes),
            consensus=f"{consensus:.3f}"
        )
        
        return SmartMoneyMomentum(
            momentum=momentum,
            confidence=confidence,
            net_flow=net_flow,
            whale_actions=len(recent_changes),
            increases=increases,
            decreases=decreases,
            consensus=consensus
        )
    
    async def _get_position_changes(
        self,
        market_id: str,
        cutoff_time: datetime,
        tier_filter: List[str]
    ) -> List[PositionChange]:
        """Get recent position changes from whale_position_snapshots.

        .. deprecated::
            For factor calculations, use ``compute_from_changes()`` with
            batch-loaded data from ``FactorCalculationService._batch_load_whale_data()``.
            This per-market query scans ALL whale_position_snapshots globally
            (no market_id WHERE filter) and should only be used by non-factor callers
            (e.g. ``get_momentum_with_decay``, ``get_momentum_trend``).

        Args:
            market_id: Market to analyze
            cutoff_time: Only include changes after this time
            tier_filter: Trader tiers to include

        Returns:
            List of position changes
        """
        warnings.warn(
            "SmartMoneyMomentumCalculator._get_position_changes() scans ALL "
            "whale_position_snapshots globally (no market_id WHERE filter). "
            "For factor calculations, use compute_from_changes() with batch data.",
            DeprecationWarning,
            stacklevel=2,
        )
        query = text("""
            WITH snapshots AS (
                SELECT 
                    wps.whale_address AS trader_id,
                    tp.trader_tier,
                    wps.snapshot_timestamp AS timestamp,
                    SUM(CASE WHEN wps.market_id = :market_id THEN wps.shares ELSE 0 END) AS position_size,
                    LAG(SUM(CASE WHEN wps.market_id = :market_id THEN wps.shares ELSE 0 END))
                        OVER (PARTITION BY wps.whale_address ORDER BY wps.snapshot_timestamp) AS previous_size
                FROM whale_position_snapshots wps
                JOIN trader_profiles tp ON wps.whale_address = tp.trader_id
                WHERE wps.snapshot_timestamp >= :cutoff_time
                  AND tp.trader_tier = ANY(:tier_filter)
                GROUP BY wps.whale_address, wps.snapshot_timestamp, tp.trader_tier
                ORDER BY wps.whale_address, wps.snapshot_timestamp
            ),
            changes AS (
                SELECT 
                    trader_id,
                    trader_tier,
                    timestamp,
                    position_size,
                    previous_size,
                    COALESCE(position_size, 0) - COALESCE(previous_size, 0) as size_delta,
                    CASE 
                        WHEN previous_size IS NULL AND position_size > 0 THEN 'new_position'
                        WHEN previous_size > 0 AND position_size > previous_size THEN 'increase'
                        WHEN previous_size > 0 AND position_size < previous_size AND position_size > 0 THEN 'decrease'
                        WHEN previous_size > 0 AND (position_size IS NULL OR position_size = 0) THEN 'closed'
                        ELSE 'no_change'
                    END as change_type
                FROM snapshots
                WHERE previous_size IS NOT NULL  -- Skip first snapshot
            )
            SELECT 
                trader_id,
                trader_tier,
                size_delta,
                timestamp,
                change_type
            FROM changes
            WHERE change_type != 'no_change'
              AND ABS(size_delta) > 0
            ORDER BY timestamp DESC
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "cutoff_time": cutoff_time,
            "tier_filter": tier_filter
        })
        
        rows = result.fetchall()
        
        return [
            PositionChange(
                trader_id=row.trader_id,
                trader_tier=row.trader_tier,
                size_delta=Decimal(str(row.size_delta)),
                timestamp=row.timestamp,
                change_type=row.change_type
            )
            for row in rows
        ]
    
    @staticmethod
    def compute_from_changes(
        changes: List[PositionChange],
    ) -> SmartMoneyMomentum:
        """Pure computation from pre-loaded position changes. No DB access.

        This is the batch-friendly version of calculate_momentum().
        Used when position changes have been pre-fetched by a batch query
        across all markets. Input should already be filtered to
        whale/profitable tiers.

        Args:
            changes: Pre-loaded position changes for a single market,
                filtered to whale/profitable tiers.

        Returns:
            SmartMoneyMomentum with metrics.
        """
        if not changes:
            return SmartMoneyMomentum(
                momentum=0.0,
                confidence=0.0,
                net_flow=Decimal("0"),
                whale_actions=0,
                increases=0,
                decreases=0,
                consensus=0.0,
            )

        net_flow = sum(change.size_delta for change in changes)

        increases = len([c for c in changes if c.size_delta > 0])
        decreases = len([c for c in changes if c.size_delta < 0])

        if increases + decreases > 0:
            consensus = (increases - decreases) / (increases + decreases)
        else:
            consensus = 0.0

        magnitude = min(abs(float(net_flow)) / 50000, 1.0)
        momentum = consensus * magnitude
        confidence = min(len(changes) / 10, 1.0)

        return SmartMoneyMomentum(
            momentum=momentum,
            confidence=confidence,
            net_flow=net_flow,
            whale_actions=len(changes),
            increases=increases,
            decreases=decreases,
            consensus=consensus,
        )

    async def get_momentum_factor(
        self,
        market_id: str,
        lookback_hours: int = 24
    ) -> Optional[float]:
        """
        Get smart money momentum as a factor (-1 to 1) for factor analysis.
        
        This is the main method used by FactorCalculator.
        
        Args:
            market_id: Market to analyze
            lookback_hours: Hours to look back
            
        Returns:
            Momentum factor or None if insufficient data
        """
        try:
            momentum = await self.calculate_momentum(market_id, lookback_hours)
            
            # Only return if confidence is reasonable
            if momentum.confidence < 0.2:
                return None
            
            # Weight by confidence
            return momentum.momentum * momentum.confidence
            
        except Exception as e:
            self.logger.error(
                "momentum_factor_calculation_failed",
                market_id=market_id,
                error=str(e)
            )
            return None
    
    async def get_momentum_with_decay(
        self,
        market_id: str,
        lookback_hours: int = 168  # 7 days
    ) -> float:
        """
        Calculate momentum with time decay weighting.
        
        Professional quant approach: Weight recent changes more heavily.
        
        Decay function: weight = 0.5^(hours_ago / 48)
        - Activity in last hour: weight = 1.0
        - Activity 48h ago: weight = 0.5
        - Activity 96h ago: weight = 0.25
        
        Args:
            market_id: Market to analyze
            lookback_hours: Total hours to analyze
            
        Returns:
            Time-decayed momentum score
        """
        cutoff_time = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
        changes = await self._get_position_changes(
            market_id,
            cutoff_time=cutoff_time,
            tier_filter=['whale', 'profitable']
        )
        
        if not changes:
            return 0.0
        
        now = datetime.now(timezone.utc)
        half_life_hours = 48  # 2 days
        
        weighted_flow = Decimal("0")
        total_weight = 0.0
        
        for change in changes:
            # Calculate time decay
            hours_ago = (now - change.timestamp).total_seconds() / 3600
            weight = 0.5 ** (hours_ago / half_life_hours)
            
            # Apply weight to flow
            weighted_flow += change.size_delta * Decimal(str(weight))
            total_weight += weight
        
        if total_weight == 0:
            return 0.0
        
        # Normalize
        avg_weighted_flow = float(weighted_flow) / total_weight
        
        # Scale to -1 to 1
        return max(-1.0, min(1.0, avg_weighted_flow / 25000))  # $25k = 1.0
    
    def interpret_momentum(
        self,
        momentum: SmartMoneyMomentum,
        threshold: float = 0.3
    ) -> str:
        """
        Interpret momentum signal with professional quant logic.
        
        Args:
            momentum: Calculated momentum
            threshold: Minimum abs(momentum) for strong signal
            
        Returns:
            Interpretation string
        """
        if momentum.confidence < 0.3:
            return "INSUFFICIENT_DATA"
        
        if abs(momentum.momentum) < threshold:
            return "NO_CLEAR_MOMENTUM"
        
        if momentum.momentum > threshold:
            if momentum.consensus > 0.7:
                return "STRONG_ACCUMULATION"  # Whales buying with consensus
            else:
                return "MODERATE_ACCUMULATION"
        
        if momentum.momentum < -threshold:
            if momentum.consensus < -0.7:
                return "STRONG_DISTRIBUTION"  # Whales selling with consensus
            else:
                return "MODERATE_DISTRIBUTION"
        
        return "NEUTRAL"
    
    async def get_momentum_trend(
        self,
        market_id: str,
        intervals: int = 7,
        interval_hours: int = 24
    ) -> List[SmartMoneyMomentum]:
        """
        Get momentum trend over multiple time intervals.
        
        Useful for detecting acceleration/deceleration.
        
        Args:
            market_id: Market to analyze
            intervals: Number of intervals
            interval_hours: Hours per interval
            
        Returns:
            List of momentum measurements over time
        """
        trend = []
        
        for i in range(intervals):
            momentum = await self.calculate_momentum(
                market_id,
                lookback_hours=interval_hours
            )
            trend.append(momentum)
        
        return trend
