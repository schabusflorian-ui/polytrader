"""
Orderbook ingestion service.

Ingests orderbook snapshots from CLOB API to database.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from polytrader.core.exceptions import DataNotFoundError
from polytrader.core.logging import get_logger
from polytrader.data.polymarket import CLOBClient
from polytrader.data.storage import (
    Database,
    MarketRepository,
    OrderbookSnapshotRepository,
    OutcomeRepository,
    get_database,
)

logger = get_logger(__name__)

IngestResult = Literal["ok", "outcome_not_in_db", "orderbook_404", "error"]


class OrderbookIngestionService:
    """Service for ingesting orderbook snapshots."""

    def __init__(self, database: Optional[Database] = None, clob_client: Optional[CLOBClient] = None) -> None:
        """Initialize orderbook ingestion service.

        Args:
            database: Database instance (uses global if None).
            clob_client: CLOB API client (creates new if None).
        """
        self.database = database or get_database()
        self.clob_client = clob_client or CLOBClient()

    def ingest_snapshot(self, market_id: str, outcome_id: str) -> IngestResult:
        """Ingest a single orderbook snapshot.

        Args:
            market_id: Market ID (numeric from DB or condition_id 0x... from WebSocket).
            outcome_id: CLOB token ID (used for API); resolved to DB outcome id for FK.

        Returns:
            "ok" if ingested; "outcome_not_in_db", "orderbook_404", or "error" on failure.
        """
        try:
            # Resolve market_id to DB canonical id (orderbook_snapshots.market_id FK -> markets.id).
            # WebSocket/CLOB may send condition_id (0x...); DB PK is numeric. Resolve so insert satisfies FK.
            db_market_id: str = market_id
            if isinstance(market_id, str) and market_id.strip().lower().startswith("0x"):
                with self.database.session() as session:
                    market_repo = MarketRepository(session)
                    db_market = market_repo.get_by_condition_id(market_id)
                    if not db_market:
                        logger.debug(
                            "orderbook_market_not_found_by_condition_id",
                            condition_id=market_id[:32] + "..." if len(market_id) > 32 else market_id,
                        )
                        return "error"
                    db_market_id = db_market.id

            # Resolve CLOB token ID to DB outcome id (orderbook_snapshots.outcome_id FK -> outcomes.id)
            # Extract the id into a local variable BEFORE the session closes to avoid
            # DetachedInstanceError when accessing ORM attributes outside the session.
            db_outcome_id: str | None = None
            with self.database.session() as session:
                outcome_repo = OutcomeRepository(session)
                db_outcome = outcome_repo.get_by_clob_token_id(outcome_id)
                if not db_outcome:
                    logger.debug(
                        "orderbook_outcome_not_found",
                        market_id=market_id,
                        clob_token_id=outcome_id[:32] + "..." if len(str(outcome_id)) > 32 else outcome_id,
                    )
                    return "outcome_not_in_db"
                db_outcome_id = db_outcome.id

            # Fetch orderbook from CLOB API (market_id can be condition_id for CLOB; outcome_id = CLOB token ID)
            snapshot = self.clob_client.get_orderbook(market_id, outcome_id)
            if snapshot is None:
                logger.debug(
                    "orderbook_not_found",
                    market_id=market_id,
                    outcome_id=outcome_id[:32] + "..." if len(str(outcome_id)) > 32 else outcome_id,
                )
                return "orderbook_404"
            # Use DB canonical ids for FK: market_id -> markets.id, outcome_id -> outcomes.id
            snapshot = snapshot.model_copy(update={"market_id": db_market_id, "outcome_id": db_outcome_id})

            # Store in database
            with self.database.session() as session:
                repo = OrderbookSnapshotRepository(session)
                repo.create(snapshot)

            logger.debug(
                "orderbook_snapshot_ingested",
                market_id=market_id,
                outcome_id=outcome_id,
                midpoint=snapshot.midpoint,
            )
            return "ok"

        except DataNotFoundError:
            logger.debug(
                "orderbook_not_found",
                market_id=market_id,
                outcome_id=outcome_id[:32] + "..." if len(str(outcome_id)) > 32 else outcome_id,
            )
            return "orderbook_404"
        except Exception as e:
            logger.error(
                "orderbook_ingestion_failed",
                market_id=market_id,
                outcome_id=outcome_id,
                error=str(e),
                exception_type=type(e).__name__,
                exc_info=True,
            )
            return "error"

    def ingest_snapshots_bulk(self, market_outcomes: list[tuple[str, str]]) -> int:
        """Bulk ingest orderbook snapshots for multiple market/outcome pairs.

        Args:
            market_outcomes: List of (market_id, outcome_id) tuples.

        Returns:
            Number of snapshots successfully ingested.
        """
        snapshots = []
        timestamp = datetime.utcnow()

        for market_id, outcome_id in market_outcomes:
            try:
                snapshot = self.clob_client.get_orderbook(market_id, outcome_id)
                if snapshot is None:
                    continue
                # Update timestamp to current time
                snapshot.timestamp = timestamp
                snapshots.append(snapshot)
            except Exception as e:
                logger.warning(
                    "orderbook_fetch_failed",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    error=str(e),
                )
                continue

        if not snapshots:
            return 0

        # Bulk insert
        with self.database.session() as session:
            repo = OrderbookSnapshotRepository(session)
            repo.bulk_create(snapshots)

        logger.info("orderbook_snapshots_ingested", count=len(snapshots))
        return len(snapshots)

    def close(self) -> None:
        """Close API client connections."""
        self.clob_client.close()
