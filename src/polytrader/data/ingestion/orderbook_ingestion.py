"""
Orderbook ingestion service.

Ingests orderbook snapshots to database using a hybrid data approach:
- Depth data (bids/asks arrays): from WebSocket message when available, CLOB REST as fallback
- Top-of-book prices (best_bid/best_ask/spread): from Gamma API for correct binary market values

Gamma correction is necessary because CLOB/WS return per-token orderbooks, but for binary
markets the UI-visible best_ask for YES comes from (1 - NO_best_bid), which Gamma computes.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal, Optional

from polytrader.core.exceptions import DataNotFoundError
from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import OrderbookSnapshot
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
    - Depth data: from WS message (when available) or CLOB REST API (fallback)
    - Top-of-book: Gamma API for correct best_bid/best_ask/spread (YES/NO combination)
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
        self.gamma_client = gamma_client or GammaClient(
            antibot_delay=(0.01, 0.03),
            market_cache_ttl=120,
        )

    def ingest_snapshot(
        self,
        market_id: str,
        outcome_id: str,
        ws_data: Optional[dict] = None,
    ) -> IngestResult:
        """Ingest a single orderbook snapshot.

        Args:
            market_id: Market ID (numeric from DB or condition_id 0x... from WebSocket).
            outcome_id: CLOB token ID (used for API); resolved to DB outcome id for FK.
            ws_data: Optional raw WebSocket message dict. When provided with
                event_type="book", depth data is parsed directly from WS (skipping
                CLOB REST call). Falls back to CLOB REST if absent or unparseable.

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

            # Get depth data: prefer WS message (no REST round-trip), fall back to CLOB API
            snapshot: Optional[OrderbookSnapshot] = None
            if ws_data:
                try:
                    snapshot = self._parse_ws_orderbook(ws_data, market_id, outcome_id)
                except Exception as e:
                    logger.warning(
                        "ws_orderbook_parse_failed",
                        error=str(e),
                        market_id=market_id,
                    )

            if snapshot is None:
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

    def _parse_ws_orderbook(
        self,
        ws_data: dict,
        market_id: str,
        outcome_id: str,
    ) -> Optional[OrderbookSnapshot]:
        """Parse WS message into OrderbookSnapshot for depth data.

        Returns None if event_type != "book" (e.g. delta updates).
        Gamma API will override best_bid/best_ask/spread after this.

        Args:
            ws_data: Raw WebSocket message dict.
            market_id: Market ID (for snapshot construction).
            outcome_id: Outcome ID (for snapshot construction).

        Returns:
            OrderbookSnapshot with WS depth data, or None if not a book event.
        """
        if ws_data.get("event_type") != "book":
            return None

        bids = ws_data.get("bids", [])
        asks = ws_data.get("asks", [])

        # Store as strings to match CLOB format (JSONB column can't serialize Decimal)
        parsed_bids = [
            {"price": str(b["price"]), "size": str(b["size"])}
            for b in bids
        ]
        parsed_asks = [
            {"price": str(a["price"]), "size": str(a["size"])}
            for a in asks
        ]

        # Sort: bids descending (best first), asks ascending (best first)
        parsed_bids.sort(key=lambda x: Decimal(x["price"]), reverse=True)
        parsed_asks.sort(key=lambda x: Decimal(x["price"]))

        best_bid_price = Decimal(parsed_bids[0]["price"]) if parsed_bids else None
        best_bid_size = Decimal(parsed_bids[0]["size"]) if parsed_bids else None
        best_ask_price = Decimal(parsed_asks[0]["price"]) if parsed_asks else None
        best_ask_size = Decimal(parsed_asks[0]["size"]) if parsed_asks else None

        # Compute derived fields at construction time (model is frozen)
        spread = None
        midpoint = None
        if best_bid_price is not None and best_ask_price is not None:
            spread = best_ask_price - best_bid_price
            midpoint = (best_bid_price + best_ask_price) / Decimal("2")

        bid_depth = sum(Decimal(str(b["size"])) for b in bids) if bids else None
        ask_depth = sum(Decimal(str(a["size"])) for a in asks) if asks else None
        total_depth = (bid_depth + ask_depth) if bid_depth is not None and ask_depth is not None else None
        imbalance_ratio = float(bid_depth / ask_depth) if bid_depth is not None and ask_depth and ask_depth > 0 else None

        return OrderbookSnapshot(
            market_id=market_id,
            outcome_id=outcome_id,
            best_bid_price=best_bid_price,
            best_bid_size=best_bid_size,
            best_ask_price=best_ask_price,
            best_ask_size=best_ask_size,
            spread=spread,
            midpoint=midpoint,
            bids=parsed_bids,
            asks=parsed_asks,
            bid_depth=bid_depth,
            ask_depth=ask_depth,
            total_depth=total_depth,
            imbalance_ratio=imbalance_ratio,
        )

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
