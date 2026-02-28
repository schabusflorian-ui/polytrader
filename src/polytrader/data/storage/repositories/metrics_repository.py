"""
Repository for market metrics operations.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import and_, desc
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger
from polytrader.data.metrics.models import MarketMetrics
from polytrader.data.storage.models import MarketMetricsModel

logger = get_logger(__name__)


class MarketMetricsRepository:
    """Repository for market metrics operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.
        
        Args:
            session: Database session.
        """
        self.session = session

    def create(self, metrics: MarketMetrics) -> MarketMetricsModel:
        """Create a new market metrics record.
        
        Args:
            metrics: MarketMetrics model.
            
        Returns:
            Created metrics model.
        """
        db_metrics = MarketMetricsModel(
            market_id=metrics.market_id,
            outcome_id=metrics.outcome_id,
            timestamp=metrics.timestamp,
            timeframe=metrics.timeframe,
            # Liquidity
            spread_bps=metrics.spread_bps,
            liquidity_score=metrics.liquidity_score,
            market_depth=metrics.market_depth,
            market_impact_1k=metrics.market_impact_1k,
            # Volatility
            atr_14=metrics.atr_14,
            volatility_30d=metrics.volatility_30d,
            price_velocity=metrics.price_velocity,
            momentum_score=metrics.momentum_score,
            # Value
            implied_probability=metrics.implied_probability,
            true_probability_estimate=metrics.true_probability_estimate,
            edge=metrics.edge,
            mispricing_score=metrics.mispricing_score,
            value_ratio=metrics.value_ratio,
            # Efficiency
            information_ratio=metrics.information_ratio,
            price_discovery_speed=metrics.price_discovery_speed,
            arbitrage_opportunity=metrics.arbitrage_opportunity,
            # Risk
            var_95=metrics.var_95,
            cvar_95=metrics.cvar_95,
            sharpe_ratio=metrics.sharpe_ratio,
            sortino_ratio=metrics.sortino_ratio,
            max_drawdown=metrics.max_drawdown,
            kelly_fraction=metrics.kelly_fraction,
            # Resolution
            calibration_accuracy=metrics.calibration_accuracy,
            category_win_rate=metrics.category_win_rate,
            resolution_confidence=metrics.resolution_confidence,
            days_to_resolution=metrics.days_to_resolution,
        )
        self.session.add(db_metrics)
        logger.info("metrics_created", market_id=metrics.market_id[:16], outcome_id=metrics.outcome_id[:16] if metrics.outcome_id else None)
        return db_metrics

    def get_latest(
        self,
        market_id: str,
        outcome_id: Optional[str] = None,
        timeframe: Optional[str] = None,
    ) -> Optional[MarketMetricsModel]:
        """Get most recent metrics for a market/outcome.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID (optional).
            timeframe: Timeframe filter (optional).
            
        Returns:
            Latest metrics or None.
        """
        query = self.session.query(MarketMetricsModel).filter(
            MarketMetricsModel.market_id == market_id
        )
        
        if outcome_id:
            query = query.filter(MarketMetricsModel.outcome_id == outcome_id)
        
        if timeframe:
            query = query.filter(MarketMetricsModel.timeframe == timeframe)
        
        return query.order_by(desc(MarketMetricsModel.timestamp)).first()

    def get_historical(
        self,
        market_id: str,
        start_date: datetime,
        end_date: datetime,
        outcome_id: Optional[str] = None,
        timeframe: Optional[str] = None,
    ) -> list[MarketMetricsModel]:
        """Get historical metrics for charting/analysis.
        
        Args:
            market_id: Market ID.
            start_date: Start of date range.
            end_date: End of date range.
            outcome_id: Outcome ID (optional).
            timeframe: Timeframe filter (optional).
            
        Returns:
            List of metrics within date range.
        """
        query = self.session.query(MarketMetricsModel).filter(
            and_(
                MarketMetricsModel.market_id == market_id,
                MarketMetricsModel.timestamp >= start_date,
                MarketMetricsModel.timestamp <= end_date,
            )
        )
        
        if outcome_id:
            query = query.filter(MarketMetricsModel.outcome_id == outcome_id)
        
        if timeframe:
            query = query.filter(MarketMetricsModel.timeframe == timeframe)
        
        return query.order_by(MarketMetricsModel.timestamp).all()

    def get_top_opportunities(
        self,
        metric: str = 'value_ratio',
        limit: int = 10,
        min_liquidity: float = 50.0,
        timeframe: str = '5m',
    ) -> list[MarketMetricsModel]:
        """Get top markets by specified metric.
        
        Useful for finding best trading opportunities.
        
        Args:
            metric: Metric to sort by (e.g., 'value_ratio', 'edge', 'mispricing_score').
            limit: Maximum number of results.
            min_liquidity: Minimum liquidity score filter.
            timeframe: Timeframe filter.
            
        Returns:
            List of top metrics sorted by specified metric.
        """
        # Get the column to sort by
        sort_column = getattr(MarketMetricsModel, metric, None)
        if sort_column is None:
            logger.error("invalid_metric", metric=metric)
            return []
        
        # Filter for recent metrics (last hour) with good liquidity
        recent_time = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
        
        query = self.session.query(MarketMetricsModel).filter(
            and_(
                MarketMetricsModel.timeframe == timeframe,
                MarketMetricsModel.timestamp >= recent_time,
                MarketMetricsModel.liquidity_score >= min_liquidity,
                sort_column.isnot(None),
            )
        )
        
        return query.order_by(desc(sort_column)).limit(limit).all()

    def get_undervalued_markets(
        self,
        min_value_ratio: float = 1.15,
        min_liquidity: float = 50.0,
        min_edge: float = 0.05,
        limit: int = 10,
    ) -> list[MarketMetricsModel]:
        """Get undervalued markets (like finding low P/E stocks).
        
        Args:
            min_value_ratio: Minimum value ratio (> 1 = undervalued).
            min_liquidity: Minimum liquidity score.
            min_edge: Minimum edge required.
            limit: Maximum number of results.
            
        Returns:
            List of undervalued market metrics.
        """
        recent_time = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
        
        query = self.session.query(MarketMetricsModel).filter(
            and_(
                MarketMetricsModel.timestamp >= recent_time,
                MarketMetricsModel.value_ratio >= min_value_ratio,
                MarketMetricsModel.liquidity_score >= min_liquidity,
                MarketMetricsModel.edge >= min_edge,
            )
        )
        
        return query.order_by(desc(MarketMetricsModel.value_ratio)).limit(limit).all()

    def bulk_create(self, metrics_list: list[MarketMetrics]) -> list[MarketMetricsModel]:
        """Bulk insert metrics for efficiency.
        
        Args:
            metrics_list: List of MarketMetrics models.
            
        Returns:
            List of created metric models.
        """
        db_metrics_list = []
        
        for metrics in metrics_list:
            db_metrics = MarketMetricsModel(
                market_id=metrics.market_id,
                outcome_id=metrics.outcome_id,
                timestamp=metrics.timestamp,
                timeframe=metrics.timeframe,
                # Liquidity
                spread_bps=metrics.spread_bps,
                liquidity_score=metrics.liquidity_score,
                market_depth=metrics.market_depth,
                market_impact_1k=metrics.market_impact_1k,
                # Volatility
                atr_14=metrics.atr_14,
                volatility_30d=metrics.volatility_30d,
                price_velocity=metrics.price_velocity,
                momentum_score=metrics.momentum_score,
                # Value
                implied_probability=metrics.implied_probability,
                true_probability_estimate=metrics.true_probability_estimate,
                edge=metrics.edge,
                mispricing_score=metrics.mispricing_score,
                value_ratio=metrics.value_ratio,
                # Efficiency
                information_ratio=metrics.information_ratio,
                price_discovery_speed=metrics.price_discovery_speed,
                arbitrage_opportunity=metrics.arbitrage_opportunity,
                # Risk
                var_95=metrics.var_95,
                cvar_95=metrics.cvar_95,
                sharpe_ratio=metrics.sharpe_ratio,
                sortino_ratio=metrics.sortino_ratio,
                max_drawdown=metrics.max_drawdown,
                kelly_fraction=metrics.kelly_fraction,
                # Resolution
                calibration_accuracy=metrics.calibration_accuracy,
                category_win_rate=metrics.category_win_rate,
                resolution_confidence=metrics.resolution_confidence,
                days_to_resolution=metrics.days_to_resolution,
            )
            db_metrics_list.append(db_metrics)
        
        self.session.bulk_save_objects(db_metrics_list)
        logger.info("bulk_metrics_created", count=len(db_metrics_list))
        return db_metrics_list
