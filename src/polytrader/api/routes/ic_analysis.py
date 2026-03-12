"""
IC (Information Coefficient) Analysis API endpoints.

Provides strategy validation metrics including:
- IC calculation (rank correlation between signals and returns)
- Rolling IC over time
- Strategy performance attribution
- Auto-disable recommendations
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from polytrader.api.models import (
    ICAnalysisResponse,
    ICStrategySummaryResponse,
    RollingICDataPoint,
)
from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.data.storage import get_database

# Lazy imports for heavy ML libraries (numpy, scipy)
# ICCalculator -> numpy, scipy
# Deferred to reduce API startup memory

logger = get_logger(__name__)
router = APIRouter(prefix="/analytics/ic", tags=["ic-analysis"])


@router.get("/strategy/{strategy_name}", response_model=ICAnalysisResponse)
async def get_strategy_ic(
    strategy_name: str,
    days_back: int = Query(30, ge=7, le=365, description="Number of days to analyze"),
):
    """
    Get IC analysis for a specific strategy.
    
    Calculates Information Coefficient (rank correlation) between signal strength
    and realized returns over the specified period.
    """
    try:
        # Lazy import to reduce startup memory
        from polytrader.analytics.ic_calculator import ICCalculator

        database = get_database()
        calculator = ICCalculator()

        # Get recent signals and their outcomes
        signal_outcome_pairs = await _fetch_signal_outcomes(
            database, strategy_name, days_back
        )
        
        if not signal_outcome_pairs:
            raise HTTPException(
                status_code=404,
                detail=f"No signal-outcome pairs found for strategy '{strategy_name}' in last {days_back} days"
            )
        
        # Calculate IC
        ic_analysis = calculator.calculate_ic(
            signal_outcome_pairs=signal_outcome_pairs,
            strategy_name=strategy_name,
            time_period_days=days_back,
        )
        
        return ICAnalysisResponse(
            strategy_name=ic_analysis.strategy_name,
            ic=ic_analysis.ic,
            ic_pvalue=ic_analysis.ic_pvalue,
            num_signals=ic_analysis.num_signals,
            time_period_days=ic_analysis.time_period_days,
            mean_return=ic_analysis.mean_return,
            win_rate=ic_analysis.win_rate,
            sharpe_ratio=ic_analysis.sharpe_ratio,
            status=ic_analysis.status,
            timestamp=ic_analysis.timestamp or datetime.now(timezone.utc),
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("ic_calculation_failed", strategy_name=strategy_name, error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to calculate IC: {str(e)}"
        )


@router.get("/summary", response_model=ICStrategySummaryResponse)
async def get_ic_summary(
    days_back: int = Query(30, ge=7, le=365, description="Number of days to analyze"),
):
    """
    Get IC analysis summary for all strategies.
    
    Returns IC metrics for all strategies that have generated signals
    in the specified period, ranked by IC value.
    """
    try:
        # Lazy import to reduce startup memory
        from polytrader.analytics.ic_calculator import ICCalculator

        database = get_database()
        calculator = ICCalculator()

        # Get all strategies with recent activity
        from polytrader.data.storage import SignalRepository
        from polytrader.data.storage.models import SignalModel
        
        with database.session() as session:
            cutoff_date = datetime.now(timezone.utc) - timedelta(days=days_back)
            
            # Get unique strategy names
            strategy_names = session.query(SignalModel.source).filter(
                SignalModel.timestamp >= cutoff_date
            ).distinct().all()
            
            strategy_names = [name[0] for name in strategy_names if name[0]]
        
        # Calculate IC for each strategy
        analyses = []
        for strategy_name in strategy_names:
            try:
                signal_outcome_pairs = await _fetch_signal_outcomes(
                    database, strategy_name, days_back
                )
                
                if signal_outcome_pairs and len(signal_outcome_pairs) >= 10:  # Minimum 10 signals
                    ic_analysis = calculator.calculate_ic(
                        signal_outcome_pairs=signal_outcome_pairs,
                        strategy_name=strategy_name,
                        time_period_days=days_back,
                    )
                    
                    analyses.append(ICAnalysisResponse(
                        strategy_name=ic_analysis.strategy_name,
                        ic=ic_analysis.ic,
                        ic_pvalue=ic_analysis.ic_pvalue,
                        num_signals=ic_analysis.num_signals,
                        time_period_days=ic_analysis.time_period_days,
                        mean_return=ic_analysis.mean_return,
                        win_rate=ic_analysis.win_rate,
                        sharpe_ratio=ic_analysis.sharpe_ratio,
                        status=ic_analysis.status,
                        timestamp=ic_analysis.timestamp or datetime.now(timezone.utc),
                    ))
            except Exception as e:
                logger.warning(
                    "ic_calculation_failed_for_strategy",
                    strategy_name=strategy_name,
                    error=str(e)
                )
                continue
        
        # Sort by IC (descending)
        analyses.sort(key=lambda x: x.ic, reverse=True)
        
        # Count by status
        strong_count = sum(1 for a in analyses if a.status == "STRONG")
        weak_count = sum(1 for a in analyses if a.status == "WEAK")
        negative_count = sum(1 for a in analyses if a.status == "NEGATIVE")
        
        return ICStrategySummaryResponse(
            strategies=analyses,
            total_strategies=len(analyses),
            strong_count=strong_count,
            weak_count=weak_count,
            negative_count=negative_count,
            analysis_timestamp=datetime.now(timezone.utc),
        )
        
    except Exception as e:
        logger.error("ic_summary_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to generate IC summary: {str(e)}"
        )


@router.get("/rolling/{strategy_name}", response_model=list[RollingICDataPoint])
async def get_rolling_ic(
    strategy_name: str,
    window_days: int = Query(30, ge=7, le=90, description="Rolling window size in days"),
    total_days: int = Query(90, ge=30, le=365, description="Total period to analyze"),
):
    """
    Get rolling IC over time for a strategy.
    
    Calculates IC using a rolling window to show how strategy performance
    has evolved over time.
    """
    try:
        # Lazy import to reduce startup memory
        from polytrader.analytics.ic_calculator import ICCalculator

        database = get_database()
        calculator = ICCalculator()

        # Calculate rolling IC for each window
        rolling_data = []
        
        for days_ago in range(0, total_days - window_days, 7):  # Weekly intervals
            end_date = datetime.now(timezone.utc) - timedelta(days=days_ago)
            start_date = end_date - timedelta(days=window_days)
            
            # Get signals in this window
            signal_outcome_pairs = await _fetch_signal_outcomes(
                database,
                strategy_name,
                window_days,
                end_date=end_date
            )
            
            if signal_outcome_pairs and len(signal_outcome_pairs) >= 10:
                ic_analysis = calculator.calculate_ic(
                    signal_outcome_pairs=signal_outcome_pairs,
                    strategy_name=strategy_name,
                    time_period_days=window_days,
                )
                
                rolling_data.append(RollingICDataPoint(
                    date=end_date,
                    ic=ic_analysis.ic,
                    num_signals=ic_analysis.num_signals,
                    win_rate=ic_analysis.win_rate,
                ))
        
        # Sort by date (oldest first)
        rolling_data.sort(key=lambda x: x.date)
        
        return rolling_data
        
    except Exception as e:
        logger.error("rolling_ic_failed", strategy_name=strategy_name, error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to calculate rolling IC: {str(e)}"
        )


async def _fetch_signal_outcomes(
    database,
    strategy_name: str,
    days_back: int,
    end_date: Optional[datetime] = None,
) -> list:
    """
    Fetch signals and match them with trade outcomes.
    
    This is a simplified implementation. In production, you'd want to:
    1. Match signals to actual executed trades
    2. Track entry/exit prices accurately
    3. Handle partial fills and rejections
    """
    # Lazy imports
    from polytrader.analytics.ic_calculator import SignalOutcomePair, TradeOutcome
    from polytrader.data.storage import SignalRepository, TradeRepository
    from polytrader.data.storage.models import SignalModel, TradeModel
    
    if end_date is None:
        end_date = datetime.now(timezone.utc)
    
    start_date = end_date - timedelta(days=days_back)
    
    with database.session() as session:
        # Get signals from strategy
        signals_query = session.query(SignalModel).filter(
            SignalModel.source == strategy_name,
            SignalModel.timestamp >= start_date,
            SignalModel.timestamp <= end_date,
        ).all()
        
        pairs = []
        
        for signal_model in signals_query:
            # Find corresponding trade(s)
            # Simplified: match by market and nearby timestamp
            trade = session.query(TradeModel).filter(
                TradeModel.market_id == signal_model.market_id,
                TradeModel.timestamp >= signal_model.timestamp,
                TradeModel.timestamp <= signal_model.timestamp + timedelta(hours=24),
            ).first()
            
            if trade:
                # Extract target_price and confidence from JSONB metadata
                # (SignalModel has no target_price/confidence columns — they're in metadata)
                meta = signal_model.signal_metadata or {}
                target_price = meta.get("target_price") or meta.get("fair_value")
                confidence = meta.get("confidence", 0.5)

                # Calculate return (simplified)
                if target_price:
                    return_pct = (float(trade.price) - float(target_price)) / float(target_price)
                else:
                    return_pct = 0.0

                signal = Signal(
                    market_id=signal_model.market_id,
                    outcome_id=signal_model.outcome_id,
                    direction=signal_model.direction,
                    strength=signal_model.strength,
                    target_price=target_price,
                    confidence=confidence,
                    source=signal_model.source or strategy_name,
                    timestamp=signal_model.timestamp,
                )
                
                outcome = TradeOutcome(
                    market_id=trade.market_id,
                    signal_timestamp=signal_model.timestamp,
                    entry_price=float(trade.price),
                    exit_price=float(trade.price) * (1 + return_pct),  # Simplified
                    return_pct=return_pct,
                    pnl=float(trade.quantity) * float(trade.price) * return_pct,
                    exit_timestamp=trade.timestamp + timedelta(hours=1),  # Simplified
                    strategy_name=strategy_name,
                )
                
                pairs.append(SignalOutcomePair(signal=signal, outcome=outcome))
        
        return pairs
