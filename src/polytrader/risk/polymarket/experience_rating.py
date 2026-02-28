"""
Experience Rating System - Insurance-Style Edge Calibration.

Applies insurance actuarial concepts to prediction market edge estimation:
1. Experience Rating: Adjust edge estimates based on historical performance
2. Credibility Weighting: Blend experience with base rates using sample size
3. Category Modifiers: Adjust for category-specific performance

Key Concepts (from insurance):
- New risks use industry base rates
- Risks with history use experience-adjusted rates
- Credibility weighting determines blend
- Bühlmann credibility formula: Z = n / (n + k)

Applications:
- More accurate edge estimates
- Category-specific calibration
- Avoid overconfidence with small samples
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class ExperienceRating:
    """Insurance-style experience rating for markets/categories."""
    category: str
    timestamp: datetime
    
    # Edge estimates
    base_edge_estimate: float  # Industry/global base rate
    experience_edge: float  # Edge based on actual experience
    adjusted_edge: float  # Final blended edge
    
    # Credibility
    credibility_weight: float  # Z in Bühlmann formula (0-1)
    experience_modifier: float  # Actual/Expected ratio (0.5-2.0)
    
    # Sample size
    sample_size: int
    min_samples_for_full_credibility: int
    
    # Statistical measures
    variance_of_experience: Optional[float] = None
    standard_error: Optional[float] = None


@dataclass
class TradeResult:
    """Trade result for experience calculation."""
    market_id: str
    category: str
    expected_edge: float
    actual_return: float
    timestamp: datetime


class ExperienceRatingEngine:
    """
    Apply insurance-style experience rating to edge estimates.
    
    Insurance Analogy:
    - Premium = Edge estimate
    - Claims = Actual trading losses
    - Loss Ratio = Actual Returns / Expected Returns
    - Experience Modifier = Adjusts future premiums based on claims
    
    Implementation:
    1. Calculate base edge from global data
    2. Calculate experience edge from category history
    3. Use Bühlmann credibility to blend
    4. Constrain modifier to reasonable range
    
    Bühlmann Credibility Formula:
    Z = n / (n + k)
    where k is the credibility constant (default ~50)
    
    Adjusted Edge = Z * Experience + (1-Z) * Base
    """
    
    def __init__(
        self,
        session: AsyncSession,
        min_trades_for_credibility: int = 50,
        max_credibility_weight: float = 0.80,
        credibility_constant: float = 50.0,  # k in Bühlmann formula
        min_modifier: float = 0.50,  # Minimum experience modifier
        max_modifier: float = 2.00,  # Maximum experience modifier
    ):
        """
        Initialize the ExperienceRatingEngine.
        
        Args:
            session: Database session
            min_trades_for_credibility: Minimum trades for any credibility
            max_credibility_weight: Maximum Z (capped at 80%)
            credibility_constant: k in Bühlmann formula
            min_modifier: Minimum experience modifier
            max_modifier: Maximum experience modifier
        """
        self.session = session
        self.min_trades = min_trades_for_credibility
        self.max_credibility = max_credibility_weight
        self.credibility_constant = credibility_constant
        self.min_modifier = min_modifier
        self.max_modifier = max_modifier
        
        # Cache for base rates
        self._base_edge_cache: Dict[str, float] = {}
        
        self.logger = logger
    
    async def calculate_credibility_weight(
        self,
        sample_size: int
    ) -> float:
        """
        Calculate credibility weight using Bühlmann formula.
        
        Z = n / (n + k)
        
        where:
        - n = sample size (number of trades)
        - k = credibility constant (default 50)
        
        As n increases, Z approaches 1 (full credibility).
        With small n, Z is low (rely more on base rate).
        
        Args:
            sample_size: Number of historical trades
            
        Returns:
            Credibility weight Z (0 to max_credibility)
        """
        if sample_size < self.min_trades:
            return 0.0
        
        # Bühlmann formula
        z = sample_size / (sample_size + self.credibility_constant)
        
        # Cap at maximum credibility
        z = min(z, self.max_credibility)
        
        return z
    
    async def calculate_experience_modifier(
        self,
        category: str,
        lookback_days: int = 180
    ) -> float:
        """
        Calculate experience modifier based on actual vs. expected results.
        
        Modifier = Actual Edge / Expected Edge
        
        Capped at [min_modifier, max_modifier] to prevent extreme adjustments.
        
        Args:
            category: Market category
            lookback_days: Days of history to analyze
            
        Returns:
            Experience modifier (typically 0.5 to 2.0)
        """
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        
        # Get historical trade results for category
        query = text("""
            SELECT 
                COUNT(*) as trade_count,
                AVG(actual_pnl) as avg_actual_return,
                AVG(expected_edge) as avg_expected_edge
            FROM trade_results tr
            JOIN markets m ON tr.market_id = m.id
            WHERE m.category = :category
              AND tr.closed_at >= :cutoff_date
              AND tr.expected_edge IS NOT NULL
        """)
        
        result = await self.session.execute(query, {
            "category": category,
            "cutoff_date": cutoff_date
        })
        row = result.fetchone()
        
        if not row or row.trade_count < 10 or not row.avg_expected_edge:
            return 1.0  # No modification if insufficient data
        
        avg_actual = float(row.avg_actual_return or 0)
        avg_expected = float(row.avg_expected_edge)
        
        if avg_expected == 0:
            return 1.0
        
        # Calculate modifier
        modifier = avg_actual / avg_expected if avg_expected != 0 else 1.0
        
        # Clamp to acceptable range
        modifier = max(self.min_modifier, min(self.max_modifier, modifier))
        
        self.logger.info(
            "experience_modifier_calculated",
            category=category,
            modifier=modifier,
            actual=avg_actual,
            expected=avg_expected,
            sample_size=row.trade_count
        )
        
        return modifier
    
    async def get_base_edge_estimate(
        self,
        category: Optional[str] = None
    ) -> float:
        """
        Get base edge estimate (industry rate).
        
        This is the global or category-level average edge before
        experience adjustment.
        
        Args:
            category: Optional category filter
            
        Returns:
            Base edge estimate
        """
        cache_key = category or "global"
        
        if cache_key in self._base_edge_cache:
            return self._base_edge_cache[cache_key]
        
        # Calculate from all historical data
        query = text("""
            SELECT 
                AVG(expected_edge) as avg_edge,
                COUNT(*) as count
            FROM trade_results tr
            JOIN markets m ON tr.market_id = m.id
            WHERE tr.expected_edge IS NOT NULL
              AND (:category IS NULL OR m.category = :category)
        """)
        
        result = await self.session.execute(query, {"category": category})
        row = result.fetchone()
        
        if row and row.count >= 20:
            base_edge = float(row.avg_edge or 0.02)
        else:
            # Default base edge if insufficient data
            base_edge = 0.02  # 2% default
        
        # Cache for performance
        self._base_edge_cache[cache_key] = base_edge
        
        return base_edge
    
    async def get_adjusted_edge(
        self,
        category: str,
        raw_edge: float
    ) -> ExperienceRating:
        """
        Get experience-adjusted edge for a category.
        
        Uses credibility-weighted blend of:
        - Base edge (industry rate)
        - Experience edge (category-specific)
        
        Adjusted = Z * Experience + (1-Z) * Base
        
        Args:
            category: Market category
            raw_edge: Raw edge estimate before adjustment
            
        Returns:
            ExperienceRating with adjusted edge
        """
        # Get sample size
        sample_size = await self._get_category_sample_size(category)
        
        # Calculate credibility weight
        z = await self.calculate_credibility_weight(sample_size)
        
        # Get base edge
        base_edge = await self.get_base_edge_estimate(category)
        
        # Get experience modifier
        modifier = await self.calculate_experience_modifier(category)
        
        # Calculate experience edge
        experience_edge = raw_edge * modifier
        
        # Blend using credibility weighting
        adjusted_edge = z * experience_edge + (1 - z) * base_edge
        
        # Calculate variance for confidence interval
        variance = await self._calculate_experience_variance(category)
        
        result = ExperienceRating(
            category=category,
            timestamp=datetime.now(timezone.utc),
            base_edge_estimate=base_edge,
            experience_edge=experience_edge,
            adjusted_edge=adjusted_edge,
            credibility_weight=z,
            experience_modifier=modifier,
            sample_size=sample_size,
            min_samples_for_full_credibility=int(self.credibility_constant * 4),
            variance_of_experience=variance,
            standard_error=variance ** 0.5 if variance else None
        )
        
        self.logger.info(
            "experience_rating_calculated",
            category=category,
            base=base_edge,
            experience=experience_edge,
            adjusted=adjusted_edge,
            credibility=z,
            modifier=modifier
        )
        
        return result
    
    async def _get_category_sample_size(
        self,
        category: str,
        lookback_days: int = 365
    ) -> int:
        """Get number of trades in category."""
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        
        query = text("""
            SELECT COUNT(*) as count
            FROM trade_results tr
            JOIN markets m ON tr.market_id = m.id
            WHERE m.category = :category
              AND tr.closed_at >= :cutoff_date
        """)
        
        result = await self.session.execute(query, {
            "category": category,
            "cutoff_date": cutoff_date
        })
        row = result.fetchone()
        
        return int(row.count) if row else 0
    
    async def _calculate_experience_variance(
        self,
        category: str,
        lookback_days: int = 180
    ) -> Optional[float]:
        """Calculate variance of experience returns."""
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        
        query = text("""
            SELECT VARIANCE(actual_pnl) as variance
            FROM trade_results tr
            JOIN markets m ON tr.market_id = m.id
            WHERE m.category = :category
              AND tr.closed_at >= :cutoff_date
        """)
        
        result = await self.session.execute(query, {
            "category": category,
            "cutoff_date": cutoff_date
        })
        row = result.fetchone()
        
        return float(row.variance) if row and row.variance else None
    
    async def get_all_category_ratings(self) -> Dict[str, ExperienceRating]:
        """Get experience ratings for all categories."""
        # Get list of categories
        query = text("""
            SELECT DISTINCT category
            FROM markets
            WHERE category IS NOT NULL
        """)
        
        result = await self.session.execute(query)
        categories = [row.category for row in result.fetchall()]
        
        ratings = {}
        for category in categories:
            rating = await self.get_adjusted_edge(category, raw_edge=0.02)
            ratings[category] = rating
        
        return ratings
