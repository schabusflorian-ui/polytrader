"""
State management for stateful strategies.

Provides automatic state persistence for strategies that maintain internal state.
"""

from __future__ import annotations

from typing import Any, Optional

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, StrategyStateRepository, get_database

logger = get_logger(__name__)


class StrategyStateManager:
    """Manages state persistence for stateful strategies.
    
    Handles saving and loading strategy state from database,
    with support for state versioning and migration.
    """

    def __init__(self, database: Optional[Database] = None) -> None:
        """Initialize state manager.
        
        Args:
            database: Database instance.
        """
        self.database = database or get_database()

    def save_state(
        self,
        strategy_name: str,
        strategy_version: str,
        state_data: dict[str, Any],
        state_version: str = "1.0.0",
    ) -> None:
        """Save strategy state to database.
        
        Args:
            strategy_name: Strategy name.
            strategy_version: Strategy version.
            state_data: Strategy-specific state data (must be JSON-serializable).
            state_version: State schema version for migration support.
        """
        try:
            with self.database.session() as session:
                repo = StrategyStateRepository(session)
                repo.save_state(
                    strategy_name=strategy_name,
                    strategy_version=strategy_version,
                    state_data=state_data,
                    state_version=state_version,
                )
                session.commit()
                logger.debug(
                    "strategy_state_saved",
                    strategy_name=strategy_name,
                    strategy_version=strategy_version,
                )
        except Exception as e:
            logger.error(
                "strategy_state_save_failed",
                strategy_name=strategy_name,
                strategy_version=strategy_version,
                error=str(e),
            )
            raise

    def load_state(
        self,
        strategy_name: str,
        strategy_version: str,
    ) -> Optional[dict[str, Any]]:
        """Load strategy state from database.
        
        Args:
            strategy_name: Strategy name.
            strategy_version: Strategy version.
        
        Returns:
            State data dictionary or None if not found.
        """
        try:
            with self.database.session() as session:
                repo = StrategyStateRepository(session)
                state = repo.load_state(
                    strategy_name=strategy_name,
                    strategy_version=strategy_version,
                )
                
                if state:
                    logger.debug(
                        "strategy_state_loaded",
                        strategy_name=strategy_name,
                        strategy_version=strategy_version,
                    )
                else:
                    logger.debug(
                        "strategy_state_not_found",
                        strategy_name=strategy_name,
                        strategy_version=strategy_version,
                    )
                
                return state
        except Exception as e:
            logger.error(
                "strategy_state_load_failed",
                strategy_name=strategy_name,
                strategy_version=strategy_version,
                error=str(e),
            )
            return None

    def delete_state(
        self,
        strategy_name: str,
        strategy_version: str,
    ) -> bool:
        """Delete strategy state from database.
        
        Args:
            strategy_name: Strategy name.
            strategy_version: Strategy version.
        
        Returns:
            True if deleted, False if not found.
        """
        try:
            with self.database.session() as session:
                repo = StrategyStateRepository(session)
                deleted = repo.delete_state(
                    strategy_name=strategy_name,
                    strategy_version=strategy_version,
                )
                if deleted:
                    session.commit()
                    logger.debug(
                        "strategy_state_deleted",
                        strategy_name=strategy_name,
                        strategy_version=strategy_version,
                    )
                return deleted
        except Exception as e:
            logger.error(
                "strategy_state_delete_failed",
                strategy_name=strategy_name,
                strategy_version=strategy_version,
                error=str(e),
            )
            return False
