"""
Crowding Detector for Polymarket.

Detects when a market has excessive whale concentration.
Professional quant approach: Avoid crowded trades, exit before forced liquidations.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import List, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class WhalePosition:
    """Individual whale position data."""
    trader_id: str
    volume: Decimal
    position_size: Decimal
    direction: str  # 'LONG' or 'SHORT'
    entry_time: datetime


@dataclass
class CrowdingScore:
    """Crowding risk metrics for a market."""
    
    score: float  # 0-1, higher = more crowded/risky
    risk_level: str  # 'LOW', 'MODERATE', 'HIGH'
    whale_count: int  # Number of whales in market
    hhi: float  # Herfindahl-Hirschman Index (concentration)
    direction_ratio: float  # How much whales agree on direction (0-1)
    top5_concentration: float  # % of volume from top 5 whales
    largest_position_pct: float  # % of total from largest whale


class CrowdingDetector:
    """
    Detects when a market has excessive whale concentration.
    
    Theory: When many large players have the same position,
    any one exit can cause cascading liquidations. This is
    known as "crowding risk" or "herding risk".
    
    Metrics:
    1. HHI (Herfindahl-Hirschman Index): Measures concentration
       - HHI = Σ(market_share_i²)
       - HHI = 1: Complete monopoly (one whale)
       - HHI → 0: Perfect competition (many small traders)
    
    2. Direction Similarity: Are all whales on same side?
       - All long = high risk
       - Mixed = lower risk
    
    3. Top-N Concentration: % from top N whales
       - >60% from top 5 = very crowded
    
    Professional Insight:
    - Crowding killed many quant funds in 2007, 2020
    - First to exit gets best price, last gets worst
    - Reduce size in crowded trades
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize the crowding detector.
        
        Args:
            session: Database session for querying positions
        """
        self.session = session
        self.logger = logger
    
    async def calculate_crowding_score(
        self,
        market_id: str,
        min_whale_count: int = 3
    ) -> CrowdingScore:
        """
        Calculate crowding score for a market.
        
        Args:
            market_id: Market to analyze
            min_whale_count: Minimum whales required for analysis
            
        Returns:
            CrowdingScore with risk metrics
        """
        # Get all whale positions in this market
        whales = await self._get_whale_positions(market_id)
        
        if len(whales) < min_whale_count:
            self.logger.debug(
                "insufficient_whales_for_crowding",
                market_id=market_id,
                whale_count=len(whales),
                min_required=min_whale_count
            )
            return CrowdingScore(
                score=0.0,
                risk_level='LOW',
                whale_count=len(whales),
                hhi=0.0,
                direction_ratio=0.0,
                top5_concentration=0.0,
                largest_position_pct=0.0
            )
        
        # Calculate metrics
        total_volume = sum(w.volume for w in whales)
        
        if total_volume == 0:
            return CrowdingScore(
                score=0.0,
                risk_level='LOW',
                whale_count=len(whales),
                hhi=0.0,
                direction_ratio=0.0,
                top5_concentration=0.0,
                largest_position_pct=0.0
            )
        
        # Metric 1: HHI (concentration)
        market_shares = [float(w.volume / total_volume) for w in whales]
        hhi = sum(share ** 2 for share in market_shares)
        
        # Metric 2: Direction similarity
        # Are all whales on same side?
        long_volume = sum(w.volume for w in whales if w.direction == 'LONG')
        long_ratio = float(long_volume / total_volume)
        # Convert to 0-1 scale where 0.5 = balanced, 1 = all same side
        direction_ratio = abs(long_ratio - 0.5) * 2
        
        # Metric 3: Top 5 concentration
        sorted_whales = sorted(whales, key=lambda w: w.volume, reverse=True)
        top5_volume = sum(w.volume for w in sorted_whales[:5])
        top5_concentration = float(top5_volume / total_volume)
        
        # Metric 4: Largest position
        largest_position_pct = float(sorted_whales[0].volume / total_volume) if whales else 0.0
        
        # Composite crowding score
        # Weight: HHI 30%, direction 30%, top5 25%, largest 15%
        crowding_score = (
            hhi * 0.30 +
            direction_ratio * 0.30 +
            top5_concentration * 0.25 +
            largest_position_pct * 0.15
        )
        
        # Risk level thresholds based on quant best practices
        if crowding_score > 0.7:
            risk_level = 'HIGH'  # Very crowded, dangerous
        elif crowding_score > 0.4:
            risk_level = 'MODERATE'  # Some crowding
        else:
            risk_level = 'LOW'  # Well distributed
        
        self.logger.info(
            "crowding_score_calculated",
            market_id=market_id,
            score=f"{crowding_score:.3f}",
            risk_level=risk_level,
            whale_count=len(whales),
            hhi=f"{hhi:.3f}",
            direction_ratio=f"{direction_ratio:.3f}"
        )
        
        return CrowdingScore(
            score=crowding_score,
            risk_level=risk_level,
            whale_count=len(whales),
            hhi=hhi,
            direction_ratio=direction_ratio,
            top5_concentration=top5_concentration,
            largest_position_pct=largest_position_pct
        )
    
    @staticmethod
    def compute_from_positions(
        positions: List[WhalePosition],
        min_whale_count: int = 3,
    ) -> CrowdingScore:
        """Pure computation from pre-loaded whale positions. No DB access.

        This is the batch-friendly version of calculate_crowding_score().
        Used when whale positions have been pre-fetched by a batch query
        across all markets.

        Args:
            positions: Pre-loaded whale positions for a single market.
            min_whale_count: Minimum whales required for analysis.

        Returns:
            CrowdingScore with risk metrics.
        """
        if len(positions) < min_whale_count:
            return CrowdingScore(
                score=0.0,
                risk_level="LOW",
                whale_count=len(positions),
                hhi=0.0,
                direction_ratio=0.0,
                top5_concentration=0.0,
                largest_position_pct=0.0,
            )

        total_volume = sum(w.volume for w in positions)

        if total_volume == 0:
            return CrowdingScore(
                score=0.0,
                risk_level="LOW",
                whale_count=len(positions),
                hhi=0.0,
                direction_ratio=0.0,
                top5_concentration=0.0,
                largest_position_pct=0.0,
            )

        # Metric 1: HHI (concentration)
        market_shares = [float(w.volume / total_volume) for w in positions]
        hhi = sum(share ** 2 for share in market_shares)

        # Metric 2: Direction similarity
        long_volume = sum(w.volume for w in positions if w.direction == "LONG")
        long_ratio = float(long_volume / total_volume)
        direction_ratio = abs(long_ratio - 0.5) * 2

        # Metric 3: Top 5 concentration
        sorted_positions = sorted(positions, key=lambda w: w.volume, reverse=True)
        top5_volume = sum(w.volume for w in sorted_positions[:5])
        top5_concentration = float(top5_volume / total_volume)

        # Metric 4: Largest position
        largest_position_pct = float(sorted_positions[0].volume / total_volume)

        # Composite: HHI 30%, direction 30%, top5 25%, largest 15%
        crowding_score = (
            hhi * 0.30
            + direction_ratio * 0.30
            + top5_concentration * 0.25
            + largest_position_pct * 0.15
        )

        if crowding_score > 0.7:
            risk_level = "HIGH"
        elif crowding_score > 0.4:
            risk_level = "MODERATE"
        else:
            risk_level = "LOW"

        return CrowdingScore(
            score=crowding_score,
            risk_level=risk_level,
            whale_count=len(positions),
            hhi=hhi,
            direction_ratio=direction_ratio,
            top5_concentration=top5_concentration,
            largest_position_pct=largest_position_pct,
        )

    async def _get_whale_positions(
        self,
        market_id: str
    ) -> List[WhalePosition]:
        """Get current whale positions in a market.

        .. deprecated::
            For factor calculations, use ``compute_from_positions()`` with
            batch-loaded data from ``FactorCalculationService._batch_load_whale_data()``.
            This per-market query has an N+1 correlated subquery on
            whale_position_snapshots and should only be used by non-factor callers
            (e.g. ``should_reduce_position``, ``get_crowding_trend``).

        Args:
            market_id: Market to query

        Returns:
            List of whale positions
        """
        warnings.warn(
            "CrowdingDetector._get_whale_positions() issues a per-market correlated "
            "subquery on whale_position_snapshots. For factor calculations, use "
            "compute_from_positions() with batch-loaded data instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        query = text("""
            SELECT
                tp.trader_id,
                tma.total_volume,
                COALESCE(tma.total_volume / NULLIF(tma.total_trades, 0), 0) as avg_position_value,
                tma.last_trade_timestamp as last_activity,
                -- Direction from latest snapshot (normalized: sum shares for market)
                (
                    SELECT
                        CASE
                            WHEN COALESCE(SUM(wps2.shares), 0) > 0 THEN 'LONG'
                            ELSE 'SHORT'
                        END
                    FROM whale_position_snapshots wps2
                    WHERE wps2.whale_address = tp.trader_id
                      AND wps2.market_id = :market_id
                      AND wps2.snapshot_timestamp = (
                        SELECT MAX(snapshot_timestamp) FROM whale_position_snapshots
                        WHERE whale_address = tp.trader_id
                      )
                ) AS direction
            FROM trader_profiles tp
            JOIN trader_market_activity tma ON tp.trader_id = tma.trader_id
            WHERE tma.market_id = :market_id
              AND tp.trader_tier = 'whale'
              AND tp.api_last_updated > NOW() - INTERVAL '7 days'
              AND tma.last_trade_timestamp > NOW() - INTERVAL '30 days'
              AND tma.total_volume > 0
        """)
        
        result = await self.session.execute(query, {"market_id": market_id})
        rows = result.fetchall()
        
        positions = []
        for row in rows:
            if row.direction:  # Only include if we can determine direction
                positions.append(WhalePosition(
                    trader_id=row.trader_id,
                    volume=Decimal(str(row.total_volume)),
                    position_size=Decimal(str(row.avg_position_value)),
                    direction=row.direction,
                    entry_time=row.last_activity
                ))
        
        return positions
    
    async def get_crowding_factor(
        self,
        market_id: str
    ) -> Optional[float]:
        """
        Get crowding risk as a factor (0-1) for factor analysis.
        
        This is the main method used by FactorCalculator.
        Higher values = more crowded = higher risk.
        
        Args:
            market_id: Market to analyze
            
        Returns:
            Crowding factor or None if insufficient data
        """
        try:
            crowding = await self.calculate_crowding_score(market_id)
            
            if crowding.whale_count < 3:
                return None  # Not enough data
            
            return crowding.score
            
        except Exception as e:
            self.logger.error(
                "crowding_factor_calculation_failed",
                market_id=market_id,
                error=str(e)
            )
            return None
    
    async def should_reduce_position(
        self,
        market_id: str,
        threshold: float = 0.7
    ) -> tuple[bool, str]:
        """
        Determine if position should be reduced due to crowding.
        
        Professional quant risk management practice.
        
        Args:
            market_id: Market to check
            threshold: Crowding score threshold
            
        Returns:
            (should_reduce, reason) tuple
        """
        crowding = await self.calculate_crowding_score(market_id)
        
        if crowding.score > threshold:
            return True, f"HIGH_CROWDING: {crowding.score:.2f} (level: {crowding.risk_level})"
        
        # Additional checks
        if crowding.direction_ratio > 0.9:
            return True, f"EXTREME_HERDING: {crowding.direction_ratio:.2f} whales on same side"
        
        if crowding.largest_position_pct > 0.5:
            return True, f"WHALE_DOMINANCE: {crowding.largest_position_pct:.1%} from one whale"
        
        return False, "ACCEPTABLE_CROWDING"
    
    async def get_crowding_trend(
        self,
        market_id: str,
        lookback_days: int = 7
    ) -> List[CrowdingScore]:
        """
        Get historical crowding trend.
        
        Useful for detecting if market is becoming more/less crowded.
        
        Args:
            market_id: Market to analyze
            lookback_days: Days of history
            
        Returns:
            List of crowding scores over time
        """
        # This would require historical snapshots
        # For now, return current only
        current = await self.calculate_crowding_score(market_id)
        return [current]
    
    def interpret_crowding(
        self,
        crowding: CrowdingScore
    ) -> dict:
        """
        Interpret crowding score with actionable recommendations.
        
        Professional quant guidance.
        
        Args:
            crowding: Calculated crowding score
            
        Returns:
            Dictionary with interpretation and recommendations
        """
        if crowding.risk_level == 'HIGH':
            return {
                'interpretation': 'DANGEROUS_CROWDING',
                'recommendation': 'REDUCE_SIZE_BY_50%_OR_EXIT',
                'reasoning': f"{crowding.whale_count} whales, {crowding.direction_ratio:.1%} directional agreement",
                'liquidity_risk': 'HIGH',
                'exit_priority': 'URGENT'
            }
        
        elif crowding.risk_level == 'MODERATE':
            return {
                'interpretation': 'MODERATE_CROWDING',
                'recommendation': 'MONITOR_CLOSELY_REDUCE_SIZE_BY_25%',
                'reasoning': f"HHI={crowding.hhi:.2f}, top 5 have {crowding.top5_concentration:.1%}",
                'liquidity_risk': 'MODERATE',
                'exit_priority': 'MEDIUM'
            }
        
        else:
            return {
                'interpretation': 'ACCEPTABLE_CROWDING',
                'recommendation': 'NORMAL_POSITION_SIZING',
                'reasoning': 'Well-distributed whale participation',
                'liquidity_risk': 'LOW',
                'exit_priority': 'NORMAL'
            }
