"""
Strategy Calibration API endpoints.

Provides probability calibration analysis using Jim Simons methodology.
Measures if strategy predictions are well-calibrated.
"""

from datetime import datetime, timedelta
from typing import Optional, Any

from fastapi import APIRouter, HTTPException, Query, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.expert_models import StrategyCalibrationModel, StrategyPredictionModel

logger = get_logger(__name__)
router = APIRouter(prefix="/analytics/calibration", tags=["calibration"])


class CalibrationMetrics(BaseModel):
    """Strategy calibration metrics."""
    strategy_name: str
    calculation_date: datetime
    brier_score: Optional[float]
    log_score: Optional[float]
    expected_calibration_error: Optional[float]
    n_predictions: int
    n_bins: int
    calibration_curve: Optional[dict[str, Any]]
    is_well_calibrated: Optional[bool]
    simons_approved: Optional[bool]


class PredictionRecord(BaseModel):
    """Individual prediction record."""
    id: int
    strategy_name: str
    market_id: str
    outcome_id: Optional[str]
    predicted_probability: float
    actual_outcome: Optional[bool]
    prediction_timestamp: datetime
    resolution_timestamp: Optional[datetime]
    category: Optional[str]


@router.get("/strategies", response_model=list[CalibrationMetrics])
async def list_strategy_calibrations(
    limit: int = Query(50, ge=1, le=200, description="Maximum results"),
    well_calibrated_only: bool = Query(False, description="Show only well-calibrated"),
    session: AsyncSession = Depends(get_session),
):
    """
    List calibration metrics for all strategies.
    
    Shows which strategies have well-calibrated probability predictions.
    """
    try:
        query = select(StrategyCalibrationModel).order_by(
            StrategyCalibrationModel.calculation_date.desc()
        )
        
        if well_calibrated_only:
            query = query.filter(StrategyCalibrationModel.is_well_calibrated == True)
        
        query = query.limit(limit)
        
        result = await session.execute(query)
        calibrations = result.scalars().all()
        
        return [
            CalibrationMetrics(
                strategy_name=c.strategy_name,
                calculation_date=c.calculation_date,
                brier_score=float(c.brier_score) if c.brier_score else None,
                log_score=float(c.log_score) if c.log_score else None,
                expected_calibration_error=float(c.expected_calibration_error) if c.expected_calibration_error else None,
                n_predictions=c.n_predictions,
                n_bins=c.n_bins,
                calibration_curve=c.calibration_curve,
                is_well_calibrated=c.is_well_calibrated,
                simons_approved=c.simons_approved,
            )
            for c in calibrations
        ]
        
    except Exception as e:
        logger.error("list_strategy_calibrations_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to list calibrations: {str(e)}")


@router.get("/strategy/{strategy_name}", response_model=CalibrationMetrics)
async def get_strategy_calibration(
    strategy_name: str,
    session: AsyncSession = Depends(get_session),
):
    """
    Get latest calibration metrics for a specific strategy.
    
    Brier score: Lower is better (0 = perfect, 1 = worst)
    ECE (Expected Calibration Error): Lower is better (0 = perfect calibration)
    """
    try:
        query = (
            select(StrategyCalibrationModel)
            .filter(StrategyCalibrationModel.strategy_name == strategy_name)
            .order_by(StrategyCalibrationModel.calculation_date.desc())
            .limit(1)
        )
        
        result = await session.execute(query)
        calibration = result.scalars().first()
        
        if not calibration:
            raise HTTPException(
                status_code=404,
                detail=f"No calibration data found for strategy '{strategy_name}'"
            )
        
        return CalibrationMetrics(
            strategy_name=calibration.strategy_name,
            calculation_date=calibration.calculation_date,
            brier_score=float(calibration.brier_score) if calibration.brier_score else None,
            log_score=float(calibration.log_score) if calibration.log_score else None,
            expected_calibration_error=float(calibration.expected_calibration_error) if calibration.expected_calibration_error else None,
            n_predictions=calibration.n_predictions,
            n_bins=calibration.n_bins,
            calibration_curve=calibration.calibration_curve,
            is_well_calibrated=calibration.is_well_calibrated,
            simons_approved=calibration.simons_approved,
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("get_strategy_calibration_failed", strategy=strategy_name, error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to get calibration: {str(e)}")


@router.get("/predictions/recent", response_model=list[PredictionRecord])
async def get_recent_predictions(
    strategy_name: Optional[str] = Query(None, description="Filter by strategy"),
    resolved_only: bool = Query(False, description="Show only resolved predictions"),
    limit: int = Query(100, ge=1, le=500, description="Maximum results"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get recent strategy predictions.
    
    Shows individual predictions for calibration analysis.
    """
    try:
        query = select(StrategyPredictionModel).order_by(
            StrategyPredictionModel.prediction_timestamp.desc()
        )
        
        if strategy_name:
            query = query.filter(StrategyPredictionModel.strategy_name == strategy_name)
        if resolved_only:
            query = query.filter(StrategyPredictionModel.actual_outcome.isnot(None))
        
        query = query.limit(limit)
        
        result = await session.execute(query)
        predictions = result.scalars().all()
        
        return [
            PredictionRecord(
                id=p.id,
                strategy_name=p.strategy_name,
                market_id=p.market_id,
                outcome_id=p.outcome_id,
                predicted_probability=float(p.predicted_probability),
                actual_outcome=p.actual_outcome,
                prediction_timestamp=p.prediction_timestamp,
                resolution_timestamp=p.resolution_timestamp,
                category=p.category,
            )
            for p in predictions
        ]
        
    except Exception as e:
        logger.error("get_recent_predictions_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to get predictions: {str(e)}")


@router.get("/comparison", response_model=dict[str, Any])
async def compare_strategy_calibrations(
    strategy_names: str = Query(..., description="Comma-separated strategy names"),
    session: AsyncSession = Depends(get_session),
):
    """
    Compare calibration metrics across multiple strategies.
    
    Helps identify which strategies have the best probability predictions.
    """
    try:
        names = [n.strip() for n in strategy_names.split(',') if n.strip()]
        
        if len(names) < 2:
            raise HTTPException(
                status_code=400,
                detail="At least 2 strategies required for comparison"
            )
        
        # Get latest calibration for each strategy
        comparisons = {}
        for name in names:
            query = (
                select(StrategyCalibrationModel)
                .filter(StrategyCalibrationModel.strategy_name == name)
                .order_by(StrategyCalibrationModel.calculation_date.desc())
                .limit(1)
            )
            
            result = await session.execute(query)
            calibration = result.scalars().first()
            
            if calibration:
                comparisons[name] = {
                    "brier_score": float(calibration.brier_score) if calibration.brier_score else None,
                    "ece": float(calibration.expected_calibration_error) if calibration.expected_calibration_error else None,
                    "n_predictions": calibration.n_predictions,
                    "is_well_calibrated": calibration.is_well_calibrated,
                    "simons_approved": calibration.simons_approved,
                    "calculation_date": calibration.calculation_date.isoformat(),
                }
            else:
                comparisons[name] = None
        
        # Determine best strategy
        valid_strategies = {k: v for k, v in comparisons.items() if v and v["brier_score"] is not None}
        if valid_strategies:
            best_strategy = min(valid_strategies.items(), key=lambda x: x[1]["brier_score"])
            best_strategy_name = best_strategy[0]
        else:
            best_strategy_name = None
        
        return {
            "strategies": comparisons,
            "best_by_brier": best_strategy_name,
            "comparison_count": len(comparisons),
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("compare_calibrations_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to compare calibrations: {str(e)}")
