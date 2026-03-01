"""
Orderbook ingestion service.

Ingests orderbook snapshots from CLOB API to database.

Uses hybrid approach: CLOB API for full orderbook depth (bids/asks arrays),
Gamma API for correct best_bid/best_ask/spread values. This is necessary because
CLOB API returns per-token orderbooks, but for binary markets the UI-visible
best_ask for YES comes from (1 - NO_best_bid), which Gamma API computes.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal, Optional

from polytrader.core.exceptions import DataNotFoundError
from polytrader.core.logging import get_logger
from polytrader.core.orderbook_utils import complement_orderbook, is_binary_no_outcome
from polytrader.data.polymarket import CLOBClient, GammaClient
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
    """Service for ingesting orderbook snapshots.

    Uses hybrid approach:
    - CLOB API for full orderbook depth (bids/asks arrays for slippage estimation)
    - Gamma API for correct best_bid/best_ask/spread (handles YES/NO combination)
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        clob_client: Optional[CLOBClient] = None,
        gamma_client: Optional[GammaClient] = None,
    ) -> None:
        """Initialize orderbook ingestion service.

        Args:
            database: Database instance (uses global if None).
            clob_client: CLOB API client (creates new if None).
            gamma_client: Gamma API client (creates new if None).
        """
        self.database = database or get_database()
        self.clob_client = clob_client or CLOBClient()
        self.gamma_client = gamma_client or GammaClient()

    def ingest_snapshot(self, market_id: str, outcome_id: str) -> IngestResult:
        """Ingest a single orderbook snapshot.

        Args:
            market_id: Market ID (numeric from DB or condition_id 0x... from WebSocket).
            outcome_id: CLOB token ID (used for API); resolved to DB outcome id for FK.

        Returns:
            "ok" if ingested; "outcome_not_in_db", "orderbook_404", or "error" on failure.
        """
        try:
            # Resolve market_id and outcome_id to DB canonical ids in a single session.
            # market_id FK -> markets.id, outcome_id FK -> outcomes.id
            db_market_id: Optional[str] = None
            db_outcome_id: str | None = None
            with self.database.session() as session:
                market_repo = MarketRepository(session)
                db_market_id = market_repo.resolve_to_db_market_id(market_id)
                if not db_market_id:
                    logger.info(
                        "orderbook_market_not_canonicalized",
                        market_id=market_id[:32] + "..." if len(str(market_id)) > 32 else market_id,
                    )
                    return "error"

                outcome_repo = OutcomeRepository(session)
                db_outcome = outcome_repo.get_by_clob_token_id(outcome_id)
                if not db_outcome:
                    logger.debug(
                        "orderbook_outcome_not_found",
                        market_id=market_id,
                        clob_token_id=outcome_id[:32] + "..." if len(str(outcome_id)) > 32 else outcome_id,
                    )
                    return "outcome_not_in_db"
                # Extract fields before session closes to avoid DetachedInstanceError
                db_outcome_id = db_outcome.id
                db_outcome_name = db_outcome.name

                # Load market_type for binary No outcome complement
                from polytrader.data.storage import MarketModel
                db_market = session.query(MarketModel).get(db_market_id)
                db_market_type = db_market.market_type if db_market else None

            # Fetch orderbook from CLOB API (market_id can be condition_id for CLOB; outcome_id = CLOB token ID)
            # CLOB provides full depth (bids/asks arrays) for slippage estimation
            snapshot = self.clob_client.get_orderbook(market_id, outcome_id)
            if snapshot is None:
                logger.debug(
                    "orderbook_not_found",
                    market_id=market_id,
                    outcome_id=outcome_id[:32] + "..." if len(str(outcome_id)) > 32 else outcome_id,
                )
                return "orderbook_404"

            # Fetch Gamma market data for correct best_bid/best_ask/spread
            # Gamma API combines YES/NO orderbooks to compute UI-visible prices
            update_dict: dict = {"market_id": db_market_id, "outcome_id": db_outcome_id}
            try:
                gamma_market = self.gamma_client.get_market(db_market_id)
                if gamma_market:
                    gamma_best_bid = gamma_market.get("bestBid")
                    gamma_best_ask = gamma_market.get("bestAsk")
                    gamma_spread = gamma_market.get("spread")

                    if gamma_best_bid is not None and gamma_best_ask is not None:
                        best_bid = Decimal(str(gamma_best_bid))
                        best_ask = Decimal(str(gamma_best_ask))
                        spread = Decimal(str(gamma_spread)) if gamma_spread is not None else (best_ask - best_bid)
                        midpoint = (best_bid + best_ask) / Decimal("2")

                        update_dict.update({
                            "best_bid_price": best_bid,
                            "best_ask_price": best_ask,
                            "spread": spread,
                            "midpoint": midpoint,
                        })
                        logger.debug(
                            "orderbook_gamma_override",
                            market_id=db_market_id,
                            gamma_bid=float(best_bid),
                            gamma_ask=float(best_ask),
                            clob_bid=float(snapshot.best_bid_price) if snapshot.best_bid_price else None,
                            clob_ask=float(snapshot.best_ask_price) if snapshot.best_ask_price else None,
                        )
            except Exception as e:
                # Fall back to CLOB-only if Gamma fails (preserves existing behavior)
                logger.warning(
                    "gamma_fetch_failed_using_clob_only",
                    market_id=db_market_id,
                    error=str(e),
                )

            # Use DB canonical ids for FK: market_id -> markets.id, outcome_id -> outcomes.id
            snapshot = snapshot.model_copy(update=update_dict)

            # Complement prices for binary No outcomes (CLOB is priced in Yes terms)
            if db_market_type and is_binary_no_outcome(db_outcome_name, db_market_type):
                snapshot = complement_orderbook(snapshot)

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

        Resolves market_id and outcome_id to DB ids before fetch; skips pairs where
        resolver returns None (e.g. condition_id not yet canonicalized).

        Args:
            market_outcomes: List of (market_id, outcome_id) tuples.

        Returns:
            Number of snapshots successfully ingested.
        """
        snapshots = []
        timestamp = datetime.now(timezone.utc)

        with self.database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            for market_id, outcome_id in market_outcomes:
                db_market_id = market_repo.resolve_to_db_market_id(market_id)
                if not db_market_id:
                    continue
                db_outcome = outcome_repo.get_by_clob_token_id(outcome_id)
                if not db_outcome:
                    continue
                try:
                    snapshot = self.clob_client.get_orderbook(market_id, outcome_id)
                    if snapshot is None:
                        continue

                    # Build update dict with DB IDs and timestamp
                    update_dict: dict = {
                        "market_id": db_market_id,
                        "outcome_id": db_outcome.id,
                        "timestamp": timestamp,
                    }

                    # Fetch Gamma market data for correct best_bid/best_ask/spread
                    # Gamma API combines YES/NO orderbooks to compute UI-visible prices
                    try:
                        gamma_market = self.gamma_client.get_market(db_market_id)
                        if gamma_market:
                            gamma_best_bid = gamma_market.get("bestBid")
                            gamma_best_ask = gamma_market.get("bestAsk")
                            gamma_spread = gamma_market.get("spread")

                            if gamma_best_bid is not None and gamma_best_ask is not None:
                                best_bid = Decimal(str(gamma_best_bid))
                                best_ask = Decimal(str(gamma_best_ask))
                                spread = Decimal(str(gamma_spread)) if gamma_spread is not None else (best_ask - best_bid)
                                midpoint = (best_bid + best_ask) / Decimal("2")

                                update_dict.update({
                                    "best_bid_price": best_bid,
                                    "best_ask_price": best_ask,
                                    "spread": spread,
                                    "midpoint": midpoint,
                                })
                    except Exception as gamma_err:
                        # Fall back to CLOB-only if Gamma fails
                        logger.warning(
                            "gamma_fetch_failed_using_clob_only",
                            market_id=db_market_id,
                            error=str(gamma_err),
                        )

                    snapshot = snapshot.model_copy(update=update_dict)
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

        with self.database.session() as session:
            repo = OrderbookSnapshotRepository(session)
            repo.bulk_create(snapshots)

        logger.info("orderbook_snapshots_ingested", count=len(snapshots))
        return len(snapshots)

    def close(self) -> None:
        """Close API client connections."""
        self.clob_client.close()
        self.gamma_client.close()
