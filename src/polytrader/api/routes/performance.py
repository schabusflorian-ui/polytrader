"""
Performance monitoring API endpoints.

NOTE: Database operations use asyncio.to_thread() to prevent blocking the event loop.
"""

import asyncio
from datetime import datetime, timedelta, timezone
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


def _get_db() -> Database:
    """Get database instance (deferred to avoid import-time initialization)."""
    return get_database()


def _list_strategy_performance_sync(limit: int) -> list[PerformanceMetrics]:
    """Synchronous helper for listing strategy performance (runs in thread pool)."""
    database = _get_db()
    with database.session() as session:
        repo = StrategyPerformanceRepository(session)
        all_perf = repo.get_all()

        # Apply limit
        all_perf = all_perf[:limit] if len(all_perf) > limit else all_perf

        return [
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
            for perf in all_perf
        ]


@router.get("/strategies", response_model=list[PerformanceMetrics])
async def list_strategy_performance(
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of results"),
):
    """List performance metrics for all strategies with pagination."""
    return await asyncio.to_thread(_list_strategy_performance_sync, limit)


def _get_strategy_performance_sync(name: str) -> Optional[PerformanceMetrics]:
    """Synchronous helper for getting strategy performance (runs in thread pool)."""
    database = _get_db()
    with database.session() as session:
        repo = StrategyPerformanceRepository(session)
        perf = repo.get(name)

        if not perf:
            return None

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


@router.get("/strategies/{name}", response_model=PerformanceMetrics)
async def get_strategy_performance(name: str):
    """Get performance metrics for a specific strategy."""
    result = await asyncio.to_thread(_get_strategy_performance_sync, name)

    if not result:
        raise HTTPException(
            status_code=404, detail=f"No performance data for strategy '{name}'"
        )

    return result


def _list_strategy_health_sync(limit: int) -> list[HealthMetrics]:
    """Synchronous helper for listing strategy health (runs in thread pool)."""
    database = _get_db()
    with database.session() as session:
        repo = StrategyHealthRepository(session)
        all_health = repo.get_all()

        # Apply limit
        all_health = all_health[:limit] if len(all_health) > limit else all_health

        return [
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
            for health in all_health
        ]


@router.get("/health", response_model=list[HealthMetrics])
async def list_strategy_health(
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of results"),
):
    """List health metrics for all strategies with pagination."""
    return await asyncio.to_thread(_list_strategy_health_sync, limit)


def _get_strategy_health_sync(name: str) -> Optional[HealthMetrics]:
    """Synchronous helper for getting strategy health (runs in thread pool)."""
    database = _get_db()
    with database.session() as session:
        repo = StrategyHealthRepository(session)
        health = repo.get(name)

        if not health:
            return None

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


@router.get("/health/{name}", response_model=HealthMetrics)
async def get_strategy_health(name: str):
    """Get health metrics for a specific strategy."""
    result = await asyncio.to_thread(_get_strategy_health_sync, name)

    if not result:
        raise HTTPException(
            status_code=404, detail=f"No health data for strategy '{name}'"
        )

    return result


def _list_strategy_results_sync(
    strategy_name: Optional[str],
    market_id: Optional[str],
    limit: int,
    since_time: datetime,
) -> list[StrategyResultResponse]:
    """Synchronous helper for listing strategy results (runs in thread pool)."""
    database = _get_db()
    with database.session() as session:
        repo = StrategyResultRepository(session)

        results = repo.get_recent(
            strategy_name=strategy_name,
            market_id=market_id,
            limit=limit,
            since=since_time,
        )

        return [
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
            for result in results
        ]


@router.get("/results", response_model=list[StrategyResultResponse])
async def list_strategy_results(
    strategy_name: Optional[str] = Query(None, description="Filter by strategy name"),
    market_id: Optional[str] = Query(None, description="Filter by market ID"),
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of results"),
    since: Optional[datetime] = Query(None, description="Get results since this time"),
):
    """List strategy results with optional filters."""
    since_time = since or (datetime.now(timezone.utc) - timedelta(days=1))
    return await asyncio.to_thread(
        _list_strategy_results_sync, strategy_name, market_id, limit, since_time
    )
