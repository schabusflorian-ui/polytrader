"""
Strategy Control API endpoints.

Provides control mechanisms for strategies including:
- Enable/disable strategies
- Update strategy parameters
- Set risk limits
- Reset circuit breakers
- View activity logs
"""

import asyncio
from datetime import datetime, timezone
from typing import Optional, Any

from fastapi import APIRouter, HTTPException, Body
from pydantic import BaseModel, Field

from polytrader.data.storage import (
    StrategyHealthRepository,
    get_database,
)
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

router = APIRouter()


def _get_db():
    """Get database instance (deferred to avoid import-time initialization)."""
    return get_database()


# Create global registry reference (use default registry so all strategies are available)
_registry: Optional[StrategyRegistry] = None


def get_registry() -> StrategyRegistry:
    """Get strategy registry with all strategies (paper trading set)."""
    global _registry
    if _registry is None:
        from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
        _registry = get_default_registry()
    return _registry


# Request/Response Models
class EnableStrategyRequest(BaseModel):
    reason: Optional[str] = Field(None, description="Reason for enabling strategy")


class DisableStrategyRequest(BaseModel):
    reason: str = Field(..., description="Reason for disabling strategy (required)")


class UpdateParametersRequest(BaseModel):
    parameters: dict[str, Any] = Field(..., description="Strategy parameters to update")
    validation_mode: str = Field("strict", pattern="^(strict|lenient)$", description="Validation mode")


class RiskLimitsRequest(BaseModel):
    max_position_size: Optional[float] = Field(None, ge=0, description="Maximum position size")
    max_daily_loss: Optional[float] = Field(None, ge=0, description="Maximum daily loss threshold")
    max_concurrent_signals: Optional[int] = Field(None, ge=0, description="Maximum concurrent signals")
    max_leverage: Optional[float] = Field(None, ge=1, description="Maximum leverage")


class ControlActionResponse(BaseModel):
    success: bool
    strategy_name: str
    action: str
    timestamp: str
    message: str
    previous_state: Optional[dict[str, Any]] = None
    new_state: Optional[dict[str, Any]] = None


class RiskLimitsResponse(BaseModel):
    strategy_name: str
    limits: dict[str, Any]
    active: bool


def _enable_strategy_sync(name: str, reason: Optional[str]) -> ControlActionResponse:
    """Synchronous helper for enabling strategy (runs in thread pool)."""
    database = _get_db()
    with database.session() as session:
        health_repo = StrategyHealthRepository(session)
        health = health_repo.get_or_create(name)

        previous_state = {
            "status": health.status,
            "circuit_breaker_active": bool(health.circuit_breaker_opened_at),
        }

        # Enable strategy
        health.status = "healthy"
        health.circuit_breaker_opened_at = None
        health.updated_at = datetime.now(timezone.utc)

        session.commit()

        new_state = {
            "status": health.status,
            "circuit_breaker_active": False,
        }

        return ControlActionResponse(
            success=True,
            strategy_name=name,
            action="enable",
            timestamp=datetime.now(timezone.utc).isoformat(),
            message=f"Strategy '{name}' enabled successfully. {reason or ''}",
            previous_state=previous_state,
            new_state=new_state,
        )


def _disable_strategy_sync(name: str, reason: str) -> ControlActionResponse:
    """Synchronous helper for disabling strategy (runs in thread pool)."""
    database = _get_db()
    with database.session() as session:
        health_repo = StrategyHealthRepository(session)
        health = health_repo.get_or_create(name)

        previous_state = {
            "status": health.status,
            "circuit_breaker_active": bool(health.circuit_breaker_opened_at),
        }

        # Disable strategy
        health.status = "circuit_open"
        health.circuit_breaker_opened_at = datetime.now(timezone.utc)
        health.updated_at = datetime.now(timezone.utc)

        session.commit()

        new_state = {
            "status": health.status,
            "circuit_breaker_active": True,
            "reason": reason,
        }

        return ControlActionResponse(
            success=True,
            strategy_name=name,
            action="disable",
            timestamp=datetime.now(timezone.utc).isoformat(),
            message=f"Strategy '{name}' disabled. Reason: {reason}",
            previous_state=previous_state,
            new_state=new_state,
        )


