"""
Strategy API endpoints.
"""

import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException

from polytrader.api.models import (
    HealthMetrics,
    PerformanceMetrics,
    StrategyDetailResponse,
    StrategyResponse,
)
from polytrader.data.storage import (
    StrategyHealthRepository,
    StrategyPerformanceRepository,
    get_database,
)
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

router = APIRouter()


def _get_db():
    """Get database instance (deferred to avoid import-time initialization)."""
    return get_database()


# Use the default registry so API list matches paper trading and TradePlanner
_registry: Optional[StrategyRegistry] = None


def get_registry() -> StrategyRegistry:
    """Get strategy registry with all strategies registered (paper trading set)."""
    global _registry
    if _registry is None:
        from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
        _registry = get_default_registry()
    return _registry


def _get_strategy_details_sync(name: str) -> tuple[Optional[PerformanceMetrics], Optional[HealthMetrics]]:
    """Synchronous helper for getting strategy details (runs in thread pool)."""
    database = _get_db()

    # Get performance metrics
    performance: Optional[PerformanceMetrics] = None
    with database.session() as session:
        perf_repo = StrategyPerformanceRepository(session)
        perf_model = perf_repo.get(name)
        if perf_model:
            performance = PerformanceMetrics(
                total_signals=perf_model.total_signals,
                total_trades=perf_model.total_trades,
                profitable_trades=perf_model.profitable_trades,
                total_pnl=perf_model.total_pnl,
                win_rate=float(perf_model.win_rate) if perf_model.win_rate else 0.0,
                average_pnl=perf_model.average_pnl,
                last_signal_time=perf_model.last_signal_time,
                last_trade_time=perf_model.last_trade_time,
            )

    # Get health metrics
    health: Optional[HealthMetrics] = None
    with database.session() as session:
        health_repo = StrategyHealthRepository(session)
        health_model = health_repo.get(name)
        if health_model:
            health = HealthMetrics(
                status=health_model.status,
                total_executions=health_model.total_executions,
                error_count=health_model.error_count,
                success_count=health_model.success_count,
                average_latency_ms=float(health_model.average_latency_ms)
                if health_model.average_latency_ms
                else 0.0,
                last_error_time=health_model.last_error_time,
                last_success_time=health_model.last_success_time,
                circuit_breaker_opened_at=health_model.circuit_breaker_opened_at,
            )

    return performance, health


def _get_strategy_performance_sync(name: str) -> Optional[PerformanceMetrics]:
    """Synchronous helper for getting strategy performance (runs in thread pool)."""
    database = _get_db()
    with database.session() as session:
        perf_repo = StrategyPerformanceRepository(session)
        perf_model = perf_repo.get(name)

        if not perf_model:
            return None

        return PerformanceMetrics(
            total_signals=perf_model.total_signals,
            total_trades=perf_model.total_trades,
            profitable_trades=perf_model.profitable_trades,
            total_pnl=perf_model.total_pnl,
            win_rate=float(perf_model.win_rate) if perf_model.win_rate else 0.0,
            average_pnl=perf_model.average_pnl,
            last_signal_time=perf_model.last_signal_time,
            last_trade_time=perf_model.last_trade_time,
        )


def _get_strategy_health_sync(name: str) -> Optional[HealthMetrics]:
    """Synchronous helper for getting strategy health (runs in thread pool)."""
    database = _get_db()
    with database.session() as session:
        health_repo = StrategyHealthRepository(session)
        health_model = health_repo.get(name)

        if not health_model:
            return None

        return HealthMetrics(
            status=health_model.status,
            total_executions=health_model.total_executions,
            error_count=health_model.error_count,
            success_count=health_model.success_count,
            average_latency_ms=float(health_model.average_latency_ms)
            if health_model.average_latency_ms
            else 0.0,
            last_error_time=health_model.last_error_time,
            last_success_time=health_model.last_success_time,
            circuit_breaker_opened_at=health_model.circuit_breaker_opened_at,
        )


@router.get("", response_model=list[StrategyResponse])
async def list_strategies():
    """List all registered strategies."""
    registry = get_registry()
    strategy_names = registry.list_all()

    strategies = []
    for name in strategy_names:
        metadata = registry.get_metadata(name)
        if metadata:
            try:
                instance = registry.create_instance(name)
                strategies.append(
                    StrategyResponse(
                        name=name,
                        version=instance.version,
                        is_stateful=instance.is_stateful,
                        description=metadata.description,
                        tags=metadata.tags,
                    )
                )
            except Exception as e:
                # Skip strategies that can't be instantiated
                continue

    return strategies


@router.get("/{name}", response_model=StrategyDetailResponse)
async def get_strategy(name: str):
    """Get strategy details including performance and health."""
    registry = get_registry()
    metadata = registry.get_metadata(name)

    if not metadata:
        raise HTTPException(status_code=404, detail=f"Strategy '{name}' not found")

    try:
        instance = registry.create_instance(name)
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Cannot instantiate strategy: {str(e)}"
        )

    # Get performance and health metrics (runs in thread pool)
    performance, health = await asyncio.to_thread(_get_strategy_details_sync, name)

    return StrategyDetailResponse(
        name=name,
        version=instance.version,
        is_stateful=instance.is_stateful,
        description=metadata.description,
        tags=metadata.tags,
        performance=performance,
        health=health,
    )


@router.post("/{name}/validate")
async def validate_strategy(name: str):
    """Validate a strategy."""
    registry = get_registry()
    metadata = registry.get_metadata(name)

    if not metadata:
        raise HTTPException(status_code=404, detail=f"Strategy '{name}' not found")

    try:
        instance = registry.create_instance(name)
        # Basic validation: check if strategy can be instantiated
        validation_result = {
            "valid": True,
            "errors": [],
            "warnings": [],
        }

        # Check if strategy has required methods
        if not hasattr(instance, "analyze"):
            validation_result["valid"] = False
            validation_result["errors"].append("Strategy missing 'analyze' method")

        return validation_result
    except Exception as e:
        return {
            "valid": False,
            "errors": [str(e)],
            "warnings": [],
        }


@router.get("/{name}/performance", response_model=PerformanceMetrics)
async def get_strategy_performance(name: str):
    """Get strategy performance metrics."""
    registry = get_registry()
    if not registry.get_metadata(name):
        raise HTTPException(status_code=404, detail=f"Strategy '{name}' not found")

    perf = await asyncio.to_thread(_get_strategy_performance_sync, name)

    if not perf:
        raise HTTPException(
            status_code=404, detail=f"No performance data for strategy '{name}'"
        )

    return perf


@router.get("/{name}/health", response_model=HealthMetrics)
async def get_strategy_health(name: str):
    """Get strategy health metrics."""
    registry = get_registry()
    if not registry.get_metadata(name):
        raise HTTPException(status_code=404, detail=f"Strategy '{name}' not found")

    health = await asyncio.to_thread(_get_strategy_health_sync, name)

    if not health:
        raise HTTPException(
            status_code=404, detail=f"No health data for strategy '{name}'"
        )

    return health
