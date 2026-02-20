"""
Safety Control API endpoints.

Provides control mechanisms for system safety including:
- Kill switch activate/deactivate/status
- Manual reconciliation trigger
- System safety status overview

CRITICAL: These endpoints control trading safety mechanisms.
Simple API key authentication required for mutating operations.
"""

import secrets
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.orchestration.kill_switch import (
    KillSwitch,
    KillSwitchState,
    KillSwitchTrigger,
    get_kill_switch,
)

logger = get_logger(__name__)

router = APIRouter()


# =============================================================================
# Authentication
# =============================================================================


async def verify_safety_api_key(
    x_safety_api_key: str = Header(..., alias="X-Safety-API-Key"),
) -> str:
    """Verify the safety API key header.

    Raises:
        HTTPException 401: If key is missing.
        HTTPException 403: If key is provided but doesn't match.
        HTTPException 500: If SAFETY_API_KEY not configured.
    """
    settings = get_settings()
    expected_key = settings.safety_api_key

    if not expected_key:
        logger.error("safety_api_key_not_configured")
        raise HTTPException(
            status_code=500,
            detail="SAFETY_API_KEY not configured on server. Set via environment variable.",
        )

    # Use secrets.compare_digest for timing-safe comparison
    if not secrets.compare_digest(x_safety_api_key, expected_key.get_secret_value()):
        logger.warning(
            "safety_api_key_invalid",
            remote_key_prefix=x_safety_api_key[:8] + "..." if len(x_safety_api_key) > 8 else "***",
        )
        raise HTTPException(
            status_code=403,
            detail="Invalid safety API key",
        )

    return x_safety_api_key


async def optional_safety_api_key(
    x_safety_api_key: Optional[str] = Header(None, alias="X-Safety-API-Key"),
) -> Optional[str]:
    """Optional API key for read-only endpoints that can benefit from auth logging."""
    return x_safety_api_key


# =============================================================================
# Request/Response Models
# =============================================================================


class KillSwitchActivateRequest(BaseModel):
    """Request to activate kill switch."""

    reason: str = Field(
        ...,
        min_length=5,
        description="Reason for activation (required, min 5 chars)",
    )
    triggered_by: str = Field(
        default="api",
        pattern="^(manual|api|stress_test)$",
        description="Who triggered activation",
    )
    close_positions: bool = Field(
        default=False,
        description="Close all positions (DANGEROUS - use with caution)",
    )
    dry_run: bool = Field(
        default=True,
        description="If True, only simulate activation without changing state",
    )


class KillSwitchDeactivateRequest(BaseModel):
    """Request to deactivate kill switch."""

    deactivated_by: str = Field(
        default="api",
        description="Who is deactivating",
    )
    confirmation: str = Field(
        ...,
        description="Must be 'CONFIRM_RESUME_TRADING' to proceed",
    )
    dry_run: bool = Field(
        default=True,
        description="If True, only simulate deactivation without changing state",
    )


class KillSwitchStateResponse(BaseModel):
    """Kill switch state response."""

    is_active: bool
    activated_at: Optional[str] = None
    activated_by: Optional[str] = None
    activation_reason: Optional[str] = None
    signal_generation_stopped: bool = False
    pending_orders_cancelled: bool = False
    positions_closed: bool = False
    last_check_time: Optional[str] = None


class KillSwitchActionResponse(BaseModel):
    """Response after kill switch action."""

    success: bool
    action: str
    dry_run: bool
    timestamp: str
    previous_state: dict
    new_state: dict
    message: str


class ReconciliationTriggerRequest(BaseModel):
    """Request to trigger manual reconciliation."""

    dry_run: bool = Field(
        default=True,
        description="If True, run reconciliation but don't trigger kill switch on mismatch",
    )
    check_type: str = Field(
        default="manual",
        pattern="^(manual|api_test)$",
        description="Type of reconciliation check",
    )


class PositionMismatchResponse(BaseModel):
    """Single position mismatch detail."""

    market_id: str
    outcome_id: str
    local_quantity: str
    broker_quantity: str
    difference: str
    difference_pct: str


class ReconciliationResponse(BaseModel):
    """Reconciliation result response."""

    success: bool
    check_time: str
    dry_run: bool
    total_positions: int
    mismatch_count: int
    has_critical_mismatch: bool
    mismatches: list[PositionMismatchResponse]
    kill_switch_triggered: bool
    duration_ms: float
    message: str


