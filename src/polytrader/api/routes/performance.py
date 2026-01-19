"""
Performance monitoring API endpoints.
"""

from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from polytrader.api.models import (
    HealthMetrics,
    PerformanceMetrics,
    StrategyResultResponse,
)
from polytrader.data.storage import (
    Database,
    StrategyHealthRepository,
    StrategyPerformanceRepository,
    StrategyResultRepository,
    get_database,
)

router = APIRouter()
database: Database = get_database()


@router.get("/strategies", response_model=list[PerformanceMetrics])
async def list_strategy_performance():
    """List performance metrics for all strategies."""
    with database.session() as session:
        repo = StrategyPerformanceRepository(session)
        all_perf = repo.get_all()

        results = []
        for perf in all_perf:
            results.append(
                PerformanceMetrics(
                    strategy_name=perf.strategy_name,
                    total_signals=perf.total_signals,
                    total_trades=perf.total_trades,
                    profitable_trades=perf.profitable_trades,
                    total_pnl=perf.total_pnl,
                    win_rate=float(perf.win_rate) if perf.win_rate else 0.0,
                    average_pnl=perf.average_pnl,
                    last_signal_time=perf.last_signal_time,
                    last_trade_time=perf.last_trade_time,
                )
            )

        return results


@router.get("/strategies/{name}", response_model=PerformanceMetrics)
async def get_strategy_performance(name: str):
    """Get performance metrics for a specific strategy."""
    with database.session() as session:
        repo = StrategyPerformanceRepository(session)
        perf = repo.get(name)

        if not perf:
            raise HTTPException(
                status_code=404, detail=f"No performance data for strategy '{name}'"
            )

        return PerformanceMetrics(
            total_signals=perf.total_signals,
            total_trades=perf.total_trades,
            profitable_trades=perf.profitable_trades,
            total_pnl=perf.total_pnl,
            win_rate=float(perf.win_rate) if perf.win_rate else 0.0,
            average_pnl=perf.average_pnl,
            last_signal_time=perf.last_signal_time,
            last_trade_time=perf.last_trade_time,
        )


@router.get("/health", response_model=list[HealthMetrics])
async def list_strategy_health():
    """List health metrics for all strategies."""
    with database.session() as session:
        repo = StrategyHealthRepository(session)
        all_health = repo.get_all()

        results = []
        for health in all_health:
            results.append(
                HealthMetrics(
                    strategy_name=health.strategy_name,
                    status=health.status,
                    total_executions=health.total_executions,
                    error_count=health.error_count,
                    success_count=health.success_count,
                    average_latency_ms=float(health.average_latency_ms)
                    if health.average_latency_ms
                    else 0.0,
                    last_error_time=health.last_error_time,
                    last_success_time=health.last_success_time,
                    circuit_breaker_opened_at=health.circuit_breaker_opened_at,
                )
            )

        return results


@router.get("/health/{name}", response_model=HealthMetrics)
async def get_strategy_health(name: str):
    """Get health metrics for a specific strategy."""
    with database.session() as session:
        repo = StrategyHealthRepository(session)
        health = repo.get(name)

        if not health:
            raise HTTPException(
                status_code=404, detail=f"No health data for strategy '{name}'"
            )

        return HealthMetrics(
            status=health.status,
            total_executions=health.total_executions,
            error_count=health.error_count,
            success_count=health.success_count,
            average_latency_ms=float(health.average_latency_ms)
            if health.average_latency_ms
            else 0.0,
            last_error_time=health.last_error_time,
            last_success_time=health.last_success_time,
            circuit_breaker_opened_at=health.circuit_breaker_opened_at,
        )


@router.get("/results", response_model=list[StrategyResultResponse])
async def list_strategy_results(
    strategy_name: Optional[str] = Query(None, description="Filter by strategy name"),
    market_id: Optional[str] = Query(None, description="Filter by market ID"),
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of results"),
    since: Optional[datetime] = Query(None, description="Get results since this time"),
):
    """List strategy results with optional filters."""
    with database.session() as session:
        repo = StrategyResultRepository(session)

        # Use since parameter or default to last 24 hours
        since_time = since or (datetime.utcnow() - timedelta(days=1))

        results = repo.get_recent(
            strategy_name=strategy_name,
            market_id=market_id,
            limit=limit,
            since=since_time,
        )

        response_results = []
        for result in results:
            response_results.append(
                StrategyResultResponse(
                    id=result.id,
                    strategy_name=result.strategy_name,
                    market_id=result.market_id,
                    outcome_id=result.outcome_id,
                    signals_generated=result.signals_generated,
                    confidence=float(result.confidence) if result.confidence else 0.0,
                    market_conditions=result.market_conditions,
                    metadata=result.metadata,
                    execution_latency_ms=float(result.execution_latency_ms)
                    if result.execution_latency_ms
                    else 0.0,
                    timestamp=result.timestamp,
                )
            )

        return response_results
