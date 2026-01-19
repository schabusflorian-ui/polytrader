"""
Strategy state management API endpoints.
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from polytrader.api.models import StrategyStateResponse
from polytrader.data.storage import StrategyStateRepository, get_database
from polytrader.core.logging import get_logger

logger = get_logger(__name__)
router = APIRouter()


class SaveStateRequest(BaseModel):
    """Request to save strategy state."""

    strategy_version: str
    state_data: dict
    state_version: str = "1.0.0"


@router.get("", response_model=list[StrategyStateResponse])
async def list_strategy_states(
    strategy_name: Optional[str] = Query(None, description="Filter by strategy name"),
):
    """List all strategy states."""
    try:
        database = get_database()
        with database.session() as session:
            repo = StrategyStateRepository(session)
            states = repo.list_states(strategy_name=strategy_name)

            return [
                StrategyStateResponse(
                    id=state.id,
                    strategy_name=state.strategy_name,
                    strategy_version=state.strategy_version,
                    state_data=state.state_data,
                    state_version=state.state_version,
                    created_at=state.created_at,
                    updated_at=state.updated_at,
                )
                for state in states
            ]
    except Exception as e:
        logger.error("list_strategy_states_failed", error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to list strategy states: {str(e)}")


@router.get("/{strategy_name}", response_model=StrategyStateResponse)
async def get_strategy_state(
    strategy_name: str,
    version: Optional[str] = Query(None, description="Strategy version (defaults to latest)"),
):
    """Get strategy state for a specific strategy."""
    try:
        database = get_database()
        with database.session() as session:
            repo = StrategyStateRepository(session)

            # If version not specified, get latest version
            if version is None:
                # Get all states for this strategy and find latest
                states = repo.list_states(strategy_name=strategy_name)
                if not states:
                    raise HTTPException(
                        status_code=404, detail=f"No state found for strategy {strategy_name}"
                    )
                # Sort by updated_at descending and get first
                states.sort(key=lambda s: s.updated_at, reverse=True)
                state = states[0]
            else:
                state_data = repo.load_state(strategy_name, version)
                if state_data is None:
                    raise HTTPException(
                        status_code=404,
                        detail=f"State not found for strategy {strategy_name} version {version}",
                    )
                # Get the state model
                states = repo.list_states(strategy_name=strategy_name)
                state = next((s for s in states if s.strategy_version == version), None)
                if not state:
                    raise HTTPException(
                        status_code=404,
                        detail=f"State not found for strategy {strategy_name} version {version}",
                    )

            return StrategyStateResponse(
                id=state.id,
                strategy_name=state.strategy_name,
                strategy_version=state.strategy_version,
                state_data=state.state_data,
                state_version=state.state_version,
                created_at=state.created_at,
                updated_at=state.updated_at,
            )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("get_strategy_state_failed", strategy_name=strategy_name, error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to get strategy state: {str(e)}")


@router.get("/{strategy_name}/{version}", response_model=StrategyStateResponse)
async def get_strategy_state_version(strategy_name: str, version: str):
    """Get strategy state for a specific strategy and version."""
    try:
        database = get_database()
        with database.session() as session:
            repo = StrategyStateRepository(session)
            state_data = repo.load_state(strategy_name, version)

            if state_data is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"State not found for strategy {strategy_name} version {version}",
                )

            # Get the state model
            states = repo.list_states(strategy_name=strategy_name)
            state = next((s for s in states if s.strategy_version == version), None)
            if not state:
                raise HTTPException(
                    status_code=404,
                    detail=f"State not found for strategy {strategy_name} version {version}",
                )

            return StrategyStateResponse(
                id=state.id,
                strategy_name=state.strategy_name,
                strategy_version=state.strategy_version,
                state_data=state.state_data,
                state_version=state.state_version,
                created_at=state.created_at,
                updated_at=state.updated_at,
            )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            "get_strategy_state_version_failed",
            strategy_name=strategy_name,
            version=version,
            error=str(e),
        )
        raise HTTPException(status_code=500, detail=f"Failed to get strategy state: {str(e)}")


@router.post("/{strategy_name}", response_model=StrategyStateResponse)
async def save_strategy_state(strategy_name: str, request: SaveStateRequest):
    """Save or update strategy state."""
    try:
        database = get_database()
        with database.session() as session:
            repo = StrategyStateRepository(session)
            state = repo.save_state(
                strategy_name=strategy_name,
                strategy_version=request.strategy_version,
                state_data=request.state_data,
                state_version=request.state_version,
            )
            session.commit()
            session.refresh(state)

            return StrategyStateResponse(
                id=state.id,
                strategy_name=state.strategy_name,
                strategy_version=state.strategy_version,
                state_data=state.state_data,
                state_version=state.state_version,
                created_at=state.created_at,
                updated_at=state.updated_at,
            )
    except Exception as e:
        logger.error("save_strategy_state_failed", strategy_name=strategy_name, error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to save strategy state: {str(e)}")


@router.delete("/{strategy_name}/{version}")
async def delete_strategy_state(strategy_name: str, version: str):
    """Delete strategy state."""
    try:
        database = get_database()
        with database.session() as session:
            repo = StrategyStateRepository(session)
            deleted = repo.delete_state(strategy_name, version)
            session.commit()

            if not deleted:
                raise HTTPException(
                    status_code=404,
                    detail=f"State not found for strategy {strategy_name} version {version}",
                )

            return {"status": "ok", "message": f"State deleted for {strategy_name} version {version}"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            "delete_strategy_state_failed",
            strategy_name=strategy_name,
            version=version,
            error=str(e),
        )
        raise HTTPException(status_code=500, detail=f"Failed to delete strategy state: {str(e)}")
