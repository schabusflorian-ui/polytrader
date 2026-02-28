"""
Resolution tracking repository for historical market outcomes.

Tracks resolved markets and calculates category-specific statistics
for probability estimation and strategy calibration.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import and_, func, desc
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger
from polytrader.data.storage.models import MarketModel, OutcomeModel
from polytrader.data.storage.database import Database

logger = get_logger(__name__)


class ResolutionStatistics:
    """Statistics for a category or market type."""
    
    def __init__(
        self,
        category: str,
        total_resolutions: int,
        winning_outcomes: dict[str, int],
        avg_final_price: float,
        avg_price_at_minus_24h: Optional[float] = None,
        avg_price_at_minus_1h: Optional[float] = None,
    ):
        self.category = category
        self.total_resolutions = total_resolutions
        self.winning_outcomes = winning_outcomes
        self.avg_final_price = avg_final_price
        self.avg_price_at_minus_24h = avg_price_at_minus_24h
        self.avg_price_at_minus_1h = avg_price_at_minus_1h
    
    @property
    def win_rate(self) -> float:
        """Overall win rate (if binary outcomes)."""
        if not self.winning_outcomes or self.total_resolutions == 0:
            return 0.5  # Default to 50% for unknown
        
        # For binary markets, get the "Yes" or first outcome win rate
        # This is a simplification - real implementation should be more sophisticated
        total_wins = sum(self.winning_outcomes.values())
        if total_wins == 0:
            return 0.5
        
        return list(self.winning_outcomes.values())[0] / self.total_resolutions if self.total_resolutions > 0 else 0.5
    
    def __repr__(self) -> str:
        return (
            f"ResolutionStatistics(category='{self.category}', "
            f"total={self.total_resolutions}, win_rate={self.win_rate:.2%})"
        )


class ResolutionRepository:
    """Repository for accessing and analyzing market resolution data."""
    
    def __init__(self, database: Database):
        """Initialize resolution repository.
        
        Args:
            database: Database instance.
        """
        self.database = database
    
    def get_resolved_markets(
        self,
        category: Optional[str] = None,
        min_date: Optional[datetime] = None,
        max_date: Optional[datetime] = None,
        limit: Optional[int] = None,
    ) -> list[MarketModel]:
        """Get resolved markets with optional filters.
        
        Args:
            category: Filter by category (exact match or LIKE pattern).
            min_date: Minimum resolution date.
            max_date: Maximum resolution date.
            limit: Maximum number of results.
        
        Returns:
            List of resolved MarketModel instances.
        """
        with self.database.session() as session:
            query = session.query(MarketModel).filter(
                MarketModel.resolved_outcome_id.isnot(None)
            )
            
            if category:
                if "%" in category:
                    query = query.filter(MarketModel.category.like(category))
                else:
                    query = query.filter(MarketModel.category == category)
            
            if min_date:
                query = query.filter(MarketModel.resolution_date >= min_date)
            
            if max_date:
                query = query.filter(MarketModel.resolution_date <= max_date)
            
            query = query.order_by(desc(MarketModel.resolution_date))
            
            if limit:
                query = query.limit(limit)
            
            results = query.all()
            
            logger.info(
                "fetched_resolved_markets",
                category=category,
                count=len(results),
                min_date=min_date,
                max_date=max_date,
            )
            
            return results
    
    def get_category_statistics(
        self,
        category: str,
        min_date: Optional[datetime] = None,
        lookback_days: int = 90,
    ) -> Optional[ResolutionStatistics]:
        """Get resolution statistics for a category.
        
        Args:
            category: Market category (supports wildcards with %).
            min_date: Minimum resolution date (overrides lookback_days).
            lookback_days: Number of days to look back (default 90).
        
        Returns:
            ResolutionStatistics or None if no data.
        """
        if min_date is None:
            min_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        
        with self.database.session() as session:
            # Get resolved markets in category
            query = session.query(
                MarketModel.id,
                MarketModel.resolved_outcome_id,
                MarketModel.category,
                MarketModel.resolution_date,
            ).filter(
                and_(
                    MarketModel.resolved_outcome_id.isnot(None),
                    MarketModel.resolution_date >= min_date,
                )
            )
            
            if "%" in category:
                query = query.filter(MarketModel.category.like(category))
            else:
                query = query.filter(MarketModel.category == category)
            
            markets = query.all()
            
            if not markets:
                logger.debug(
                    "no_resolved_markets_found",
                    category=category,
                    min_date=min_date,
                )
                return None
            
            # Count winning outcomes
            winning_outcomes: dict[str, int] = {}
            final_prices = []
            
            for market in markets:
                # Get the winning outcome
                outcome = session.query(OutcomeModel).filter(
                    OutcomeModel.id == market.resolved_outcome_id
                ).first()
                
                if outcome:
                    outcome_name = outcome.name
                    winning_outcomes[outcome_name] = winning_outcomes.get(outcome_name, 0) + 1
                    
                    if outcome.resolved_price:
                        final_prices.append(float(outcome.resolved_price))
            
            avg_final_price = sum(final_prices) / len(final_prices) if final_prices else 0.5
            
            stats = ResolutionStatistics(
                category=category,
                total_resolutions=len(markets),
                winning_outcomes=winning_outcomes,
                avg_final_price=avg_final_price,
            )
            
            logger.info(
                "calculated_category_statistics",
                category=category,
                total_resolutions=stats.total_resolutions,
                win_rate=stats.win_rate,
                avg_final_price=avg_final_price,
            )
            
            return stats
    
    def get_all_category_statistics(
        self,
        min_resolutions: int = 10,
        lookback_days: int = 90,
    ) -> dict[str, ResolutionStatistics]:
        """Get statistics for all categories with sufficient data.
        
        Args:
            min_resolutions: Minimum number of resolutions required.
            lookback_days: Number of days to look back.
        
        Returns:
            Dictionary mapping category to ResolutionStatistics.
        """
        min_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        
        with self.database.session() as session:
            # Get categories with resolution counts
            category_counts = session.query(
                MarketModel.category,
                func.count(MarketModel.id).label('count')
            ).filter(
                and_(
                    MarketModel.resolved_outcome_id.isnot(None),
                    MarketModel.resolution_date >= min_date,
                    MarketModel.category.isnot(None),
                )
            ).group_by(
                MarketModel.category
            ).having(
                func.count(MarketModel.id) >= min_resolutions
            ).all()
            
            logger.info(
                "found_categories_with_resolutions",
                categories=len(category_counts),
                min_resolutions=min_resolutions,
            )
            
            # Get statistics for each category
            stats_by_category = {}
            for category, count in category_counts:
                stats = self.get_category_statistics(
                    category=category,
                    min_date=min_date,
                )
                if stats:
                    stats_by_category[category] = stats
            
            return stats_by_category
    
    def track_resolution(
        self,
        market_id: str,
        outcome_id: str,
        resolution_date: Optional[datetime] = None,
    ) -> bool:
        """Track a market resolution.
        
        Updates the market's resolved_outcome_id and resolution_date,
        and sets the outcome's is_winning flag.
        
        Args:
            market_id: Market ID.
            outcome_id: Winning outcome ID.
            resolution_date: Resolution timestamp (defaults to now).
        
        Returns:
            True if successful, False otherwise.
        """
        if resolution_date is None:
            resolution_date = datetime.now(timezone.utc)
        
        with self.database.session() as session:
            try:
                # Update market
                market = session.query(MarketModel).filter(
                    MarketModel.id == market_id
                ).first()
                
                if not market:
                    logger.error("market_not_found", market_id=market_id)
                    return False
                
                market.resolved_outcome_id = outcome_id
                market.resolution_date = resolution_date
                market.status = "resolved"
                
                # Update outcomes
                outcomes = session.query(OutcomeModel).filter(
                    OutcomeModel.market_id == market_id
                ).all()
                
                for outcome in outcomes:
                    if outcome.id == outcome_id:
                        outcome.is_winning = True
                        outcome.resolved_price = Decimal("1.0")
                    else:
                        outcome.is_winning = False
                        outcome.resolved_price = Decimal("0.0")
                
                session.commit()
                
                logger.info(
                    "tracked_resolution",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    resolution_date=resolution_date,
                )
                
                return True
                
            except Exception as e:
                session.rollback()
                logger.error(
                    "failed_to_track_resolution",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    error=str(e),
                )
                return False
    
    def get_similar_market_outcomes(
        self,
        market_id: str,
        similarity_threshold: float = 0.7,
        limit: int = 10,
    ) -> list[tuple[MarketModel, OutcomeModel, float]]:
        """Find similar resolved markets and their outcomes.
        
        This is a placeholder for more sophisticated similarity matching
        (e.g., using NLP embeddings, category matching, etc.).
        
        Args:
            market_id: Reference market ID.
            similarity_threshold: Minimum similarity score (0-1).
            limit: Maximum number of results.
        
        Returns:
            List of (market, outcome, similarity_score) tuples.
        """
        with self.database.session() as session:
            # Get reference market
            ref_market = session.query(MarketModel).filter(
                MarketModel.id == market_id
            ).first()
            
            if not ref_market:
                return []
            
            # Simple similarity: same category
            similar_markets = session.query(MarketModel).filter(
                and_(
                    MarketModel.id != market_id,
                    MarketModel.category == ref_market.category,
                    MarketModel.resolved_outcome_id.isnot(None),
                )
            ).limit(limit).all()
            
            results = []
            for market in similar_markets:
                # Get winning outcome
                outcome = session.query(OutcomeModel).filter(
                    OutcomeModel.id == market.resolved_outcome_id
                ).first()
                
                if outcome:
                    # Placeholder similarity score (would use NLP in production)
                    similarity = 1.0 if market.category == ref_market.category else 0.5
                    results.append((market, outcome, similarity))
            
            logger.debug(
                "found_similar_markets",
                market_id=market_id,
                count=len(results),
            )
            
            return results
    
    def get_resolution_count(self) -> int:
        """Get total count of resolved markets.
        
        Returns:
            Total number of resolved markets in database.
        """
        with self.database.session() as session:
            count = session.query(func.count(MarketModel.id)).filter(
                MarketModel.resolved_outcome_id.isnot(None)
            ).scalar()
            
            return count or 0
    
    def get_recent_resolutions(
        self,
        hours: int = 24,
        limit: int = 100,
    ) -> list[MarketModel]:
        """Get markets resolved in the last N hours.
        
        Args:
            hours: Number of hours to look back.
            limit: Maximum number of results.
        
        Returns:
            List of recently resolved markets.
        """
        since = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        with self.database.session() as session:
            markets = session.query(MarketModel).filter(
                and_(
                    MarketModel.resolved_outcome_id.isnot(None),
                    MarketModel.resolution_date >= since,
                )
            ).order_by(
                desc(MarketModel.resolution_date)
            ).limit(limit).all()
            
            logger.info(
                "fetched_recent_resolutions",
                hours=hours,
                count=len(markets),
            )
            
            return markets
