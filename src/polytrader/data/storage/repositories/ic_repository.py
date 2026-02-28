"""
Repository for Information Coefficient (IC) metrics operations.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy import and_, desc
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger
from polytrader.data.storage.ic_models import (
    StrategyICDecayModel,
    StrategyICMetricModel,
)

logger = get_logger(__name__)


class ICRepository:
    """Repository for IC metrics and strategy validation."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def save_ic_metrics(
        self,
        strategy_name: str,
        analysis_timestamp: datetime,
        lookback_days: int,
        ic_metrics: Dict[str, any]
    ) -> StrategyICMetricModel:
        """Save or update strategy IC metrics.

        Args:
            strategy_name: Strategy name
            analysis_timestamp: Timestamp of analysis
            lookback_days: Lookback period in days
            ic_metrics: Dictionary of IC metrics

        Returns:
            StrategyICMetricModel: Saved IC metrics
        """
        values = {
            "strategy_name": strategy_name,
            "analysis_timestamp": analysis_timestamp,
            "lookback_days": lookback_days,
            "created_at": datetime.now(timezone.utc),
        }
        
        # Add all IC metric values
        for metric_name, metric_value in ic_metrics.items():
            if hasattr(StrategyICMetricModel, metric_name):
                values[metric_name] = metric_value
        
        stmt = insert(StrategyICMetricModel).values(**values)
        
        # On conflict, update values
        update_dict = {k: v for k, v in values.items() if k not in ["strategy_name", "analysis_timestamp", "lookback_days"]}
        stmt = stmt.on_conflict_do_update(
            constraint="strategy_ic_metrics_unique",
            set_=update_dict
        )
        
        self.session.execute(stmt)
        self.session.flush()
        
        return self.get_ic_metrics(strategy_name, analysis_timestamp, lookback_days)

    def get_ic_metrics(
        self,
        strategy_name: str,
        analysis_timestamp: Optional[datetime] = None,
        lookback_days: int = 90
    ) -> Optional[StrategyICMetricModel]:
        """Get IC metrics for a strategy.

        Args:
            strategy_name: Strategy name
            analysis_timestamp: Specific timestamp (None for latest)
            lookback_days: Lookback period

        Returns:
            StrategyICMetricModel or None
        """
        query = self.session.query(StrategyICMetricModel).filter(
            StrategyICMetricModel.strategy_name == strategy_name,
            StrategyICMetricModel.lookback_days == lookback_days
        )
        
        if analysis_timestamp:
            query = query.filter(StrategyICMetricModel.analysis_timestamp == analysis_timestamp)
        else:
            query = query.order_by(desc(StrategyICMetricModel.analysis_timestamp))
        
        return query.first()

    def get_latest_ic_metrics(
        self,
        strategy_name: str,
        lookback_days: int = 90
    ) -> Optional[StrategyICMetricModel]:
        """Get latest IC metrics for a strategy.

        Args:
            strategy_name: Strategy name
            lookback_days: Lookback period

        Returns:
            StrategyICMetricModel or None
        """
        return self.get_ic_metrics(strategy_name, None, lookback_days)

    def get_ic_history(
        self,
        strategy_name: str,
        lookback_days: int = 90,
        limit: int = 100
    ) -> List[StrategyICMetricModel]:
        """Get IC metrics history for a strategy.

        Args:
            strategy_name: Strategy name
            lookback_days: Lookback period
            limit: Maximum number of results

        Returns:
            List of StrategyICMetricModel ordered by timestamp
        """
        return (
            self.session.query(StrategyICMetricModel)
            .filter(
                StrategyICMetricModel.strategy_name == strategy_name,
                StrategyICMetricModel.lookback_days == lookback_days
            )
            .order_by(desc(StrategyICMetricModel.analysis_timestamp))
            .limit(limit)
            .all()
        )

    def get_all_strategies_latest_ic(
        self,
        lookback_days: int = 90,
        min_ic: Optional[float] = None,
        status: Optional[str] = None
    ) -> List[StrategyICMetricModel]:
        """Get latest IC metrics for all strategies.

        Args:
            lookback_days: Lookback period
            min_ic: Minimum IC filter
            status: Status filter (e.g., 'STRONG', 'WEAK')

        Returns:
            List of StrategyICMetricModel
        """
        # Subquery to get latest timestamp for each strategy
        from sqlalchemy import func
        
        subquery = (
            self.session.query(
                StrategyICMetricModel.strategy_name,
                func.max(StrategyICMetricModel.analysis_timestamp).label("max_ts")
            )
            .filter(StrategyICMetricModel.lookback_days == lookback_days)
            .group_by(StrategyICMetricModel.strategy_name)
            .subquery()
        )
        
        query = self.session.query(StrategyICMetricModel).join(
            subquery,
            and_(
                StrategyICMetricModel.strategy_name == subquery.c.strategy_name,
                StrategyICMetricModel.analysis_timestamp == subquery.c.max_ts
            )
        )
        
        if min_ic is not None:
            query = query.filter(StrategyICMetricModel.ic >= min_ic)
        
        if status:
            query = query.filter(StrategyICMetricModel.status == status)
        
        return query.order_by(desc(StrategyICMetricModel.ic)).all()

    def get_strong_strategies(
        self,
        lookback_days: int = 90,
        min_icir: Optional[float] = None
    ) -> List[StrategyICMetricModel]:
        """Get strategies with STRONG IC status.

        Args:
            lookback_days: Lookback period
            min_icir: Minimum ICIR (IC Information Ratio) filter

        Returns:
            List of StrategyICMetricModel
        """
        query_filters = [
            StrategyICMetricModel.status == "STRONG",
            StrategyICMetricModel.lookback_days == lookback_days
        ]
        
        if min_icir is not None:
            query_filters.append(StrategyICMetricModel.icir >= min_icir)
        
        return self.get_all_strategies_latest_ic(lookback_days)

    def save_ic_decay(
        self,
        strategy_name: str,
        analysis_timestamp: datetime,
        decay_metrics: Dict[str, any]
    ) -> StrategyICDecayModel:
        """Save or update IC decay metrics.

        Args:
            strategy_name: Strategy name
            analysis_timestamp: Timestamp of analysis
            decay_metrics: Dictionary of decay metrics

        Returns:
            StrategyICDecayModel: Saved decay metrics
        """
        values = {
            "strategy_name": strategy_name,
            "analysis_timestamp": analysis_timestamp,
            "created_at": datetime.now(timezone.utc),
        }
        
        # Add all decay metric values
        for metric_name, metric_value in decay_metrics.items():
            if hasattr(StrategyICDecayModel, metric_name):
                values[metric_name] = metric_value
        
        stmt = insert(StrategyICDecayModel).values(**values)
        
        # On conflict, update values
        update_dict = {k: v for k, v in values.items() if k not in ["strategy_name", "analysis_timestamp"]}
        stmt = stmt.on_conflict_do_update(
            constraint="strategy_ic_decay_unique",
            set_=update_dict
        )
        
        self.session.execute(stmt)
        self.session.flush()
        
        return self.get_ic_decay(strategy_name, analysis_timestamp)

    def get_ic_decay(
        self,
        strategy_name: str,
        analysis_timestamp: Optional[datetime] = None
    ) -> Optional[StrategyICDecayModel]:
        """Get IC decay metrics for a strategy.

        Args:
            strategy_name: Strategy name
            analysis_timestamp: Specific timestamp (None for latest)

        Returns:
            StrategyICDecayModel or None
        """
        query = self.session.query(StrategyICDecayModel).filter(
            StrategyICDecayModel.strategy_name == strategy_name
        )
        
        if analysis_timestamp:
            query = query.filter(StrategyICDecayModel.analysis_timestamp == analysis_timestamp)
        else:
            query = query.order_by(desc(StrategyICDecayModel.analysis_timestamp))
        
        return query.first()

    def get_decaying_strategies(self) -> List[StrategyICDecayModel]:
        """Get strategies with decaying IC.

        Returns:
            List of StrategyICDecayModel with is_decaying=True
        """
        # Get latest decay metric for each strategy
        from sqlalchemy import func
        
        subquery = (
            self.session.query(
                StrategyICDecayModel.strategy_name,
                func.max(StrategyICDecayModel.analysis_timestamp).label("max_ts")
            )
            .group_by(StrategyICDecayModel.strategy_name)
            .subquery()
        )
        
        return (
            self.session.query(StrategyICDecayModel)
            .join(
                subquery,
                and_(
                    StrategyICDecayModel.strategy_name == subquery.c.strategy_name,
                    StrategyICDecayModel.analysis_timestamp == subquery.c.max_ts
                )
            )
            .filter(StrategyICDecayModel.is_decaying == True)
            .all()
        )

    def get_ic_decay_history(
        self,
        strategy_name: str,
        limit: int = 50
    ) -> List[StrategyICDecayModel]:
        """Get IC decay history for a strategy.

        Args:
            strategy_name: Strategy name
            limit: Maximum number of results

        Returns:
            List of StrategyICDecayModel ordered by timestamp
        """
        return (
            self.session.query(StrategyICDecayModel)
            .filter(StrategyICDecayModel.strategy_name == strategy_name)
            .order_by(desc(StrategyICDecayModel.analysis_timestamp))
            .limit(limit)
            .all()
        )
