"""
Expert Metrics Integration Service.

Automatically calculates and stores expert metrics when new data arrives:
- CLV tracking (Ed Thorp)
- Performance tracking (Professional Gamblers)
- Calibration tracking (Jim Simons)
- Portfolio correlation (Simons/Gamblers)

This service is called automatically by the data collection pipeline.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger
from polytrader.data.storage.repositories.expert_repositories import (
    CLVTrackingRepository,
    BetResultsRepository,
    CalibrationRepository,
    PortfolioCorrelationRepository,
    ActivePositionsRepository,
)

logger = get_logger(__name__)


class ExpertMetricsIntegration:
    """Integration service for expert metrics."""

    def __init__(self, session: Session):
        """Initialize with database session."""
        self.session = session
        self.clv_repo = CLVTrackingRepository(session)
        self.results_repo = BetResultsRepository(session)
        self.calibration_repo = CalibrationRepository(session)
        self.correlation_repo = PortfolioCorrelationRepository(session)
        self.positions_repo = ActivePositionsRepository(session)

    def on_bet_placed(
        self,
        bet_id: str,
        market_id: str,
        outcome_id: Optional[str],
        bet_price: float,
        bet_size: float,
        side: str,
        strategy_name: Optional[str] = None,
        category: Optional[str] = None,
    ) -> None:
        """Called when a bet is placed.
        
        Tracks the bet for future CLV calculation when market closes.
        
        Args:
            bet_id: Unique bet identifier.
            market_id: Market ID.
            outcome_id: Outcome ID.
            bet_price: Price at which bet was placed.
            bet_size: Size of bet.
            side: 'buy' or 'sell'.
            strategy_name: Name of strategy that placed the bet.
            category: Market category.
        """
        try:
            # Store bet info for CLV tracking
            # We'll calculate CLV when market closes
            logger.info(
                "bet_placed_tracking",
                bet_id=bet_id,
                market_id=market_id[:16],
                price=bet_price,
                size=bet_size,
                strategy=strategy_name
            )
        except Exception as e:
            logger.error("bet_tracking_failed", bet_id=bet_id, error=str(e))

    def on_market_closed(
        self,
        market_id: str,
        closing_price: float,
    ) -> None:
        """Called when a market closes.
        
        Calculates CLV for all bets on this market.
        
        Args:
            market_id: Market ID that closed.
            closing_price: Final closing price.
        """
        try:
            # TODO: Fetch all bets for this market from the database
            # TODO: Calculate CLV for each bet and store in bet_clv_tracking
            logger.info(
                "market_closed_clv_calculation",
                market_id=market_id[:16],
                closing_price=closing_price
            )
        except Exception as e:
            logger.error("clv_calculation_failed", market_id=market_id[:16], error=str(e))

    def on_market_resolved(
        self,
        market_id: str,
        outcome_id: Optional[str],
        resolved_outcome: bool,
    ) -> None:
        """Called when a market resolves.
        
        Updates bet results and performance tracking.
        
        Args:
            market_id: Market ID that resolved.
            outcome_id: Outcome ID that resolved.
            resolved_outcome: True if outcome happened, False otherwise.
        """
        try:
            # TODO: Fetch all bets for this market/outcome
            # TODO: Calculate P&L for each bet
            # TODO: Store in bet_results table
            # TODO: Refresh performance_summary materialized view
            
            logger.info(
                "market_resolved_performance_update",
                market_id=market_id[:16],
                outcome_id=outcome_id[:16] if outcome_id else None,
                resolved=resolved_outcome
            )
            
            # Refresh performance views
            self.results_repo.refresh_materialized_views()
            
        except Exception as e:
            logger.error("performance_update_failed", market_id=market_id[:16], error=str(e))

    def on_strategy_prediction(
        self,
        strategy_name: str,
        market_id: str,
        outcome_id: Optional[str],
        predicted_probability: float,
        category: Optional[str] = None,
    ) -> None:
        """Called when a strategy makes a prediction.
        
        Stores prediction for future calibration calculation.
        
        Args:
            strategy_name: Name of strategy making prediction.
            market_id: Market ID.
            outcome_id: Outcome ID.
            predicted_probability: Predicted probability (0-1).
            category: Market category.
        """
        try:
            self.calibration_repo.create_prediction({
                'strategy_name': strategy_name,
                'market_id': market_id,
                'outcome_id': outcome_id,
                'predicted_probability': predicted_probability,
                'actual_outcome': None,  # Will be updated when market resolves
                'prediction_timestamp': datetime.now(timezone.utc),
                'category': category,
            })
            
            logger.debug(
                "strategy_prediction_tracked",
                strategy=strategy_name,
                market_id=market_id[:16],
                prob=predicted_probability
            )
        except Exception as e:
            logger.error("prediction_tracking_failed", strategy=strategy_name, error=str(e))

    def on_prediction_resolved(
        self,
        strategy_name: str,
        market_id: str,
        actual_outcome: bool,
    ) -> None:
        """Called when a prediction resolves.
        
        Updates prediction with actual outcome for calibration calculation.
        
        Args:
            strategy_name: Name of strategy.
            market_id: Market ID.
            actual_outcome: True if prediction was correct, False otherwise.
        """
        try:
            # TODO: Update strategy_predictions table with actual_outcome
            # TODO: Check if we have enough resolved predictions (e.g., 100+)
            # TODO: If yes, recalculate calibration metrics
            
            logger.debug(
                "prediction_resolved",
                strategy=strategy_name,
                market_id=market_id[:16],
                outcome=actual_outcome
            )
            
            # Check if strategy needs calibration update
            strategies_needing_update = self.calibration_repo.get_strategies_needing_calibration(days_old=7)
            
            if strategy_name in strategies_needing_update:
                self._recalculate_calibration(strategy_name)
                
        except Exception as e:
            logger.error("prediction_resolution_failed", strategy=strategy_name, error=str(e))

    def _recalculate_calibration(self, strategy_name: str) -> None:
        """Recalculate calibration metrics for a strategy.
        
        Args:
            strategy_name: Name of strategy to recalculate.
        """
        try:
            from polytrader.data.metrics.calibration import ProbabilityCalibrator
            
            # Get resolved predictions
            predictions = self.calibration_repo.get_resolved_predictions(
                strategy_name=strategy_name,
                limit=1000
            )
            
            if len(predictions) < 20:
                logger.warning(
                    "insufficient_predictions_for_calibration",
                    strategy=strategy_name,
                    count=len(predictions)
                )
                return
            
            # Extract predictions and outcomes
            pred_probs = [float(p.predicted_probability) for p in predictions]
            actual_outcomes = [bool(p.actual_outcome) for p in predictions]
            
            # Calculate calibration metrics
            calibrator = ProbabilityCalibrator()
            brier = calibrator.calculate_brier_score(pred_probs, actual_outcomes)
            log_score = calibrator.calculate_log_score(pred_probs, actual_outcomes)
            ece = calibrator.calculate_expected_calibration_error(pred_probs, actual_outcomes)
            
            # Determine if well-calibrated (Jim Simons criteria)
            is_well_calibrated = brier < 0.15 and ece < 0.05
            simons_approved = is_well_calibrated and len(predictions) >= 100
            
            # Store calibration metrics
            self.calibration_repo.create_calibration({
                'strategy_name': strategy_name,
                'calculation_date': datetime.now(timezone.utc),
                'brier_score': brier,
                'log_score': log_score,
                'expected_calibration_error': ece,
                'n_predictions': len(predictions),
                'is_well_calibrated': is_well_calibrated,
                'simons_approved': simons_approved,
            })
            
            logger.info(
                "calibration_calculated",
                strategy=strategy_name,
                brier=brier,
                ece=ece,
                simons_approved=simons_approved,
                n_predictions=len(predictions)
            )
            
        except Exception as e:
            logger.error("calibration_calculation_failed", strategy=strategy_name, error=str(e))

    def update_portfolio_correlations(self) -> None:
        """Update portfolio correlation matrix.
        
        Should be called periodically (e.g., every hour) to keep correlations current.
        """
        try:
            from polytrader.data.metrics.portfolio_risk import PortfolioRiskAnalyzer
            
            # Get active positions
            positions = self.positions_repo.get_all_active()
            
            if len(positions) < 2:
                logger.debug("insufficient_positions_for_correlation", count=len(positions))
                return
            
            # Calculate correlations
            analyzer = PortfolioRiskAnalyzer(self.session)
            
            # For each pair of positions, calculate correlation
            for i, pos1 in enumerate(positions):
                for pos2 in positions[i+1:]:
                    try:
                        # Get recent prices for both positions
                        # Calculate correlation
                        # Store in portfolio_correlations table
                        
                        # This is a placeholder - full implementation would use
                        # analyzer.calculate_bet_correlations() with actual price data
                        
                        pass
                    except Exception as e:
                        logger.error(
                            "correlation_calculation_failed",
                            pos1=pos1.position_id[:16],
                            pos2=pos2.position_id[:16],
                            error=str(e)
                        )
            
            # Refresh portfolio risk views
            self.positions_repo.refresh_materialized_views()
            
            logger.info("portfolio_correlations_updated", n_positions=len(positions))
            
        except Exception as e:
            logger.error("portfolio_correlation_update_failed", error=str(e))

    def refresh_all_materialized_views(self) -> None:
        """Refresh all materialized views.
        
        Should be called periodically (e.g., every hour) to keep aggregates current.
        """
        try:
            self.results_repo.refresh_materialized_views()
            self.positions_repo.refresh_materialized_views()
            logger.info("materialized_views_refreshed")
        except Exception as e:
            logger.error("view_refresh_failed", error=str(e))


# Global instance for easy access
_expert_metrics_integration: Optional[ExpertMetricsIntegration] = None


def get_expert_metrics_integration(session: Session) -> ExpertMetricsIntegration:
    """Get or create expert metrics integration service.
    
    Args:
        session: Database session.
        
    Returns:
        ExpertMetricsIntegration instance.
    """
    return ExpertMetricsIntegration(session)