class CircuitBreakerStatusResponse(BaseModel):
    """Circuit breaker status."""

    name: str
    state: str
    failure_count: int
    last_failure_time: Optional[str] = None


class SystemSafetyStatusResponse(BaseModel):
    """Aggregated system safety status."""

    timestamp: str
    overall_status: str  # "safe", "warning", "critical"
    kill_switch: KillSwitchStateResponse
    circuit_breakers: list[CircuitBreakerStatusResponse]
    last_reconciliation: Optional[dict] = None
    trading_halted: bool
    warnings: list[str]


# =============================================================================
# Helper Functions
# =============================================================================


def _kill_switch_state_to_dict(state: KillSwitchState) -> dict:
    """Convert KillSwitchState to dict for response."""
    return {
        "is_active": state.is_active,
        "activated_at": state.activated_at.isoformat() if state.activated_at else None,
        "activated_by": state.activated_by,
        "activation_reason": state.activation_reason,
        "signal_generation_stopped": state.signal_generation_stopped,
        "pending_orders_cancelled": state.pending_orders_cancelled,
        "positions_closed": state.positions_closed,
    }


def _kill_switch_state_to_response(state: KillSwitchState) -> KillSwitchStateResponse:
    """Convert KillSwitchState to response model."""
    return KillSwitchStateResponse(
        is_active=state.is_active,
        activated_at=state.activated_at.isoformat() if state.activated_at else None,
        activated_by=state.activated_by,
        activation_reason=state.activation_reason,
        signal_generation_stopped=state.signal_generation_stopped,
        pending_orders_cancelled=state.pending_orders_cancelled,
        positions_closed=state.positions_closed,
    )


# =============================================================================
# Kill Switch Endpoints
# =============================================================================


@router.get("/kill-switch", response_model=KillSwitchStateResponse)
async def get_kill_switch_status():
    """
    Get current kill switch state.

    Returns the current status of the kill switch including activation details.
    This is a read-only endpoint and does not require authentication.
    """
    kill_switch = get_kill_switch()
    state = kill_switch.get_state()

    logger.info("kill_switch_status_queried", is_active=state.is_active)

    return _kill_switch_state_to_response(state)


@router.post("/kill-switch/activate", response_model=KillSwitchActionResponse)
async def activate_kill_switch(
    request: KillSwitchActivateRequest,
    api_key: str = Depends(verify_safety_api_key),
):
    """
    Activate the kill switch to halt all trading.

    This is a CRITICAL safety operation. When activated:
    - Signal generation stops
    - No new orders are placed
    - Optionally closes all positions (if close_positions=True)

    Use dry_run=True (default) to test without changing state.

    Requires X-Safety-API-Key header.
    """
    kill_switch = get_kill_switch()
    current_state = kill_switch.get_state()
    previous_state_dict = _kill_switch_state_to_dict(current_state)

    logger.warning(
        "kill_switch_activate_requested",
        reason=request.reason,
        triggered_by=request.triggered_by,
        close_positions=request.close_positions,
        dry_run=request.dry_run,
        current_is_active=current_state.is_active,
    )

    if request.dry_run:
        # Dry run - don't actually change state
        return KillSwitchActionResponse(
            success=True,
            action="activate",
            dry_run=True,
            timestamp=datetime.now(timezone.utc).isoformat(),
            previous_state=previous_state_dict,
            new_state={
                "would_be_active": True,
                "reason": request.reason,
                "triggered_by": request.triggered_by,
            },
            message=f"DRY RUN: Kill switch WOULD be activated. Reason: {request.reason}",
        )

    if current_state.is_active:
        return KillSwitchActionResponse(
            success=True,
            action="activate",
            dry_run=False,
            timestamp=datetime.now(timezone.utc).isoformat(),
            previous_state=previous_state_dict,
            new_state=previous_state_dict,
            message="Kill switch is already active. No change made.",
        )

    # Map trigger string to enum
    trigger_map = {
        "manual": KillSwitchTrigger.MANUAL,
        "api": KillSwitchTrigger.MANUAL,  # API counts as manual
        "stress_test": KillSwitchTrigger.MANUAL,
    }
    trigger = trigger_map.get(request.triggered_by, KillSwitchTrigger.MANUAL)

    # Actually activate
    success = kill_switch.activate(
        reason=request.reason,
        triggered_by=trigger,
        close_positions=request.close_positions,
    )

    if not success:
        raise HTTPException(
            status_code=500,
            detail="Failed to activate kill switch. Check server logs.",
        )

    new_state = kill_switch.get_state()

    return KillSwitchActionResponse(
        success=True,
        action="activate",
        dry_run=False,
        timestamp=datetime.now(timezone.utc).isoformat(),
        previous_state=previous_state_dict,
        new_state=_kill_switch_state_to_dict(new_state),
        message=f"Kill switch ACTIVATED. Trading halted. Reason: {request.reason}",
    )


