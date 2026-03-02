"""
Signal Evaluation API endpoints.

Provides inspection of integrated strategy evaluation results including:
- Edge calculations
- Kelly sizing recommendations
- Probability calibration
- Tail risk assessment
- Action recommendations
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from polytrader.api.models import (
    SignalEvaluationResponse,
    SignalEvaluationSummaryResponse,
)
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database

logger = get_logger(__name__)
router = APIRouter(prefix="/signals", tags=["signal-evaluation"])


def _extract_probability_from_metadata(
    metadata: dict, fallback: float
) -> float:
    """Extract actual probability estimate from persisted strategy metadata.

    Strategy metadata may contain ``estimated_prob`` or ``fair_value`` —
    both represent the strategy's estimate of the true outcome probability.
    We must NOT use ``confidence`` (signal certainty) as a probability.

    Falls back to *fallback* only when no probability field is present
    (backward compat with old records).
    """
    for key in ("estimated_prob", "fair_value"):
        val = metadata.get(key)
        if val is not None:
            try:
                prob = float(val)
                if 0.0 < prob < 1.0:
                    return prob
            except (TypeError, ValueError):
                continue
    return fallback


@router.get("/recent-evaluations", response_model=SignalEvaluationSummaryResponse)
async def get_recent_evaluations(
    limit: int = Query(50, ge=1, le=200, description="Maximum number of evaluations to return"),
    strategy_name: Optional[str] = Query(None, description="Filter by strategy name"),
    action: Optional[str] = Query(None, description="Filter by action (TAKE/SKIP/REDUCE)"),
    hours_back: int = Query(24, ge=1, le=168, description="Hours to look back"),
):
    """
    Get recent signal evaluations.
    
    Returns evaluations from the Integrated Strategy Evaluator showing
    edge calculations, Kelly recommendations, and action decisions.
    """
    try:
        database = get_database()
        
        # In production, this would query a signal_evaluations table
        # For now, we'll fetch from strategy_results with enhanced metadata
        from polytrader.data.storage import StrategyResultRepository
        from polytrader.data.storage.models import StrategyResultModel
        
        with database.session() as session:
            cutoff_time = datetime.now(timezone.utc) - timedelta(hours=hours_back)
            
            query = session.query(StrategyResultModel).filter(
                StrategyResultModel.timestamp >= cutoff_time
            )
            
            if strategy_name:
                query = query.filter(StrategyResultModel.strategy_name == strategy_name)
            
            results = query.order_by(StrategyResultModel.timestamp.desc()).limit(limit).all()
            
            evaluations = []
            take_count = skip_count = reduce_count = 0
            total_edge = total_confidence = 0.0
            
            for result in results:
                # Extract evaluation metadata (if stored)
                metadata = result.metadata or {}
                edge_data = metadata.get("edge_calculation", {})
                kelly_data = metadata.get("kelly_sizing", {})
                action = metadata.get("recommended_action", "UNKNOWN")
                
                # Count actions
                if action == "TAKE":
                    take_count += 1
                elif action == "SKIP":
                    skip_count += 1
                elif action == "REDUCE":
                    reduce_count += 1
                
                true_edge = edge_data.get("true_edge", 0.0)
                confidence = float(result.confidence) if result.confidence else 0.5

                # Extract actual probability estimate from metadata
                # (confidence != probability — see _resolve_estimated_prob)
                strategy_prob = _extract_probability_from_metadata(metadata, confidence)

                total_edge += true_edge
                total_confidence += confidence

                evaluations.append(SignalEvaluationResponse(
                    signal_id=result.id,
                    strategy_name=result.strategy_name,
                    market_id=result.market_id,
                    timestamp=result.timestamp,
                    strategy_probability=strategy_prob,
                    market_price=edge_data.get("market_price", 0.5),
                    true_edge=true_edge,
                    is_value_bet=edge_data.get("is_value_bet", False),
                    kelly_fraction=kelly_data.get("kelly_fraction"),
                    calibrated_probability=kelly_data.get("calibrated_probability"),
                    tail_risk_impact=metadata.get("tail_risk_impact"),
                    recommended_action=action,
                    confidence_score=confidence,
                    recommended_position_size=kelly_data.get("recommended_position_size"),
                    evaluation_metadata=metadata,
                ))
            
            count = len(evaluations)
            avg_edge = total_edge / count if count > 0 else 0.0
            avg_confidence = total_confidence / count if count > 0 else 0.0
            
            return SignalEvaluationSummaryResponse(
                evaluations=evaluations,
                total_count=count,
                take_count=take_count,
                skip_count=skip_count,
                reduce_count=reduce_count,
                avg_edge=avg_edge,
                avg_confidence=avg_confidence,
            )
        
    except Exception as e:
        logger.error("get_recent_evaluations_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to get recent evaluations: {str(e)}"
        )


@router.get("/evaluation/{signal_id}", response_model=SignalEvaluationResponse)
async def get_evaluation_detail(signal_id: str):
    """
    Get detailed evaluation for a specific signal.
    
    Returns complete evaluation breakdown including edge calculation,
    Kelly sizing, calibration, and risk assessment.
    """
    try:
        database = get_database()
        
        from polytrader.data.storage.models import StrategyResultModel
        
        with database.session() as session:
            result = session.query(StrategyResultModel).filter(
                StrategyResultModel.id == signal_id
            ).first()
            
            if not result:
                raise HTTPException(
                    status_code=404,
                    detail=f"Signal evaluation '{signal_id}' not found"
                )
            
            metadata = result.metadata or {}
            edge_data = metadata.get("edge_calculation", {})
            kelly_data = metadata.get("kelly_sizing", {})
            action = metadata.get("recommended_action", "UNKNOWN")
            confidence = float(result.confidence) if result.confidence else 0.5
            strategy_prob = _extract_probability_from_metadata(metadata, confidence)

            return SignalEvaluationResponse(
                signal_id=result.id,
                strategy_name=result.strategy_name,
                market_id=result.market_id,
                timestamp=result.timestamp,
                strategy_probability=strategy_prob,
                market_price=edge_data.get("market_price", 0.5),
                true_edge=edge_data.get("true_edge", 0.0),
                is_value_bet=edge_data.get("is_value_bet", False),
                kelly_fraction=kelly_data.get("kelly_fraction"),
                calibrated_probability=kelly_data.get("calibrated_probability"),
                tail_risk_impact=metadata.get("tail_risk_impact"),
                recommended_action=action,
                confidence_score=confidence,
                recommended_position_size=kelly_data.get("recommended_position_size"),
                evaluation_metadata=metadata,
            )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("get_evaluation_detail_failed", signal_id=signal_id, error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to get evaluation detail: {str(e)}"
        )
