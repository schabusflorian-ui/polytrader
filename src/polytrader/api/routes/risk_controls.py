"""
API endpoints for risk control management (stop-loss, take-profit, trailing stops).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl
from polytrader.core.types import RiskControlStatus, RiskControlType
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories.risk_control_repository import RiskControlRepository

logger = get_logger(__name__)

router = APIRouter(prefix="/risk-controls", tags=["risk-controls"])


# Request/Response models
class CreateRiskControlRequest(BaseModel):
    """Request to create a new risk control."""

    position_id: str = Field(..., description="Position ID to attach control to")
    market_id: str = Field(..., description="Market ID")
    outcome_id: str = Field(..., description="Outcome ID")
    control_type: RiskControlType = Field(..., description="Type of risk control")
    trigger_price: Optional[Decimal] = Field(None, description="Price trigger")
    trigger_pnl_pct: Optional[float] = Field(None, description="P&L percentage trigger")
    trailing_distance: Optional[Decimal] = Field(None, description="Trailing stop distance")
    time_based_exit_hours: Optional[float] = Field(None, description="Hours until auto-exit")


class UpdateRiskControlRequest(BaseModel):
    """Request to update a risk control."""

    trigger_price: Optional[Decimal] = None
    trigger_pnl_pct: Optional[float] = None
    trailing_distance: Optional[Decimal] = None


class RiskControlResponse(BaseModel):
    """Response with risk control details."""

    control_id: str
    position_id: str
    market_id: str
    outcome_id: str
    control_type: str
    trigger_price: Optional[Decimal]
    trigger_pnl_pct: Optional[float]
    trailing_distance: Optional[Decimal]
    trailing_high_water_mark: Optional[Decimal]
    status: str
    created_at: datetime
    triggered_at: Optional[datetime]
    trigger_reason: Optional[str]
    exit_order_id: Optional[str]

    class Config:
        """Pydantic config."""
        from_attributes = True


class RiskControlListResponse(BaseModel):
    """Response with list of risk controls."""

    controls: list[RiskControlResponse]
    total: int


def get_db_session():
    """Dependency to get database session with explicit cleanup.

    Uses explicit try/except/finally to guarantee session cleanup
    even if HTTPException is raised before endpoint exception handlers.
    This prevents idle-in-transaction connections.
    """
    db = get_database()
    session = None
    try:
        session = db.SessionLocal()
        yield session
        session.commit()
    except Exception:
        if session:
            session.rollback()
        raise
    finally:
        if session:
            session.close()


@router.post("/", response_model=RiskControlResponse, status_code=201)
def create_risk_control(
    request: CreateRiskControlRequest,
    session: Session = Depends(get_db_session),
) -> RiskControlResponse:
    """Create a new risk control.

    Args:
        request: Risk control parameters.
        session: Database session.

    Returns:
        Created risk control.

    Raises:
        HTTPException: If creation fails.
    """
    try:
        # Calculate time-based exit if specified
        time_based_exit_at = None
        if request.time_based_exit_hours:
            time_based_exit_at = datetime.now(timezone.utc) + \
                timedelta(hours=request.time_based_exit_hours)

        # Create domain model
        control = RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=request.position_id,
            market_id=request.market_id,
            outcome_id=request.outcome_id,
            control_type=request.control_type,
            trigger_price=request.trigger_price,
            trigger_pnl_pct=request.trigger_pnl_pct,
            trailing_distance=request.trailing_distance,
            time_based_exit_at=time_based_exit_at,
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.now(timezone.utc),
        )

        # Save to database
        repo = RiskControlRepository(session)
        db_control = repo.create(control)
        session.commit()

        logger.info(
            "risk_control_created_api",
            control_id=control.control_id,
            type=control.control_type,
        )

        return RiskControlResponse.model_validate(db_control)

    except Exception as e:
        session.rollback()
        logger.error("create_risk_control_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{control_id}", response_model=RiskControlResponse)
def get_risk_control(
    control_id: str,
    session: Session = Depends(get_db_session),
) -> RiskControlResponse:
    """Get risk control by ID.

    Args:
        control_id: Control identifier.
        session: Database session.

    Returns:
        Risk control details.

    Raises:
        HTTPException: If not found.
    """
    repo = RiskControlRepository(session)
    db_control = repo.get(control_id)

    if not db_control:
        raise HTTPException(status_code=404, detail="Risk control not found")

    return RiskControlResponse.model_validate(db_control)


@router.get("/position/{position_id}", response_model=RiskControlListResponse)
def get_controls_by_position(
    position_id: str,
    active_only: bool = Query(False, description="Only return active controls"),
    session: Session = Depends(get_db_session),
) -> RiskControlListResponse:
    """Get all risk controls for a position.

    Args:
        position_id: Position identifier.
        active_only: If True, only return active controls.
        session: Database session.

    Returns:
        List of risk controls.
    """
    repo = RiskControlRepository(session)
    db_controls = repo.get_by_position(position_id, active_only=active_only)

    return RiskControlListResponse(
        controls=[RiskControlResponse.model_validate(c) for c in db_controls],
        total=len(db_controls),
    )


@router.get("/", response_model=RiskControlListResponse)
def list_active_controls(
    limit: int = Query(100, ge=1, le=1000),
    session: Session = Depends(get_db_session),
) -> RiskControlListResponse:
    """List all active risk controls.

    Args:
        limit: Maximum number of results.
        session: Database session.

    Returns:
        List of active risk controls.
    """
    repo = RiskControlRepository(session)
    db_controls = repo.get_active_controls(limit=limit)

    return RiskControlListResponse(
        controls=[RiskControlResponse.model_validate(c) for c in db_controls],
        total=len(db_controls),
    )


@router.patch("/{control_id}", response_model=RiskControlResponse)
def update_risk_control(
    control_id: str,
    request: UpdateRiskControlRequest,
    session: Session = Depends(get_db_session),
) -> RiskControlResponse:
    """Update a risk control's trigger levels.

    Args:
        control_id: Control identifier.
        request: Update parameters.
        session: Database session.

    Returns:
        Updated risk control.

    Raises:
        HTTPException: If not found or update fails.
    """
    try:
        repo = RiskControlRepository(session)
        db_control = repo.get(control_id)

        if not db_control:
            raise HTTPException(status_code=404, detail="Risk control not found")

        # Update fields
        if request.trigger_price is not None:
            db_control.trigger_price = request.trigger_price

        if request.trigger_pnl_pct is not None:
            db_control.trigger_pnl_pct = Decimal(str(request.trigger_pnl_pct))

        if request.trailing_distance is not None:
            db_control.trailing_distance = request.trailing_distance

        session.commit()

        logger.info("risk_control_updated_api", control_id=control_id)

        return RiskControlResponse.model_validate(db_control)

    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        logger.error("update_risk_control_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/{control_id}", status_code=204)
def cancel_risk_control(
    control_id: str,
    session: Session = Depends(get_db_session),
) -> None:
    """Cancel a risk control.

    Args:
        control_id: Control identifier.
        session: Database session.

    Raises:
        HTTPException: If not found or cancellation fails.
    """
    try:
        repo = RiskControlRepository(session)
        repo.cancel(control_id)
        session.commit()

        logger.info("risk_control_cancelled_api", control_id=control_id)

    except Exception as e:
        session.rollback()
        logger.error("cancel_risk_control_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/history/triggered", response_model=RiskControlListResponse)
def get_triggered_controls(
    start_date: Optional[datetime] = Query(None, description="Start date filter"),
    end_date: Optional[datetime] = Query(None, description="End date filter"),
    limit: int = Query(100, ge=1, le=1000),
    session: Session = Depends(get_db_session),
) -> RiskControlListResponse:
    """Get history of triggered risk controls.

    Args:
        start_date: Start date for filter (optional).
        end_date: End date for filter (optional).
        limit: Maximum number of results.
        session: Database session.

    Returns:
        List of triggered risk controls.
    """
    repo = RiskControlRepository(session)
    db_controls = repo.get_triggered_controls(
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )

    return RiskControlListResponse(
        controls=[RiskControlResponse.model_validate(c) for c in db_controls],
        total=len(db_controls),
    )


@router.get("/statistics/summary")
def get_risk_control_statistics(
    session: Session = Depends(get_db_session),
) -> dict:
    """Get summary statistics for risk controls.

    Args:
        session: Database session.

    Returns:
        Dictionary with statistics.
    """
    repo = RiskControlRepository(session)

    active_count = repo.count_active()
    triggered_controls = repo.get_triggered_controls(limit=1000)

    # Calculate trigger rates by type
    trigger_counts = {}
    for control in triggered_controls:
        control_type = control.control_type
        trigger_counts[control_type] = trigger_counts.get(control_type, 0) + 1

    return {
        "active_controls": active_count,
        "total_triggered": len(triggered_controls),
        "trigger_counts_by_type": trigger_counts,
    }
