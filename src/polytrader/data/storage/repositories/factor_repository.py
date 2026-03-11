"""
Repository for factor analysis operations.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy import and_, desc
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger
from polytrader.data.storage.factor_models import (
    DailyFactorReturnModel,
    MarketFactorExposureModel,
    MarketFactorScoreModel,
    PortfolioFactorExposureModel,
)

logger = get_logger(__name__)


class FactorRepository:
    """Repository for factor analysis and market factor scores."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def save_market_factors(
        self,
        market_id: str,
        score_date: datetime,
        factors: Dict[str, Optional[float]],
        universe_size: Optional[int] = None,
        calculation_version: str = "1.0"
    ) -> MarketFactorScoreModel:
        """Save or update market factor scores.

        Args:
            market_id: Market ID
            score_date: Date of factor calculation
            factors: Dictionary of factor names to values
            universe_size: Number of markets in calculation
            calculation_version: Version of calculation methodology

        Returns:
            MarketFactorScoreModel: Saved factor scores
        """
        values = {
            "market_id": market_id,
            "score_date": score_date,
            "universe_size": universe_size,
            "calculation_version": calculation_version,
            "updated_at": datetime.now(timezone.utc),
        }
        
        # Add all factor values
        for factor_name, factor_value in factors.items():
            if hasattr(MarketFactorScoreModel, factor_name):
                values[factor_name] = factor_value
        
        stmt = insert(MarketFactorScoreModel).values(**values)
        
        # On conflict, update all factor values
        update_dict = {k: v for k, v in values.items() if k not in ["market_id", "score_date"]}
        stmt = stmt.on_conflict_do_update(
            constraint="market_factor_scores_unique",
            set_=update_dict
        )
        
        self.session.execute(stmt)
        self.session.flush()
        
        return self.get_market_factors(market_id, score_date)

    def get_market_factors(
        self,
        market_id: str,
        score_date: Optional[datetime] = None
    ) -> Optional[MarketFactorScoreModel]:
        """Get market factor scores.

        Args:
            market_id: Market ID
            score_date: Specific date to retrieve (None for latest)

        Returns:
            MarketFactorScoreModel or None if not found
        """
        query = self.session.query(MarketFactorScoreModel).filter(
            MarketFactorScoreModel.market_id == market_id
        )
        
        if score_date:
            query = query.filter(MarketFactorScoreModel.score_date == score_date)
        else:
            query = query.order_by(desc(MarketFactorScoreModel.score_date))
        
        return query.first()

    def get_latest_market_factors(
        self,
        market_id: str,
        max_age_hours: float = 2.0,
    ) -> Optional[MarketFactorScoreModel]:
        """Get most recent factor scores for a market if fresh.

        Used by market filter to retrieve pre-computed factors instead of
        calculating on-demand. Ensures factors are recent enough for trading.

        Args:
            market_id: Market ID to query
            max_age_hours: Maximum age in hours (default 2.0)

        Returns:
            MarketFactorScoreModel if found and fresh, else None
        """
        from datetime import timedelta

        cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)

        return (
            self.session.query(MarketFactorScoreModel)
            .filter(
                MarketFactorScoreModel.market_id == market_id,
                MarketFactorScoreModel.score_date >= cutoff
            )
            .order_by(desc(MarketFactorScoreModel.score_date))
            .first()
        )

    def get_latest_market_factors_batch(
        self,
        market_ids: List[str],
        max_age_hours: float = 2.0,
    ) -> Dict[str, MarketFactorScoreModel]:
        """Get latest factors for multiple markets in one query.

        Optimized batch query that replaces N individual queries with a single
        query. Returns the most recent factor scores for each market if they
        are within the freshness window.

        Args:
            market_ids: List of market IDs to query
            max_age_hours: Maximum age in hours (default 2.0)

        Returns:
            Dictionary mapping market_id to MarketFactorScoreModel
        """
        from datetime import timedelta

        if not market_ids:
            return {}

        cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)

        # Fetch all recent factors in a single query
        results = (
            self.session.query(MarketFactorScoreModel)
            .filter(
                MarketFactorScoreModel.market_id.in_(market_ids),
                MarketFactorScoreModel.score_date >= cutoff
            )
            .all()
        )

        # Dedupe - keep latest per market
        by_market: Dict[str, MarketFactorScoreModel] = {}
        for r in results:
            if r.market_id not in by_market or r.score_date > by_market[r.market_id].score_date:
                by_market[r.market_id] = r

        # Temporarily at WARNING for production diagnosis of factor coverage gap
        log_fn = logger.warning if len(by_market) < len(market_ids) * 0.5 else logger.debug
        log_fn(
            "batch_factor_lookup_completed",
            requested=len(market_ids),
            found=len(by_market),
            raw_rows=len(results),
            max_age_hours=max_age_hours,
            cutoff=cutoff.isoformat(),
            sample_requested=market_ids[:5],
            sample_found=list(by_market.keys())[:5],
        )

        return by_market

    def get_market_factors_at_time(
        self,
        market_id: str,
        reference_time: datetime,
        max_lookback_hours: float = 24.0,
    ) -> Optional[MarketFactorScoreModel]:
        """Get factor scores as of a specific point in time.

        Used for backtesting to retrieve historical factor scores at a specific
        timestamp. Returns the most recent factor score available at or before
        the reference_time.

        Args:
            market_id: Market ID
            reference_time: Point-in-time timestamp
            max_lookback_hours: Maximum age to look back (default 24h)

        Returns:
            MarketFactorScoreModel if found within lookback window, else None
        """
        from datetime import timedelta

        cutoff = reference_time - timedelta(hours=max_lookback_hours)

        return (
            self.session.query(MarketFactorScoreModel)
            .filter(
                MarketFactorScoreModel.market_id == market_id,
                MarketFactorScoreModel.score_date <= reference_time,
                MarketFactorScoreModel.score_date >= cutoff,
            )
            .order_by(desc(MarketFactorScoreModel.score_date))
            .first()
        )

    def get_top_composite_scores(
        self,
        score_date: Optional[datetime] = None,
        limit: int = 100
    ) -> List[MarketFactorScoreModel]:
        """Get markets with highest composite scores.

        Args:
            score_date: Specific date to query (None for latest date)
            limit: Maximum number of results

        Returns:
            List of MarketFactorScoreModel ordered by composite_score
        """
        query = self.session.query(MarketFactorScoreModel)
        
        if score_date:
            query = query.filter(MarketFactorScoreModel.score_date == score_date)
        
        return (
            query.filter(MarketFactorScoreModel.composite_score.isnot(None))
            .order_by(desc(MarketFactorScoreModel.composite_score))
            .limit(limit)
            .all()
        )

    def save_daily_factor_returns(
        self,
        return_date: date,
        factor_returns: Dict[str, Optional[float]],
        universe_size: Optional[int] = None,
        calculation_method: str = "long_short_terciles"
    ) -> DailyFactorReturnModel:
        """Save daily factor returns.

        Args:
            return_date: Date of returns
            factor_returns: Dictionary of factor names to return values
            universe_size: Number of markets used
            calculation_method: Method used for calculation

        Returns:
            DailyFactorReturnModel: Saved returns
        """
        values = {
            "return_date": return_date,
            "universe_size": universe_size,
            "calculation_method": calculation_method,
            "created_at": datetime.now(timezone.utc),
        }
        
        # Add all factor return values
        for factor_name, return_value in factor_returns.items():
            if hasattr(DailyFactorReturnModel, factor_name):
                values[factor_name] = return_value
        
        stmt = insert(DailyFactorReturnModel).values(**values)
        
        # On conflict, update values
        update_dict = {k: v for k, v in values.items() if k != "return_date"}
        stmt = stmt.on_conflict_do_update(
            constraint="daily_factor_returns_unique",
            set_=update_dict
        )
        
        self.session.execute(stmt)
        self.session.flush()
        
        return (
            self.session.query(DailyFactorReturnModel)
            .filter(DailyFactorReturnModel.return_date == return_date)
            .first()
        )

    def get_factor_returns(
        self,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: Optional[int] = None
    ) -> List[DailyFactorReturnModel]:
        """Get daily factor returns for a date range.

        Args:
            start_date: Start date (inclusive)
            end_date: End date (inclusive)
            limit: Maximum number of results

        Returns:
            List of DailyFactorReturnModel ordered by date
        """
        query = self.session.query(DailyFactorReturnModel)
        
        if start_date:
            query = query.filter(DailyFactorReturnModel.return_date >= start_date)
        if end_date:
            query = query.filter(DailyFactorReturnModel.return_date <= end_date)
        
        query = query.order_by(DailyFactorReturnModel.return_date)
        
        if limit:
            query = query.limit(limit)
        
        return query.all()

    def save_portfolio_factor_exposure(
        self,
        portfolio_id: Optional[int],
        strategy_name: Optional[str],
        snapshot_date: datetime,
        exposures: Dict[str, Optional[float]]
    ) -> PortfolioFactorExposureModel:
        """Save portfolio factor exposures.

        Args:
            portfolio_id: Portfolio ID (mutually exclusive with strategy_name)
            strategy_name: Strategy name (mutually exclusive with portfolio_id)
            snapshot_date: Snapshot timestamp
            exposures: Dictionary of exposure names to values

        Returns:
            PortfolioFactorExposureModel: Saved exposures
        """
        values = {
            "portfolio_id": portfolio_id,
            "strategy_name": strategy_name,
            "snapshot_date": snapshot_date,
            "updated_at": datetime.now(timezone.utc),
        }
        
        # Add all exposure values
        for key, value in exposures.items():
            if hasattr(PortfolioFactorExposureModel, key):
                values[key] = value
        
        exposure = PortfolioFactorExposureModel(**values)
        self.session.merge(exposure)
        self.session.flush()
        
        return exposure

    def get_portfolio_exposure(
        self,
        portfolio_id: Optional[int] = None,
        strategy_name: Optional[str] = None,
        snapshot_date: Optional[datetime] = None
    ) -> Optional[PortfolioFactorExposureModel]:
        """Get portfolio factor exposures.

        Args:
            portfolio_id: Portfolio ID
            strategy_name: Strategy name
            snapshot_date: Specific snapshot date (None for latest)

        Returns:
            PortfolioFactorExposureModel or None
        """
        query = self.session.query(PortfolioFactorExposureModel)
        
        if portfolio_id:
            query = query.filter(PortfolioFactorExposureModel.portfolio_id == portfolio_id)
        elif strategy_name:
            query = query.filter(PortfolioFactorExposureModel.strategy_name == strategy_name)
        
        if snapshot_date:
            query = query.filter(PortfolioFactorExposureModel.snapshot_date == snapshot_date)
        else:
            query = query.order_by(desc(PortfolioFactorExposureModel.snapshot_date))
        
        return query.first()

    def save_market_factor_exposure(
        self,
        market_id: str,
        analysis_date: datetime,
        lookback_days: int,
        betas: Dict[str, Optional[float]],
        regression_stats: Dict[str, Optional[float]],
        observations: Optional[int] = None
    ) -> MarketFactorExposureModel:
        """Save market factor exposure from regression.

        Args:
            market_id: Market ID
            analysis_date: Analysis timestamp
            lookback_days: Lookback period in days
            betas: Dictionary of beta values
            regression_stats: Dictionary of regression statistics
            observations: Number of observations

        Returns:
            MarketFactorExposureModel: Saved exposures
        """
        values = {
            "market_id": market_id,
            "analysis_date": analysis_date,
            "lookback_days": lookback_days,
            "observations": observations,
            "created_at": datetime.now(timezone.utc),
        }
        
        # Add beta values
        for beta_name, beta_value in betas.items():
            if hasattr(MarketFactorExposureModel, beta_name):
                values[beta_name] = beta_value
        
        # Add regression statistics
        for stat_name, stat_value in regression_stats.items():
            if hasattr(MarketFactorExposureModel, stat_name):
                values[stat_name] = stat_value
        
        stmt = insert(MarketFactorExposureModel).values(**values)
        
        # On conflict, update values
        update_dict = {k: v for k, v in values.items() if k not in ["market_id", "analysis_date", "lookback_days"]}
        stmt = stmt.on_conflict_do_update(
            constraint="market_factor_exposures_unique",
            set_=update_dict
        )
        
        self.session.execute(stmt)
        self.session.flush()
        
        return (
            self.session.query(MarketFactorExposureModel)
            .filter(
                and_(
                    MarketFactorExposureModel.market_id == market_id,
                    MarketFactorExposureModel.analysis_date == analysis_date,
                    MarketFactorExposureModel.lookback_days == lookback_days
                )
            )
            .first()
        )

    def get_market_exposure(
        self,
        market_id: str,
        analysis_date: Optional[datetime] = None,
        lookback_days: int = 30
    ) -> Optional[MarketFactorExposureModel]:
        """Get market factor exposures.

        Args:
            market_id: Market ID
            analysis_date: Specific analysis date (None for latest)
            lookback_days: Lookback period

        Returns:
            MarketFactorExposureModel or None
        """
        query = self.session.query(MarketFactorExposureModel).filter(
            MarketFactorExposureModel.market_id == market_id,
            MarketFactorExposureModel.lookback_days == lookback_days
        )
        
        if analysis_date:
            query = query.filter(MarketFactorExposureModel.analysis_date == analysis_date)
        else:
            query = query.order_by(desc(MarketFactorExposureModel.analysis_date))
        
        return query.first()
