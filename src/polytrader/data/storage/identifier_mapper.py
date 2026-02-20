"""
Identifier Mapping Service

Maps between different identifier types used across Polymarket APIs:
- condition_id (Gamma API, Trades API)
- market_id (our database, Gamma API)
- token_id / clob_token_id (CLOB API, per outcome)
- event_id (Gamma API, some contexts)
"""

from __future__ import annotations

from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel
from sqlalchemy import text

logger = get_logger(__name__)


class IdentifierMapper:
    """Maps between different identifier types across Polymarket APIs."""

    def __init__(self, database: Optional[Database] = None):
        """Initialize identifier mapper.

        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()

    def map_condition_to_market(self, condition_id: str) -> Optional[str]:
        """Map condition ID to market ID.

        Args:
            condition_id: Market condition ID (Ethereum address from Trades API).

        Returns:
            Market ID (numeric or conditionId) if found, None otherwise.
        """
        with self.database.session() as session:
            # First try direct match (condition_id == market_id)
            # This works for markets stored with conditionId as their ID
            market = session.query(MarketModel).filter(
                MarketModel.id == condition_id
            ).first()
            if market:
                return market.id

            # Try to find market by condition_id column
            # This handles markets with numeric IDs but condition_id stored separately
            try:
                market = session.query(MarketModel).filter(
                    MarketModel.condition_id == condition_id
                ).first()
                if market:
                    logger.debug(
                        "mapped_condition_to_numeric_market",
                        condition_id=condition_id,
                        market_id=market.id
                    )
                    return market.id
            except AttributeError:
                # condition_id column may not exist yet
                logger.debug(
                    "condition_id_column_not_found",
                    condition_id=condition_id,
                    note="Column may not exist in database schema"
                )

            # If not found, return condition_id as-is
            # The calling code should handle the case where mapping fails
            logger.debug(
                "condition_id_not_found",
                condition_id=condition_id,
                note="Market may not exist or condition_id not stored"
            )
            return condition_id

    def map_market_to_tokens(self, market_id: str) -> list[str]:
        """Map market ID to list of CLOB token IDs (one per outcome).

        Args:
            market_id: Market ID.

        Returns:
            List of CLOB token IDs for all outcomes in the market.
        """
        with self.database.session() as session:
            outcomes = session.query(OutcomeModel).filter(
                OutcomeModel.market_id == market_id,
                OutcomeModel.clob_token_id.isnot(None)
            ).all()

            token_ids = [outcome.clob_token_id for outcome in outcomes if outcome.clob_token_id]
            logger.debug(
                "mapped_market_to_tokens",
                market_id=market_id,
                token_count=len(token_ids)
            )
            return token_ids

    def map_token_to_market(self, token_id: str) -> Optional[str]:
        """Map CLOB token ID to market ID.

        Args:
            token_id: CLOB token ID (outcome identifier).

        Returns:
            Market ID if found, None otherwise.
        """
        with self.database.session() as session:
            outcome = session.query(OutcomeModel).filter(
                OutcomeModel.clob_token_id == token_id
            ).first()

            if outcome:
                return outcome.market_id

            logger.debug("token_not_found", token_id=token_id)
            return None

    def map_token_to_outcome(self, token_id: str) -> Optional[str]:
        """Map CLOB token ID to outcome ID.

        Args:
            token_id: CLOB token ID.

        Returns:
            Outcome ID (database ID) if found, None otherwise.
        """
        with self.database.session() as session:
            outcome = session.query(OutcomeModel).filter(
                OutcomeModel.clob_token_id == token_id
            ).first()

            if outcome:
                return outcome.id

            return None

    def store_mapping(
        self,
        condition_id: str,
        market_id: str,
        token_ids: list[str],
    ) -> None:
        """Store identifier mappings in database.

        Note: Currently, condition_id is typically the same as market_id.
        This method ensures outcomes have clob_token_id populated.

        Args:
            condition_id: Market condition ID.
            market_id: Market ID (should match condition_id in most cases).
            token_ids: List of CLOB token IDs for outcomes.
        """
        with self.database.session() as session:
            # Ensure market exists
            market = session.query(MarketModel).filter(
                MarketModel.id == market_id
            ).first()

            if not market:
                logger.warning(
                    "market_not_found_for_mapping",
                    condition_id=condition_id,
                    market_id=market_id
                )
                return

            # Update outcomes with token IDs
            outcomes = session.query(OutcomeModel).filter(
                OutcomeModel.market_id == market_id
            ).all()

            # Match token IDs to outcomes (assuming order or by some logic)
            # For now, we'll update all outcomes that don't have token_id
            for i, outcome in enumerate(outcomes):
                if not outcome.clob_token_id and i < len(token_ids):
                    outcome.clob_token_id = token_ids[i]
                    logger.debug(
                        "updated_outcome_token_id",
                        outcome_id=outcome.id,
                        token_id=token_ids[i]
                    )

            session.commit()

    def get_market_identifiers(self, market_id: str) -> dict[str, Optional[str | list[str]]]:
        """Get all identifiers for a market.

        Args:
            market_id: Market ID.

        Returns:
            Dictionary with:
            - condition_id: Condition ID (typically same as market_id)
            - market_id: Market ID
            - token_ids: List of CLOB token IDs
        """
        token_ids = self.map_market_to_tokens(market_id)

        return {
            "condition_id": market_id,  # Typically the same
            "market_id": market_id,
            "token_ids": token_ids,
        }

    def find_market_by_token(self, token_id: str) -> Optional[dict[str, str | list[str]]]:
        """Find market and all identifiers by token ID.

        Args:
            token_id: CLOB token ID.

        Returns:
            Dictionary with all identifiers if found, None otherwise.
        """
        market_id = self.map_token_to_market(token_id)
        if not market_id:
            return None

        return self.get_market_identifiers(market_id)