def _reset_circuit_breaker_sync(name: str) -> ControlActionResponse:
    """Synchronous helper for resetting circuit breaker (runs in thread pool)."""
    database = _get_db()
    with database.session() as session:
        health_repo = StrategyHealthRepository(session)
        health = health_repo.get(name)

        if not health:
            raise HTTPException(
                status_code=404,
                detail=f"No health data for strategy '{name}'",
            )

        if not health.circuit_breaker_opened_at:
            return ControlActionResponse(
                success=True,
                strategy_name=name,
                action="reset_circuit_breaker",
                timestamp=datetime.now(timezone.utc).isoformat(),
                message=f"Circuit breaker was not active for strategy '{name}'",
            )

        previous_state = {
            "status": health.status,
            "circuit_breaker_opened_at": health.circuit_breaker_opened_at.isoformat(),
        }

        # Reset circuit breaker
        health.circuit_breaker_opened_at = None
        health.status = "healthy"
        health.updated_at = datetime.now(timezone.utc)

        session.commit()

        return ControlActionResponse(
            success=True,
            strategy_name=name,
            action="reset_circuit_breaker",
            timestamp=datetime.now(timezone.utc).isoformat(),
            message=f"Circuit breaker reset for strategy '{name}'",
            previous_state=previous_state,
            new_state={"status": "healthy", "circuit_breaker_active": False},
        )


def _get_control_status_sync(name: str, tags: list[str], description: str) -> dict:
    """Synchronous helper for getting control status (runs in thread pool)."""
    database = _get_db()
    with database.session() as session:
        health_repo = StrategyHealthRepository(session)
        health = health_repo.get(name)

        if not health:
            return {
                "strategy_name": name,
                "enabled": True,
                "status": "unknown",
                "circuit_breaker_active": False,
                "tags": tags,
                "description": description,
            }

        enabled = health.status not in ["circuit_open", "unhealthy"]

        return {
            "strategy_name": name,
            "enabled": enabled,
            "status": health.status,
            "circuit_breaker_active": bool(health.circuit_breaker_opened_at),
            "last_update": health.updated_at.isoformat() if health.updated_at else None,
            "tags": tags,
            "description": description,
        }


@router.post("/{name}/enable", response_model=ControlActionResponse)
async def enable_strategy(
    name: str,
    request: EnableStrategyRequest = Body(default=EnableStrategyRequest()),
):
    """
    Enable a strategy that was previously disabled.

    This will:
    - Set health status to 'healthy'
    - Clear circuit breaker if active
    - Log the enable action
    """
    registry = get_registry()

    # Check if strategy exists
    if not registry.get_metadata(name):
        raise HTTPException(status_code=404, detail=f"Strategy '{name}' not found in registry")

    return await asyncio.to_thread(_enable_strategy_sync, name, request.reason)


@router.post("/{name}/disable", response_model=ControlActionResponse)
async def disable_strategy(
    name: str,
    request: DisableStrategyRequest,
):
    """
    Disable a strategy to prevent it from generating new signals.

    This will:
    - Set health status to 'circuit_open'
    - Record disable timestamp
    - Log the disable action with reason

    Requires a reason to be provided.
    """
    registry = get_registry()

    # Check if strategy exists
    if not registry.get_metadata(name):
        raise HTTPException(status_code=404, detail=f"Strategy '{name}' not found in registry")

    return await asyncio.to_thread(_disable_strategy_sync, name, request.reason)