@router.post("/kill-switch/deactivate", response_model=KillSwitchActionResponse)
async def deactivate_kill_switch(
    request: KillSwitchDeactivateRequest,
    api_key: str = Depends(verify_safety_api_key),
):
    """
    Deactivate the kill switch to resume trading.

    CRITICAL: This resumes trading operations. Only do this after:
    - Understanding why the kill switch was activated
    - Resolving the underlying issue
    - Confirming it's safe to resume

    Requires confirmation string "CONFIRM_RESUME_TRADING".
    Use dry_run=True (default) to test without changing state.

    Requires X-Safety-API-Key header.
    """
    kill_switch = get_kill_switch()
    current_state = kill_switch.get_state()
    previous_state_dict = _kill_switch_state_to_dict(current_state)

    logger.warning(
        "kill_switch_deactivate_requested",
        deactivated_by=request.deactivated_by,
        dry_run=request.dry_run,
        current_is_active=current_state.is_active,
    )

    # Check confirmation
    if request.confirmation != "CONFIRM_RESUME_TRADING":
        raise HTTPException(
            status_code=400,
            detail="Invalid confirmation. Must be exactly 'CONFIRM_RESUME_TRADING'.",
        )

    if request.dry_run:
        return KillSwitchActionResponse(
            success=True,
            action="deactivate",
            dry_run=True,
            timestamp=datetime.now(timezone.utc).isoformat(),
            previous_state=previous_state_dict,
            new_state={"would_be_active": False},
            message="DRY RUN: Kill switch WOULD be deactivated. Trading WOULD resume.",
        )

    if not current_state.is_active:
        return KillSwitchActionResponse(
            success=True,
            action="deactivate",
            dry_run=False,
            timestamp=datetime.now(timezone.utc).isoformat(),
            previous_state=previous_state_dict,
            new_state=previous_state_dict,
            message="Kill switch is not active. No change made.",
        )

    # Actually deactivate
    success = kill_switch.deactivate(deactivated_by=request.deactivated_by)

    if not success:
        raise HTTPException(
            status_code=500,
            detail="Failed to deactivate kill switch. Check server logs.",
        )

    new_state = kill_switch.get_state()

    return KillSwitchActionResponse(
        success=True,
        action="deactivate",
        dry_run=False,
        timestamp=datetime.now(timezone.utc).isoformat(),
        previous_state=previous_state_dict,
        new_state=_kill_switch_state_to_dict(new_state),
        message="Kill switch DEACTIVATED. Trading resumed.",
    )


# =============================================================================
# Reconciliation Endpoints
# =============================================================================


