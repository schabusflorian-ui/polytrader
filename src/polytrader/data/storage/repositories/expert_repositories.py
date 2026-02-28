"""
Repositories for expert metrics tables.

Provides CRUD operations for:
- CLV tracking (Ed Thorp)
- Performance tracking (Pro Gamblers)
- Calibration tracking (Jim Simons)
- Portfolio correlation (Simons/Gamblers)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from datetime import timedelta

from sqlalchemy import func, and_, or_, Integer
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger
from polytrader.data.storage.expert_models import (
    BetCLVTrackingModel,
    BetResultModel,
    StrategyCalibrationModel,
    StrategyPredictionModel,
    PortfolioCorrelationModel,
    ActivePositionModel,
)

logger = get_logger(__name__)


class CLVTrackingRepository:
    """Repository for CLV tracking operations (Ed Thorp methodology)."""

    def __init__(self, session: Session):
        """Initialize with database session."""
        self.session = session

    def create(self, clv_data: dict) -> BetCLVTrackingModel:
        """Create new CLV tracking record.
        
        Args:
            clv_data: Dictionary with CLV data.
            
        Returns:
            Created CLV tracking model.
        """
        clv_record = BetCLVTrackingModel(**clv_data)
        self.session.add(clv_record)
        self.session.flush()
        
        logger.info(
            "clv_record_created",
            bet_id=clv_record.bet_id,
            clv=float(clv_record.clv),
            positive=clv_record.positive_clv
        )
        
        return clv_record

    def get_by_bet_id(self, bet_id: str) -> Optional[BetCLVTrackingModel]:
        """Get CLV record by bet ID."""
        return self.session.query(BetCLVTrackingModel).filter(
            BetCLVTrackingModel.bet_id == bet_id
        ).first()

    def get_recent_clv(
        self,
        strategy_name: Optional[str] = None,
        days: int = 30,
        limit: int = 1000
    ) -> list[BetCLVTrackingModel]:
        """Get recent CLV records.
        
        Args:
            strategy_name: Filter by strategy (optional).
            days: Days of history to fetch.
            limit: Maximum records to return.
            
        Returns:
            List of CLV records.
        """
        query = self.session.query(BetCLVTrackingModel).filter(
            BetCLVTrackingModel.timestamp >= datetime.now(timezone.utc) - timedelta(days=days)
        )
        
        if strategy_name:
            query = query.filter(BetCLVTrackingModel.strategy_name == strategy_name)
        
        return query.order_by(BetCLVTrackingModel.timestamp.desc()).limit(limit).all()

    def get_clv_summary(
        self,
        strategy_name: Optional[str] = None,
        days: int = 30
    ) -> dict:
        """Get CLV summary statistics.
        
        Args:
            strategy_name: Filter by strategy (optional).
            days: Days of history to analyze.
            
        Returns:
            Dictionary with CLV summary.
        """
        from datetime import timedelta
        
        query = self.session.query(
            func.count(BetCLVTrackingModel.id).label('total_bets'),
            func.avg(BetCLVTrackingModel.clv).label('avg_clv'),
            func.sum(
                func.cast(BetCLVTrackingModel.positive_clv, Integer)
            ).label('positive_count'),
            func.sum(BetCLVTrackingModel.clv_dollars).label('total_clv_dollars')
        ).filter(
            BetCLVTrackingModel.timestamp >= datetime.now(timezone.utc) - timedelta(days=days)
        )
        
        if strategy_name:
            query = query.filter(BetCLVTrackingModel.strategy_name == strategy_name)
        
        result = query.first()
        
        if not result or not result.total_bets:
            return {
                'total_bets': 0,
                'avg_clv': None,
                'positive_clv_percentage': None,
                'total_clv_dollars': None
            }
        
        return {
            'total_bets': result.total_bets,
            'avg_clv': float(result.avg_clv) if result.avg_clv else 0,
            'positive_clv_percentage': (result.positive_count / result.total_bets) * 100,
            'total_clv_dollars': float(result.total_clv_dollars) if result.total_clv_dollars else 0,
            'thorp_approved': (
                result.total_bets >= 1000 and
                result.positive_count / result.total_bets > 0.55 and
                result.avg_clv > 0
            )
        }


class BetResultsRepository:
    """Repository for bet results (Performance tracking)."""

    def __init__(self, session: Session):
        """Initialize with database session."""
        self.session = session

    def create(self, result_data: dict) -> BetResultModel:
        """Create new bet result record."""
        bet_result = BetResultModel(**result_data)
        self.session.add(bet_result)
        self.session.flush()
        
        logger.info(
            "bet_result_created",
            bet_id=bet_result.bet_id,
            outcome='WIN' if bet_result.outcome else 'LOSS',
            pnl=float(bet_result.profit_loss)
        )
        
        return bet_result

    def get_by_bet_id(self, bet_id: str) -> Optional[BetResultModel]:
        """Get bet result by bet ID."""
        return self.session.query(BetResultModel).filter(
            BetResultModel.bet_id == bet_id
        ).first()

    def get_performance_summary(self, strategy_name: Optional[str] = None) -> dict:
        """Get performance summary from materialized view or calculate."""
        from sqlalchemy import text
        if strategy_name:
            # Query performance_by_strategy view
            result = self.session.execute(
                text("""
                SELECT * FROM performance_by_strategy 
                WHERE strategy_name = :strategy_name
                """),
                {'strategy_name': strategy_name}
            ).first()
        else:
            # Query performance_summary view
            result = self.session.execute(text("SELECT * FROM performance_summary")).first()
        
        if not result:
            return {'has_data': False}
        
        return {
            'has_data': True,
            'total_bets': result.total_bets,
            'wins': result.wins if hasattr(result, 'wins') else None,
            'win_rate': float(result.win_rate_pct) if result.win_rate_pct else 0,
            'total_pnl': float(result.total_pnl) if result.total_pnl else 0,
            'roi_pct': float(result.roi_pct) if result.roi_pct else 0,
            'profit_factor': float(result.profit_factor) if result.profit_factor else 0,
            'gambler_approved': (
                result.total_bets >= 1000 and
                result.win_rate_pct > 52 and
                result.profit_factor > 1.5
            ) if result.total_bets else False
        }

    def refresh_materialized_views(self):
        """Refresh performance materialized views."""
        from sqlalchemy import text
        self.session.execute(text("REFRESH MATERIALIZED VIEW performance_summary"))
        self.session.execute(text("REFRESH MATERIALIZED VIEW performance_by_strategy"))
        logger.info("performance_views_refreshed")


class CalibrationRepository:
    """Repository for probability calibration tracking (Jim Simons)."""

    def __init__(self, session: Session):
        """Initialize with database session."""
        self.session = session

    def create_calibration(self, calibration_data: dict) -> StrategyCalibrationModel:
        """Create new calibration record."""
        calibration = StrategyCalibrationModel(**calibration_data)
        self.session.add(calibration)
        self.session.flush()
        
        logger.info(
            "calibration_record_created",
            strategy=calibration.strategy_name,
            brier_score=float(calibration.brier_score) if calibration.brier_score else None,
            simons_approved=calibration.simons_approved
        )
        
        return calibration

    def create_prediction(self, prediction_data: dict) -> StrategyPredictionModel:
        """Create new prediction record."""
        prediction = StrategyPredictionModel(**prediction_data)
        self.session.add(prediction)
        self.session.flush()
        return prediction

    def get_latest_calibration(
        self,
        strategy_name: str
    ) -> Optional[StrategyCalibrationModel]:
        """Get most recent calibration for strategy."""
        return self.session.query(StrategyCalibrationModel).filter(
            StrategyCalibrationModel.strategy_name == strategy_name
        ).order_by(StrategyCalibrationModel.calculation_date.desc()).first()

    def get_strategies_needing_calibration(
        self,
        days_old: int = 7
    ) -> list[str]:
        """Get strategies that need calibration update."""
        from datetime import timedelta
        
        cutoff = datetime.now(timezone.utc) - timedelta(days=days_old)
        
        # Get all strategies with predictions
        strategies_with_predictions = self.session.query(
            StrategyPredictionModel.strategy_name
        ).distinct().all()
        
        # Filter to those without recent calibration
        strategies_needing_update = []
        for (strategy_name,) in strategies_with_predictions:
            latest = self.get_latest_calibration(strategy_name)
            if not latest or latest.calculation_date < cutoff:
                strategies_needing_update.append(strategy_name)
        
        return strategies_needing_update

    def get_resolved_predictions(
        self,
        strategy_name: str,
        limit: int = 1000
    ) -> list[StrategyPredictionModel]:
        """Get resolved predictions for calibration calculation."""
        return self.session.query(StrategyPredictionModel).filter(
            and_(
                StrategyPredictionModel.strategy_name == strategy_name,
                StrategyPredictionModel.actual_outcome.isnot(None)
            )
        ).order_by(StrategyPredictionModel.resolution_timestamp.desc()).limit(limit).all()


class PortfolioCorrelationRepository:
    """Repository for portfolio correlation tracking."""

    def __init__(self, session: Session):
        """Initialize with database session."""
        self.session = session

    def create_correlation(self, correlation_data: dict) -> PortfolioCorrelationModel:
        """Create new correlation record.

        NOTE: For bulk inserts, use create_correlations_bulk() instead to avoid
        N² database roundtrips.
        """
        # Ensure canonical ordering (position_id_1 < position_id_2)
        pos1, pos2 = correlation_data['position_id_1'], correlation_data['position_id_2']
        if pos1 > pos2:
            correlation_data['position_id_1'], correlation_data['position_id_2'] = pos2, pos1

        correlation = PortfolioCorrelationModel(**correlation_data)
        self.session.add(correlation)
        self.session.flush()

        return correlation

    def create_correlations_bulk(self, correlations: list[dict]) -> int:
        """Bulk insert multiple correlation records.

        This is ~500x faster than calling create_correlation() in a loop
        because it uses a single INSERT statement instead of N² roundtrips.

        Args:
            correlations: List of correlation data dictionaries with keys:
                - position_id_1: First position ID
                - position_id_2: Second position ID
                - correlation: Correlation value (-1 to 1)
                - calculation_timestamp: When calculated
                - lookback_hours: Lookback window
                - n_observations: Number of observations

        Returns:
            Number of correlations inserted.
        """
        if not correlations:
            return 0

        # Ensure canonical ordering for each correlation (position_id_1 < position_id_2)
        normalized = []
        for corr_data in correlations:
            pos1, pos2 = corr_data['position_id_1'], corr_data['position_id_2']
            if pos1 > pos2:
                corr_data = corr_data.copy()
                corr_data['position_id_1'], corr_data['position_id_2'] = pos2, pos1
            normalized.append(corr_data)

        # Bulk insert using SQLAlchemy Core for maximum performance
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        stmt = pg_insert(PortfolioCorrelationModel).values(normalized)

        # ON CONFLICT DO NOTHING to handle duplicates gracefully
        # (same position pair at same timestamp)
        stmt = stmt.on_conflict_do_nothing(
            constraint='uq_portfolio_correlation'
        )

        result = self.session.execute(stmt)
        # No flush needed - execute already sent to DB

        return result.rowcount if result.rowcount else len(normalized)

    def get_recent_correlations(
        self,
        hours: int = 24
    ) -> list[PortfolioCorrelationModel]:
        """Get recent correlation calculations."""
        from datetime import timedelta
        
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        return self.session.query(PortfolioCorrelationModel).filter(
            PortfolioCorrelationModel.calculation_timestamp >= cutoff
        ).all()

    def get_correlation_matrix(self, position_ids: list[str]) -> dict:
        """Get correlation matrix for given positions."""
        from datetime import timedelta
        
        cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
        
        correlations = self.session.query(PortfolioCorrelationModel).filter(
            and_(
                PortfolioCorrelationModel.calculation_timestamp >= cutoff,
                or_(
                    PortfolioCorrelationModel.position_id_1.in_(position_ids),
                    PortfolioCorrelationModel.position_id_2.in_(position_ids)
                )
            )
        ).all()
        
        # Build matrix
        matrix = {}
        for corr in correlations:
            key = (corr.position_id_1, corr.position_id_2)
            matrix[key] = float(corr.correlation)
            # Add symmetric entry
            matrix[(corr.position_id_2, corr.position_id_1)] = float(corr.correlation)
        
        return matrix


class ActivePositionsRepository:
    """Repository for active positions management."""

    def __init__(self, session: Session):
        """Initialize with database session."""
        self.session = session

    def create(self, position_data: dict) -> ActivePositionModel:
        """Create new active position."""
        position = ActivePositionModel(**position_data)
        self.session.add(position)
        self.session.flush()
        
        logger.info(
            "position_created",
            position_id=position.position_id,
            market_id=position.market_id,
            size=float(position.position_size)
        )
        
        return position

    def get_by_position_id(self, position_id: str) -> Optional[ActivePositionModel]:
        """Get position by ID."""
        return self.session.query(ActivePositionModel).filter(
            ActivePositionModel.position_id == position_id
        ).first()

    def get_all_active(self) -> list[ActivePositionModel]:
        """Get all active positions."""
        return self.session.query(ActivePositionModel).all()

    def update(self, position_id: str, updates: dict) -> Optional[ActivePositionModel]:
        """Update active position."""
        position = self.get_by_position_id(position_id)
        if not position:
            return None
        
        for key, value in updates.items():
            setattr(position, key, value)
        
        position.last_updated = datetime.now(timezone.utc)
        self.session.flush()
        
        return position

    def delete(self, position_id: str) -> bool:
        """Delete (close) active position."""
        position = self.get_by_position_id(position_id)
        if not position:
            return False
        
        self.session.delete(position)
        self.session.flush()
        
        logger.info("position_closed", position_id=position_id)
        return True

    def get_portfolio_summary(self) -> dict:
        """Get portfolio summary from materialized view."""
        from sqlalchemy import text
        result = self.session.execute(text("SELECT * FROM portfolio_risk_summary")).first()
        
        if not result:
            return {'has_data': False}
        
        return {
            'has_data': True,
            'n_positions': result.n_positions,
            'total_exposure': float(result.total_exposure) if result.total_exposure else 0,
            'total_unrealized_pnl': float(result.total_unrealized_pnl) if result.total_unrealized_pnl else 0,
            'avg_correlation': float(result.avg_correlation) if result.avg_correlation else 0,
            'effective_n_positions': float(result.effective_n_positions) if result.effective_n_positions else 0,
            'max_concentration': float(result.max_concentration) if result.max_concentration else 0,
            'concentration_violations': result.concentration_violations,
            'simons_approved': (
                result.max_concentration < 0.10 and  # No single position > 10%
                result.concentration_violations == 0 and
                (result.effective_n_positions / max(result.n_positions, 1)) > 0.5  # Good diversification
            ) if result.n_positions else False
        }

    def refresh_materialized_views(self):
        """Refresh portfolio risk materialized views."""
        from sqlalchemy import text
        self.session.execute(text("REFRESH MATERIALIZED VIEW portfolio_risk_summary"))
        self.session.execute(text("REFRESH MATERIALIZED VIEW category_concentration"))
        logger.info("portfolio_views_refreshed")
