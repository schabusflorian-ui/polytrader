"""
Position synchronization service.

Syncs positions from broker API to ensure local database matches broker state.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from polytrader.core.exceptions import BrokerConnectionError, DatabaseError, DataError
from polytrader.core.logging import get_logger
from polytrader.core.models import Position
from polytrader.core.retry import retry_api_call
from polytrader.data.polymarket import DataClient
from polytrader.data.storage import Database, MarketRepository, get_database
from polytrader.data.storage.repositories import PositionRepository
from polytrader.observability.metrics import get_counter, get_gauge, get_histogram

logger = get_logger(__name__)

# Metrics
_metrics_initialized = False
_position_sync_runs_total = None
_positions_synced = None
_positions_created = None
_positions_updated = None
_position_sync_errors = None
_position_sync_duration = None
_position_sync_discrepancies = None


def _init_metrics() -> None:
    """Initialize metrics (lazy initialization)."""
    global _metrics_initialized
    global _position_sync_runs_total
    global _positions_synced
    global _positions_created
    global _positions_updated
    global _position_sync_errors
    global _position_sync_duration
    global _position_sync_discrepancies

    if _metrics_initialized:
        return

    _position_sync_runs_total = get_counter(
        "polytrader_position_sync_runs_total",
        "Total position sync runs",
    )
    _positions_synced = get_counter(
        "polytrader_positions_synced",
        "Positions synced from broker",
    )
    _positions_created = get_counter(
        "polytrader_positions_created",
        "New positions created from broker",
    )
    _positions_updated = get_counter(
        "polytrader_positions_updated",
        "Existing positions updated from broker",
    )
    _position_sync_errors = get_counter(
        "polytrader_position_sync_errors",
        "Position sync errors",
    )
    _position_sync_duration = get_histogram(
        "polytrader_position_sync_duration_seconds",
        "Position sync duration in seconds",
    )
    _position_sync_discrepancies = get_gauge(
        "polytrader_position_sync_discrepancies",
        "Current position sync discrepancies",
    )

    _metrics_initialized = True


class PositionSyncService:
    """Service for synchronizing positions with broker API."""

    # Default timeout for position sync operations (seconds)
    DEFAULT_TIMEOUT_SECONDS = 60

    def __init__(
        self,
        database: Optional[Database] = None,
        data_client: Optional[DataClient] = None,
        timeout_seconds: Optional[int] = None,
    ) -> None:
        """Initialize position sync service.

        Args:
            database: Database instance (uses global if None).
            data_client: Data API client (creates new if None).
            timeout_seconds: Request timeout in seconds (default: 60).
        """
        self.database = database or get_database()
        self.timeout_seconds = timeout_seconds or self.DEFAULT_TIMEOUT_SECONDS
        self.data_client = data_client or DataClient(timeout=self.timeout_seconds)

    def sync_positions_from_broker(self, user: Optional[str] = None) -> dict[str, int]:
        """Sync positions from broker API.

        Args:
            user: User identifier (uses default from settings if None).

        Returns:
            Dictionary with sync statistics: {'synced', 'created', 'updated', 'removed', 'errors', 'skipped'}

        Raises:
            BrokerConnectionError: If connection to broker fails.
            DatabaseError: If database operation fails.
        """
        import time

        _init_metrics()
        start_time = time.time()

        stats = {"synced": 0, "created": 0, "updated": 0, "removed": 0, "errors": 0, "skipped": 0}

        try:
            # Get positions from broker (with retry logic)
            broker_positions = self._get_positions_with_retry(user)

            with self.database.session() as session:
                position_repo = PositionRepository(session)
                market_repo = MarketRepository(session)

                # Get all local positions
                local_positions = position_repo.get_all_active_positions()

                # Create map of local positions by (market_id, outcome_id)
                from polytrader.data.storage.models import PositionModel

                local_map: dict[tuple[str, str], PositionModel] = {}
                for pos in local_positions:
                    if pos.market_id and pos.outcome_id:
                        local_map[(pos.market_id, pos.outcome_id)] = pos

                # Track broker positions
                broker_map: dict[tuple[str, str], dict] = {}

                # Sync broker positions
                for bp in broker_positions:
                    market_id = bp.get("market_id") or bp.get("market")
                    outcome_id = bp.get("outcome_id") or bp.get("outcome") or bp.get("asset")

                    if not market_id or not outcome_id:
                        stats["skipped"] += 1
                        logger.warning(
                            "invalid_broker_position",
                            position=bp,
                            reason="missing_market_or_outcome_id",
                        )
                        continue

                    # Resolve broker market_id (may be condition_id 0x or slug) to DB market_id
                    db_market_id = market_repo.resolve_to_db_market_id(market_id)
                    if not db_market_id:
                        stats["skipped"] += 1
                        logger.debug(
                            "position_sync_skip_unresolvable_market",
                            market_id=market_id[:32] + "..." if len(str(market_id)) > 32 else market_id,
                        )
                        continue

                    key = (db_market_id, outcome_id)
                    broker_map[key] = bp

                    # Get quantities from broker
                    quantity = Decimal(str(bp.get("quantity", 0)))
                    outcome_token_quantity = Decimal(str(bp.get("outcome_token_quantity", quantity)))
                    current_price = Decimal(str(bp.get("price", bp.get("current_price", 0))))

                    if key in local_map:
                        # Update existing position
                        local_pos = local_map[key]
                        updated = False

                        if local_pos.quantity != quantity:
                            local_pos.quantity = quantity
                            updated = True

                        if local_pos.outcome_token_quantity != outcome_token_quantity:
                            local_pos.outcome_token_quantity = outcome_token_quantity
                            updated = True

                        if local_pos.current_price != current_price:
                            local_pos.current_price = current_price
                            updated = True

                        if updated:
                            stats["updated"] += 1
                            _positions_updated.inc(labels={"operation": "updated"})
                            logger.debug(
                                "position_updated_from_broker",
                                market_id=db_market_id,
                                outcome_id=outcome_id,
                                quantity=str(quantity),
                            )
                    else:
                        # Create new position from broker (use resolved db_market_id for FK)
                        # Note: We need entry_price, but broker may not provide it
                        # Use current_price as fallback
                        try:
                            entry_price = Decimal(str(bp.get("entry_price", current_price)))

                            new_position = Position(
                                market_id=db_market_id,
                                outcome_id=outcome_id,
                                quantity=quantity,
                                outcome_token_quantity=outcome_token_quantity,
                                entry_price=entry_price,
                                current_price=current_price,
                            )

                            position_repo.create_or_update(new_position)
                            stats["created"] += 1
                            _positions_created.inc(labels={"operation": "created"})
                            logger.info(
                                "position_created_from_broker",
                                market_id=db_market_id,
                                outcome_id=outcome_id,
                                quantity=str(quantity),
                            )
                        except Exception as e:
                            stats["errors"] += 1
                            _position_sync_errors.inc()
                            logger.error(
                                "position_creation_failed",
                                market_id=db_market_id,
                                outcome_id=outcome_id,
                                error=str(e),
                                exc_info=True,
                            )
                            continue

                    stats["synced"] += 1
                    _positions_synced.inc()

                # Remove positions that exist locally but not in broker (shouldn't happen, but log)
                for key, local_pos in local_map.items():
                    if key not in broker_map:
                        # Position exists locally but not in broker
                        # This could be legitimate (paper trading) or a sync issue
                        logger.warning(
                            "position_not_in_broker",
                            market_id=local_pos.market_id,
                            outcome_id=local_pos.outcome_id,
                            quantity=str(local_pos.quantity),
                        )
                        # Don't auto-delete - could be paper trading position
                        # stats["removed"] += 1

                session.commit()

        except BrokerConnectionError as e:
            duration = time.time() - start_time
            _position_sync_runs_total.inc()
            _position_sync_duration.observe(duration)
            _position_sync_errors.inc()
            logger.error(
                "position_sync_connection_error",
                error=str(e),
                exc_info=True,
            )
            raise
        except DatabaseError as e:
            duration = time.time() - start_time
            _position_sync_runs_total.inc()
            _position_sync_duration.observe(duration)
            _position_sync_errors.inc()
            logger.error(
                "position_sync_database_error",
                error=str(e),
                exc_info=True,
            )
            raise
        except Exception as e:
            duration = time.time() - start_time
            _position_sync_runs_total.inc()
            _position_sync_duration.observe(duration)
            _position_sync_errors.inc()
            logger.error(
                "position_sync_failed",
                error=str(e),
                exc_info=True,
            )
            raise BrokerConnectionError(f"Failed to sync positions: {e}") from e

        # Record metrics
        duration = time.time() - start_time
        _position_sync_runs_total.inc()
        _position_sync_duration.observe(duration)
        _position_sync_discrepancies.set(stats.get("errors", 0) + stats.get("skipped", 0))

        logger.info("position_sync_completed", **stats)
        return stats

    @retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
    def _get_positions_with_retry(self, user: Optional[str] = None) -> list[dict]:
        """Get positions from broker with retry logic.

        Args:
            user: User identifier.

        Returns:
            List of position data from broker.

        Raises:
            BrokerConnectionError: If connection fails after retries.
            DataError: If API call fails.
        """
        return self.data_client.get_positions(user)