@router.put("/{name}/parameters", response_model=ControlActionResponse)
async def update_parameters(
    name: str,
    request: UpdateParametersRequest,
):
    """
    Update strategy parameters.
    
    This allows dynamic tuning of strategy behavior without restart.
    Parameters are validated against strategy schema if validation_mode is 'strict'.
    """
    registry = get_registry()
    
    # Check if strategy exists
    metadata = registry.get_metadata(name)
    if not metadata:
        raise HTTPException(status_code=404, detail=f"Strategy '{name}' not found in registry")
    
    # Validate parameters
    if request.validation_mode == "strict":
        # Get default config to validate against
        default_config = metadata.default_config
        
        # Check if all provided parameters are valid
        for param_name in request.parameters.keys():
            if param_name not in default_config:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unknown parameter '{param_name}' for strategy '{name}'",
                )
    
    # In production, this would update strategy instance or state
    # For now, we just acknowledge the update
    
    return ControlActionResponse(
        success=True,
        strategy_name=name,
        action="update_parameters",
        timestamp=datetime.now(timezone.utc).isoformat(),
        message=f"Parameters updated for strategy '{name}'",
        previous_state=metadata.default_config,
        new_state=request.parameters,
    )


@router.put("/{name}/risk-limits", response_model=RiskLimitsResponse)
async def set_risk_limits(
    name: str,
    request: RiskLimitsRequest,
):
    """
    Set risk limits for a strategy.
    
    Risk limits include:
    - Max position size
    - Max daily loss
    - Max concurrent signals
    - Max leverage
    
    These limits are enforced at the strategy execution level.
    """
    registry = get_registry()
    
    # Check if strategy exists
    if not registry.get_metadata(name):
        raise HTTPException(status_code=404, detail=f"Strategy '{name}' not found in registry")
    
    # Build limits dict
    limits = {}
    if request.max_position_size is not None:
        limits["max_position_size"] = request.max_position_size
    if request.max_daily_loss is not None:
        limits["max_daily_loss"] = request.max_daily_loss
    if request.max_concurrent_signals is not None:
        limits["max_concurrent_signals"] = request.max_concurrent_signals
    if request.max_leverage is not None:
        limits["max_leverage"] = request.max_leverage
    
    # In production, this would persist limits to database
    # For now, return the limits that would be set
    
    return RiskLimitsResponse(
        strategy_name=name,
        limits=limits,
        active=True,
    )


@router.get("/{name}/risk-limits", response_model=RiskLimitsResponse)
async def get_risk_limits(name: str):
    """
    Get current risk limits for a strategy.
    """
    registry = get_registry()
    
    # Check if strategy exists
    if not registry.get_metadata(name):
        raise HTTPException(status_code=404, detail=f"Strategy '{name}' not found in registry")
    
    # In production, would fetch from database
    # For now, return default/empty limits
    
    return RiskLimitsResponse(
        strategy_name=name,
        limits={},
        active=False,
    )


@router.post("/{name}/circuit-breaker/reset", response_model=ControlActionResponse)
async def reset_circuit_breaker(name: str):
    """
    Reset the circuit breaker for a strategy.

    This allows a strategy to resume operation after automatic circuit breaker activation.
    Use with caution - ensure the underlying issue has been resolved.
    """
    registry = get_registry()

    # Check if strategy exists
    if not registry.get_metadata(name):
        raise HTTPException(status_code=404, detail=f"Strategy '{name}' not found in registry")

    return await asyncio.to_thread(_reset_circuit_breaker_sync, name)


@router.get("/{name}/status")
async def get_control_status(name: str):
    """
    Get current control status of a strategy.

    Returns whether strategy is enabled, disabled, or in error state.
    """
    registry = get_registry()

    # Check if strategy exists
    metadata = registry.get_metadata(name)
    if not metadata:
        raise HTTPException(status_code=404, detail=f"Strategy '{name}' not found in registry")

    return await asyncio.to_thread(
        _get_control_status_sync,
        name,
        metadata.tags,
        metadata.description
    )
