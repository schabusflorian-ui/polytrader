"""
Underwriting Cycle Detector - Detect Market Cycle Phases.

Applies insurance underwriting cycle concepts to prediction markets:
- Hard Market: Wide spreads, high edge available (like hard insurance market)
- Soft Market: Tight spreads, no edge (like soft insurance market)

In insurance:
- Hard market: Premiums high, underwriting profitable, capacity scarce
- Soft market: Premiums low, underwriting unprofitable, excess capacity

In prediction markets:
- Hard market: Wide spreads, inefficient pricing, edge available
- Soft market: Tight spreads, efficient pricing, limited edge

Applications:
- Increase exposure during hard markets
- Reduce exposure during soft markets
- Time market entry/exit with cycle
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Literal, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class CyclePhase:
    """Market cycle phase assessment."""
    phase: Literal["HARD", "SOFT", "NEUTRAL"]
    intensity: float  # 0-1, how pronounced is the phase
    
    # Duration
    phase_start_date: Optional[datetime] = None
    expected_duration_days: int = 30
    
    # Opportunities
    opportunities: List[str] = None  # Market categories with opportunities
    
    # Evidence
    avg_spread: float = 0.0
    avg_edge: float = 0.0
    competition_level: float = 0.0  # 0-1, how competitive


@dataclass
class CategoryCycle:
    """Cycle phase for a specific category."""
    category: str
    timestamp: datetime
    
    phase: Literal["HARD", "SOFT", "NEUTRAL"]
    intensity: float
    
    # Metrics
    current_avg_spread: float
    historical_avg_spread: float
    spread_percentile: float  # Current spread vs. historical
    
    current_edge: float
    historical_avg_edge: float
    edge_percentile: float
    
    # Recommendation
    opportunity_score: float  # 0-1, how good is the opportunity


class UnderwritingCycleDetector:
    """
    Detect underwriting cycles in prediction markets.
    
    Hard Market Indicators:
    - Wide average spreads
    - Positive historical edge
    - Low competition (few sophisticated players)
    - High profit potential
    
    Soft Market Indicators:
    - Tight spreads
    - Zero or negative edge
    - High competition
    - Limited profit potential
    
    Detection Method:
    1. Track spread history by category
    2. Track edge history by category
    3. Compare current to historical
    4. Classify phase and intensity
    """
    
    # Spread percentile thresholds
    HARD_SPREAD_PERCENTILE = 70  # Above 70th percentile = hard
    SOFT_SPREAD_PERCENTILE = 30  # Below 30th percentile = soft
    
    # Edge thresholds
    HARD_EDGE_THRESHOLD = 0.02  # 2% edge = hard market
    SOFT_EDGE_THRESHOLD = 0.005  # 0.5% edge = soft market
    
    def __init__(
        self,
        session: AsyncSession,
        historical_window_days: int = 180,
        analysis_window_days: int = 30,
    ):
        """
        Initialize the UnderwritingCycleDetector.
        
        Args:
            session: Database session
            historical_window_days: Days of history for baseline
            analysis_window_days: Recent days for current assessment
        """
        self.session = session
        self.historical_window_days = historical_window_days
        self.analysis_window_days = analysis_window_days
        self.logger = logger
    
    async def detect_cycle_phase(
        self,
        category: Optional[str] = None
    ) -> CyclePhase:
        """
        Detect current cycle phase for a category or overall market.
        
        Args:
            category: Optional category filter
            
        Returns:
            CyclePhase with current market assessment
        """
        # Get spread metrics
        spread_metrics = await self._get_spread_metrics(category)
        
        # Get edge metrics
        edge_metrics = await self._get_edge_metrics(category)
        
        # Get competition metrics
        competition = await self._get_competition_metrics(category)
        
        # Determine phase
        phase, intensity = self._classify_phase(
            spread_metrics, edge_metrics, competition
        )
        
        # Get categories with opportunities (if overall)
        opportunities = []
        if not category:
            opportunities = await self._find_opportunity_categories()
        
        return CyclePhase(
            phase=phase,
            intensity=intensity,
            phase_start_date=None,  # Would need historical tracking
            expected_duration_days=30,
            opportunities=opportunities or [],
            avg_spread=spread_metrics.get("current_avg", 0),
            avg_edge=edge_metrics.get("current_avg", 0),
            competition_level=competition
        )
    
    async def _get_spread_metrics(
        self,
        category: Optional[str]
    ) -> Dict[str, float]:
        """Get spread metrics for phase detection."""
        # Historical average
        historical_cutoff = datetime.now(timezone.utc) - timedelta(days=self.historical_window_days)
        recent_cutoff = datetime.now(timezone.utc) - timedelta(days=self.analysis_window_days)
        
        params = {"historical_cutoff": historical_cutoff, "recent_cutoff": recent_cutoff}
        category_filter = ""
        if category:
            category_filter = "AND m.category = :category"
            params["category"] = category
        
        query = text(f"""
            WITH spreads AS (
                SELECT 
                    os.spread,
                    os.timestamp,
                    CASE WHEN os.timestamp >= :recent_cutoff THEN 'recent' ELSE 'historical' END as period
                FROM orderbook_snapshots os
                JOIN markets m ON os.market_id = m.id
                WHERE os.timestamp >= :historical_cutoff
                  {category_filter}
            )
            SELECT 
                AVG(CASE WHEN period = 'recent' THEN spread END) as recent_avg,
                AVG(CASE WHEN period = 'historical' THEN spread END) as historical_avg,
                PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY spread) as median_spread
            FROM spreads
        """)
        
        result = await self.session.execute(query, params)
        row = result.fetchone()
        
        if not row:
            return {"current_avg": 0.01, "historical_avg": 0.01, "percentile": 50}
        
        recent = float(row.recent_avg or 0.01)
        historical = float(row.historical_avg or 0.01)
        
        # Calculate percentile of current vs historical
        percentile = 50.0
        if historical > 0:
            percentile = (recent / historical) * 50  # Simple scaling
        
        return {
            "current_avg": recent,
            "historical_avg": historical,
            "percentile": min(100, max(0, percentile))
        }
    
    async def _get_edge_metrics(
        self,
        category: Optional[str]
    ) -> Dict[str, float]:
        """Get edge metrics for phase detection."""
        recent_cutoff = datetime.now(timezone.utc) - timedelta(days=self.analysis_window_days)
        historical_cutoff = datetime.now(timezone.utc) - timedelta(days=self.historical_window_days)
        
        params = {"historical_cutoff": historical_cutoff, "recent_cutoff": recent_cutoff}
        category_filter = ""
        if category:
            category_filter = "AND m.category = :category"
            params["category"] = category
        
        query = text(f"""
            SELECT 
                AVG(CASE WHEN tr.closed_at >= :recent_cutoff THEN tr.actual_pnl / NULLIF(tr.position_size, 0) END) as recent_edge,
                AVG(tr.actual_pnl / NULLIF(tr.position_size, 0)) as historical_edge
            FROM trade_results tr
            JOIN markets m ON tr.market_id = m.id
            WHERE tr.closed_at >= :historical_cutoff
              {category_filter}
        """)
        
        result = await self.session.execute(query, params)
        row = result.fetchone()
        
        if not row:
            return {"current_avg": 0.01, "historical_avg": 0.01}
        
        return {
            "current_avg": float(row.recent_edge or 0),
            "historical_avg": float(row.historical_edge or 0)
        }
    
    async def _get_competition_metrics(
        self,
        category: Optional[str]
    ) -> float:
        """
        Get competition level (0-1, higher = more competitive).
        
        Based on:
        - Number of active traders
        - Bot activity level
        - Spread tightness
        """
        recent_cutoff = datetime.now(timezone.utc) - timedelta(days=7)
        
        params = {"recent_cutoff": recent_cutoff}
        category_filter = ""
        if category:
            category_filter = "AND m.category = :category"
            params["category"] = category
        
        query = text(f"""
            SELECT 
                COUNT(DISTINCT t.trader_address) as active_traders,
                AVG(os.spread) as avg_spread
            FROM trades t
            JOIN markets m ON t.market_id = m.id
            LEFT JOIN orderbook_snapshots os ON t.market_id = os.market_id
            WHERE t.timestamp >= :recent_cutoff
              {category_filter}
        """)
        
        result = await self.session.execute(query, params)
        row = result.fetchone()
        
        if not row:
            return 0.5  # Default medium competition
        
        traders = row.active_traders or 0
        spread = float(row.avg_spread or 0.02)
        
        # More traders + tighter spreads = more competition
        trader_score = min(traders / 100, 1.0)  # 100 traders = max
        spread_score = 1 - min(spread / 0.05, 1.0)  # Tighter spread = higher score
        
        competition = (trader_score * 0.6 + spread_score * 0.4)
        
        return competition
    
    def _classify_phase(
        self,
        spread_metrics: Dict[str, float],
        edge_metrics: Dict[str, float],
        competition: float
    ) -> tuple[Literal["HARD", "SOFT", "NEUTRAL"], float]:
        """Classify market phase and intensity."""
        # Score components (higher = more "hard")
        spread_score = spread_metrics.get("percentile", 50) / 100
        edge_score = 0.5
        
        current_edge = edge_metrics.get("current_avg", 0)
        if current_edge >= self.HARD_EDGE_THRESHOLD:
            edge_score = 0.8 + (current_edge - self.HARD_EDGE_THRESHOLD) * 5
        elif current_edge <= self.SOFT_EDGE_THRESHOLD:
            edge_score = 0.2 - (self.SOFT_EDGE_THRESHOLD - current_edge) * 10
        
        edge_score = max(0, min(1, edge_score))
        
        # Competition inverts (low competition = hard market)
        competition_score = 1 - competition
        
        # Combined score
        combined = (
            spread_score * 0.3 +
            edge_score * 0.5 +
            competition_score * 0.2
        )
        
        # Classify
        if combined >= 0.60:
            phase: Literal["HARD", "SOFT", "NEUTRAL"] = "HARD"
            intensity = (combined - 0.6) / 0.4  # 0.6-1.0 -> 0-1
        elif combined <= 0.40:
            phase = "SOFT"
            intensity = (0.4 - combined) / 0.4  # 0.4-0 -> 0-1
        else:
            phase = "NEUTRAL"
            intensity = 1 - abs(combined - 0.5) / 0.1  # Closer to 0.5 = higher intensity
        
        intensity = max(0, min(1, intensity))
        
        return phase, intensity
    
    async def _find_opportunity_categories(self) -> List[str]:
        """Find categories currently in hard market phase."""
        # Get all categories
        query = text("""
            SELECT DISTINCT category
            FROM markets
            WHERE category IS NOT NULL
              AND status = 'open'
        """)
        
        result = await self.session.execute(query)
        categories = [row.category for row in result.fetchall()]
        
        opportunities = []
        for category in categories:
            phase = await self.detect_cycle_phase(category)
            if phase.phase == "HARD" and phase.intensity > 0.3:
                opportunities.append(category)
        
        return opportunities
    
    async def get_category_cycle(
        self,
        category: str
    ) -> CategoryCycle:
        """Get detailed cycle analysis for a category."""
        phase = await self.detect_cycle_phase(category)
        spread_metrics = await self._get_spread_metrics(category)
        edge_metrics = await self._get_edge_metrics(category)
        
        # Calculate percentiles
        spread_percentile = spread_metrics.get("percentile", 50)
        
        edge_percentile = 50.0
        if edge_metrics.get("historical_avg", 0) != 0:
            edge_percentile = (
                edge_metrics.get("current_avg", 0) /
                edge_metrics.get("historical_avg", 1)
            ) * 50
        
        # Calculate opportunity score
        if phase.phase == "HARD":
            opportunity_score = 0.5 + phase.intensity * 0.5
        elif phase.phase == "SOFT":
            opportunity_score = 0.3 - phase.intensity * 0.2
        else:
            opportunity_score = 0.4
        
        return CategoryCycle(
            category=category,
            timestamp=datetime.now(timezone.utc),
            phase=phase.phase,
            intensity=phase.intensity,
            current_avg_spread=spread_metrics.get("current_avg", 0),
            historical_avg_spread=spread_metrics.get("historical_avg", 0),
            spread_percentile=spread_percentile,
            current_edge=edge_metrics.get("current_avg", 0),
            historical_avg_edge=edge_metrics.get("historical_avg", 0),
            edge_percentile=edge_percentile,
            opportunity_score=opportunity_score
        )
    
    async def forecast_cycle(
        self,
        current_phase: CyclePhase,
        category: str
    ) -> List[tuple[datetime, CyclePhase]]:
        """
        Forecast cycle transitions.
        
        Insurance cycles typically last 3-7 years.
        Prediction market cycles are much shorter (weeks to months).
        """
        # Simplified forecast - cycles tend to revert
        forecasts = []
        
        if current_phase.phase == "HARD":
            # Hard markets tend to soften as competition enters
            forecasts.append((
                datetime.now(timezone.utc) + timedelta(days=30),
                CyclePhase(
                    phase="NEUTRAL",
                    intensity=0.5,
                    expected_duration_days=30
                )
            ))
            forecasts.append((
                datetime.now(timezone.utc) + timedelta(days=60),
                CyclePhase(
                    phase="SOFT",
                    intensity=0.3,
                    expected_duration_days=30
                )
            ))
        elif current_phase.phase == "SOFT":
            # Soft markets tend to harden as players exit
            forecasts.append((
                datetime.now(timezone.utc) + timedelta(days=30),
                CyclePhase(
                    phase="NEUTRAL",
                    intensity=0.5,
                    expected_duration_days=30
                )
            ))
        
        return forecasts
