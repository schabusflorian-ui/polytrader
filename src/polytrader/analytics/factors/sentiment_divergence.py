"""
Sentiment Divergence Calculator for Polymarket.

Measures disagreement between whale/smart money and retail traders.
Professional quant approach: Trade when smart money disagrees with the crowd.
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
class SentimentDivergence:
    """Sentiment divergence metrics for a market."""
    
    divergence: float  # -1 to 1, positive = whales buying, retail selling
    confidence: float  # 0 to 1, based on volume
    whale_flow: Decimal  # Net whale flow (positive = buying)
    retail_flow: Decimal  # Net retail flow (positive = buying)
    total_volume: Decimal  # Total volume analyzed
    whale_count: int  # Number of whales active
    retail_count: int  # Number of retail traders active


class SentimentDivergenceCalculator:
    """
    Measures disagreement between whale/smart money and retail traders.
    
    Theory: When whales buy heavily but retail sells (or vice versa),
    market may be mispriced. Whales often have superior information.
    
    Formula:
    divergence = (whale_net_flow - retail_net_flow) / total_volume
    
    Interpretation:
    +1: Whales buying, retail selling (bullish signal)
    -1: Whales selling, retail buying (bearish signal)
     0: Agreement (no edge)
    
    Professional Quant Insight:
    - High divergence + whale accumulation = strong buy signal
    - High divergence + whale distribution = strong sell signal
    - Low divergence = market consensus, less opportunity
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize the sentiment divergence calculator.
        
        Args:
            session: Database session for querying trader data
        """
        self.session = session
        self.logger = logger
    
    async def calculate_divergence(
        self,
        market_id: str,
        lookback_hours: int = 24
    ) -> SentimentDivergence:
        """
        Calculate sentiment divergence for a market.
        
        Args:
            market_id: Market ID to analyze
            lookback_hours: Hours to look back for position changes
            
        Returns:
            SentimentDivergence with metrics
        """
        cutoff_time = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
        
        # Get whale trades/position changes
        whale_flow, whale_count = await self._calculate_tier_flow(
            market_id, 
            tiers=['whale', 'profitable'],
            cutoff_time=cutoff_time
        )
        
        # Get retail trades/position changes
        retail_flow, retail_count = await self._calculate_tier_flow(
            market_id,
            tiers=['novice', 'active'],
            cutoff_time=cutoff_time
        )
        
        # Calculate total volume
        total_volume = abs(whale_flow) + abs(retail_flow)
        
        if total_volume == 0:
            self.logger.debug(
                "no_divergence_data",
                market_id=market_id,
                reason="no_volume"
            )
            return SentimentDivergence(
                divergence=0.0,
                confidence=0.0,
                whale_flow=Decimal("0"),
                retail_flow=Decimal("0"),
                total_volume=Decimal("0"),
                whale_count=0,
                retail_count=0
            )
        
        # Calculate divergence
        # Positive = whales buying more than retail (or selling less)
        # Negative = retail buying more than whales (or selling less)
        divergence = float((whale_flow - retail_flow) / total_volume)
        
        # Confidence based on volume and participant count
        # More volume + more traders = higher confidence
        volume_confidence = min(float(total_volume) / 10000, 1.0)  # $10k = full confidence
        participant_confidence = min((whale_count + retail_count) / 20, 1.0)  # 20+ = full confidence
        confidence = (volume_confidence * 0.7 + participant_confidence * 0.3)
        
        self.logger.info(
            "sentiment_divergence_calculated",
            market_id=market_id,
            divergence=f"{divergence:.3f}",
            confidence=f"{confidence:.3f}",
            whale_flow=float(whale_flow),
            retail_flow=float(retail_flow),
            total_volume=float(total_volume)
        )
        
        return SentimentDivergence(
            divergence=divergence,
            confidence=confidence,
            whale_flow=whale_flow,
            retail_flow=retail_flow,
            total_volume=total_volume,
            whale_count=whale_count,
            retail_count=retail_count
        )
    
    async def _calculate_tier_flow(
        self,
        market_id: str,
        tiers: List[str],
        cutoff_time: datetime
    ) -> tuple[Decimal, int]:
        """Calculate net flow for a group of trader tiers.

        .. deprecated::
            For factor calculations, use ``compute_from_changes()`` with
            batch-loaded data from ``FactorCalculationService._batch_load_whale_data()``.
            This per-market query scans ALL whale_position_snapshots globally
            (no market_id WHERE filter) and should only be used by non-factor callers
            (e.g. ``get_divergence_history``, ``real_time_aggregator``).

        Args:
            market_id: Market to analyze
            tiers: List of trader tiers ('whale', 'profitable', 'active', 'novice')
            cutoff_time: Only consider changes after this time

        Returns:
            (net_flow, trader_count) tuple
        """
        warnings.warn(
            "SentimentDivergenceCalculator._calculate_tier_flow() scans ALL "
            "whale_position_snapshots globally (no market_id WHERE filter). "
            "For factor calculations, use compute_from_changes() with batch data.",
            DeprecationWarning,
            stacklevel=2,
        )
        # Query position changes from whale_position_snapshots
        # We need to detect changes by comparing consecutive snapshots
        query = text("""
            WITH position_changes AS (
                SELECT 
                    wps.whale_address AS trader_id,
                    tp.trader_tier,
                    wps.snapshot_timestamp AS timestamp,
                    SUM(CASE WHEN wps.market_id = :market_id THEN wps.shares ELSE 0 END) AS current_size,
                    LAG(SUM(CASE WHEN wps.market_id = :market_id THEN wps.shares ELSE 0 END))
                        OVER (PARTITION BY wps.whale_address ORDER BY wps.snapshot_timestamp) AS previous_size
                FROM whale_position_snapshots wps
                JOIN trader_profiles tp ON wps.whale_address = tp.trader_id
                WHERE wps.snapshot_timestamp >= :cutoff_time
                  AND tp.trader_tier = ANY(:tiers)
                GROUP BY wps.whale_address, wps.snapshot_timestamp, tp.trader_tier
                ORDER BY wps.whale_address, wps.snapshot_timestamp
            )
            SELECT 
                trader_id,
                SUM(COALESCE(current_size, 0) - COALESCE(previous_size, 0)) as net_change
            FROM position_changes
            WHERE previous_size IS NOT NULL  -- Exclude first snapshot
            GROUP BY trader_id
            HAVING SUM(COALESCE(current_size, 0) - COALESCE(previous_size, 0)) != 0
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "cutoff_time": cutoff_time,
            "tiers": tiers
        })
        
        rows = result.fetchall()
        
        if not rows:
            return Decimal("0"), 0
        
        # Sum net changes across all traders in these tiers
        net_flow = sum(Decimal(str(row.net_change)) for row in rows)
        trader_count = len(rows)
        
        return net_flow, trader_count
    
    @staticmethod
    def compute_from_changes(
        changes: list,
    ) -> SentimentDivergence:
        """Pure computation from pre-loaded position changes. No DB access.

        This is the batch-friendly version of calculate_divergence().
        Used when position changes have been pre-fetched by a batch query
        across all markets.

        Args:
            changes: Pre-loaded position changes for a single market.
                Each item must have trader_tier and size_delta attributes.
                Expected tiers: 'whale', 'profitable', 'novice', 'active'.

        Returns:
            SentimentDivergence with metrics.
        """
        from decimal import Decimal

        # Separate whale/smart money vs retail flows
        whale_tiers = {"whale", "profitable"}
        retail_tiers = {"novice", "active"}

        whale_flow = Decimal("0")
        retail_flow = Decimal("0")
        whale_traders: set[str] = set()
        retail_traders: set[str] = set()

        for change in changes:
            tier = getattr(change, "trader_tier", None)
            trader_id = getattr(change, "trader_id", None)
            delta = getattr(change, "size_delta", Decimal("0"))

            if tier in whale_tiers:
                whale_flow += delta
                if trader_id:
                    whale_traders.add(trader_id)
            elif tier in retail_tiers:
                retail_flow += delta
                if trader_id:
                    retail_traders.add(trader_id)

        whale_count = len(whale_traders)
        retail_count = len(retail_traders)
        total_volume = abs(whale_flow) + abs(retail_flow)

        if total_volume == 0:
            return SentimentDivergence(
                divergence=0.0,
                confidence=0.0,
                whale_flow=Decimal("0"),
                retail_flow=Decimal("0"),
                total_volume=Decimal("0"),
                whale_count=0,
                retail_count=0,
            )

        divergence = float((whale_flow - retail_flow) / total_volume)

        volume_confidence = min(float(total_volume) / 10000, 1.0)
        participant_confidence = min((whale_count + retail_count) / 20, 1.0)
        confidence = volume_confidence * 0.7 + participant_confidence * 0.3

        return SentimentDivergence(
            divergence=divergence,
            confidence=confidence,
            whale_flow=whale_flow,
            retail_flow=retail_flow,
            total_volume=total_volume,
            whale_count=whale_count,
            retail_count=retail_count,
        )

    async def get_divergence_history(
        self,
        market_id: str,
        lookback_days: int = 7,
        interval_hours: int = 24
    ) -> List[SentimentDivergence]:
        """
        Get historical divergence data for trend analysis.
        
        Args:
            market_id: Market to analyze
            lookback_days: Days of history to retrieve
            interval_hours: Hours between each measurement
            
        Returns:
            List of SentimentDivergence measurements over time
        """
        history = []
        
        num_intervals = (lookback_days * 24) // interval_hours
        
        for i in range(num_intervals):
            lookback_hours = interval_hours * (i + 1)
            divergence = await self.calculate_divergence(
                market_id,
                lookback_hours=interval_hours  # Each interval
            )
            history.append(divergence)
        
        return history
    
    def interpret_divergence(
        self,
        divergence: SentimentDivergence,
        threshold: float = 0.3
    ) -> str:
        """
        Interpret divergence signal with professional quant logic.
        
        Args:
            divergence: Calculated divergence
            threshold: Minimum abs(divergence) for strong signal
            
        Returns:
            Interpretation string
        """
        if divergence.confidence < 0.3:
            return "INSUFFICIENT_DATA"
        
        if abs(divergence.divergence) < threshold:
            return "CONSENSUS" # No edge
        
        if divergence.divergence > threshold:
            if divergence.confidence > 0.7:
                return "STRONG_BULLISH"  # Whales buying, retail selling
            else:
                return "MODERATE_BULLISH"
        
        if divergence.divergence < -threshold:
            if divergence.confidence > 0.7:
                return "STRONG_BEARISH"  # Whales selling, retail buying
            else:
                return "MODERATE_BEARISH"
        
        return "NEUTRAL"
    
    async def get_divergence_factor(
        self,
        market_id: str,
        lookback_hours: int = 24
    ) -> Optional[float]:
        """
        Get sentiment divergence as a factor (-1 to 1) for factor analysis.
        
        This is the main method used by FactorCalculator.
        
        Args:
            market_id: Market to analyze
            lookback_hours: Hours to look back
            
        Returns:
            Divergence factor or None if insufficient data
        """
        try:
            divergence = await self.calculate_divergence(market_id, lookback_hours)
            
            # Only return if confidence is reasonable
            if divergence.confidence < 0.2:
                return None
            
            # Weight by confidence
            return divergence.divergence * divergence.confidence
            
        except Exception as e:
            self.logger.error(
                "divergence_factor_calculation_failed",
                market_id=market_id,
                error=str(e)
            )
            return None