@router.post("/reconciliation/trigger", response_model=ReconciliationResponse)
async def trigger_reconciliation(
    request: ReconciliationTriggerRequest,
    api_key: str = Depends(verify_safety_api_key),
):
    """
    Trigger a manual position reconciliation.

    Compares local database positions with broker positions.
    If dry_run=True (default), mismatches are reported but kill switch is NOT triggered.

    Requires X-Safety-API-Key header.
    """
    import time

    start_time = time.time()

    logger.info(
        "reconciliation_trigger_requested",
        dry_run=request.dry_run,
        check_type=request.check_type,
    )

    try:
        from polytrader.execution.reconciliation_service import (
            BrokerReconciliationService,
        )

        service = BrokerReconciliationService()
        report = service.reconcile_positions()

        duration_ms = (time.time() - start_time) * 1000

        # Convert mismatches to response format
        mismatches_response = [
            PositionMismatchResponse(
                market_id=m.market_id,
                outcome_id=m.outcome_id,
                local_quantity=str(m.local_quantity),
                broker_quantity=str(m.broker_quantity),
                difference=str(m.difference),
                difference_pct=str(m.difference_pct),
            )
            for m in report.mismatches
        ]

        kill_switch_triggered = False

        # If not dry_run and has critical mismatch, kill switch would be triggered
        # (The service triggers it automatically, but we track it here)
        if not request.dry_run and report.has_critical_mismatch:
            kill_switch_triggered = True
            message = f"CRITICAL: {report.mismatch_count} position mismatches detected. Kill switch triggered."
        elif report.has_critical_mismatch:
            message = f"DRY RUN: {report.mismatch_count} position mismatches detected. Kill switch NOT triggered (dry_run=True)."
        else:
            message = f"Reconciliation complete. {report.total_positions} positions checked, no critical mismatches."

        return ReconciliationResponse(
            success=True,
            check_time=report.check_time.isoformat(),
            dry_run=request.dry_run,
            total_positions=report.total_positions,
            mismatch_count=report.mismatch_count,
            has_critical_mismatch=report.has_critical_mismatch,
            mismatches=mismatches_response,
            kill_switch_triggered=kill_switch_triggered,
            duration_ms=duration_ms,
            message=message,
        )

    except Exception as e:
        logger.error(
            "reconciliation_trigger_failed",
            error=str(e),
            exc_info=True,
        )
        raise HTTPException(
            status_code=500,
            detail=f"Reconciliation failed: {str(e)}",
        )


# =============================================================================
# System Status Endpoint
# =============================================================================


@router.get("/status", response_model=SystemSafetyStatusResponse)
async def get_system_safety_status():
    """
    Get aggregated system safety status.

    Returns overall safety status combining:
    - Kill switch state
    - Circuit breaker states
    - Last reconciliation result

    This is a read-only endpoint and does not require authentication.
    """
    kill_switch = get_kill_switch()
    kill_switch_state = kill_switch.get_state()

    warnings: list[str] = []

    # Determine overall status
    if kill_switch_state.is_active:
        overall_status = "critical"
        warnings.append(f"Kill switch is ACTIVE: {kill_switch_state.activation_reason}")
    else:
        overall_status = "safe"

    # Get circuit breaker states (if available)
    circuit_breakers: list[CircuitBreakerStatusResponse] = []
    try:
        from polytrader.core.circuit_breaker import get_circuit_breaker_manager

        manager = get_circuit_breaker_manager()
        for name, breaker in manager.get_all().items():
            state = breaker.get_state()
            cb_response = CircuitBreakerStatusResponse(
                name=name,
                state=state.state.value if hasattr(state.state, "value") else str(state.state),
                failure_count=state.failure_count,
                last_failure_time=state.last_failure_time.isoformat() if state.last_failure_time else None,
            )
            circuit_breakers.append(cb_response)

            if state.state.value != "closed":
                overall_status = "warning" if overall_status == "safe" else overall_status
                warnings.append(f"Circuit breaker '{name}' is {state.state.value}")
    except Exception as e:
        logger.debug("circuit_breaker_status_unavailable", error=str(e))

    trading_halted = kill_switch_state.is_active

    return SystemSafetyStatusResponse(
        timestamp=datetime.now(timezone.utc).isoformat(),
        overall_status=overall_status,
        kill_switch=_kill_switch_state_to_response(kill_switch_state),
        circuit_breakers=circuit_breakers,
        last_reconciliation=None,  # TODO: Store and retrieve last reconciliation
        trading_halted=trading_halted,
        warnings=warnings,
    )


# =============================================================================
# Circuit Breaker Endpoints
# =============================================================================


@router.get("/circuit-breakers", response_model=list[CircuitBreakerStatusResponse])
async def list_circuit_breakers():
    """
    List all circuit breakers and their states.

    This is a read-only endpoint and does not require authentication.
    """
    circuit_breakers: list[CircuitBreakerStatusResponse] = []

    try:
        from polytrader.core.circuit_breaker import get_circuit_breaker_manager

        manager = get_circuit_breaker_manager()
        for name, breaker in manager.get_all().items():
            state = breaker.get_state()
            cb_response = CircuitBreakerStatusResponse(
                name=name,
                state=state.state.value if hasattr(state.state, "value") else str(state.state),
                failure_count=state.failure_count,
                last_failure_time=state.last_failure_time.isoformat() if state.last_failure_time else None,
            )
            circuit_breakers.append(cb_response)
    except Exception as e:
        logger.warning("circuit_breaker_list_failed", error=str(e))

    return circuit_breakers
