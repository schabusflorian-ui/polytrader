"""
Order reconciliation service.

Reconciles order status with broker API to handle WebSocket failures and ensure
order state consistency.
"""

from __future__ import annotations

from typing import Optional

from polytrader.core.exceptions import BrokerConnectionError, DatabaseError, ExecutionError
from polytrader.core.logging import get_logger
from polytrader.core.retry import retry_api_call
from polytrader.core.types import OrderStatus
from polytrader.data.polymarket import CLOBClient
from polytrader.data.storage import Database, get_database
from polytrader.data.storage.repositories import OrderRepository
from polytrader.execution.polymarket.execution_service import PolymarketExecutionService
from polytrader.observability.metrics import get_counter, get_gauge, get_histogram

logger = get_logger(__name__)

# Metrics
_metrics_initialized = False
_order_reconciliation_runs_total = None
_orders_reconciled = None
_order_reconciliation_errors = None
_order_reconciliation_orphans = None
_order_reconciliation_duration = None
_pending_orders_gauge = None


def _init_metrics() -> None:
    """Initialize metrics (lazy initialization)."""
    global _metrics_initialized
    global _order_reconciliation_runs_total
    global _orders_reconciled
    global _order_reconciliation_errors
    global _order_reconciliation_orphans
    global _order_reconciliation_duration
    global _pending_orders_gauge

    if _metrics_initialized:
        return

    _order_reconciliation_runs_total = get_counter(
        "polytrader_order_reconciliation_runs_total",
        "Total order reconciliation runs",
    )
    _orders_reconciled = get_counter(
        "polytrader_orders_reconciled",
        "Orders successfully reconciled",
    )
    _order_reconciliation_errors = get_counter(
        "polytrader_order_reconciliation_errors",
        "Order reconciliation errors",
    )
    _order_reconciliation_orphans = get_counter(
        "polytrader_order_reconciliation_orphans",
        "Orphan broker orders (exist in broker but not locally)",
    )
    _order_reconciliation_duration = get_histogram(
        "polytrader_order_reconciliation_duration_seconds",
        "Order reconciliation duration in seconds",
    )
    _pending_orders_gauge = get_gauge(
        "polytrader_pending_orders",
        "Current pending orders count",
    )

    _metrics_initialized = True


class OrderReconciliationService:
    """Service for reconciling order status with broker."""

    def __init__(
        self,
        database: Optional[Database] = None,
        clob_client: Optional[CLOBClient] = None,
        execution_service: Optional[PolymarketExecutionService] = None,
    ) -> None:
        """Initialize order reconciliation service.

        Args:
            database: Database instance (uses global if None).
            clob_client: CLOB API client (creates new if None).
            execution_service: Execution service (creates new if None).
        """
        self.database = database or get_database()
        self.clob_client = clob_client or CLOBClient()
        self.execution_service = execution_service or PolymarketExecutionService(database=self.database)

    def reconcile_pending_orders(self) -> int:
        """Reconcile pending and partially filled orders with broker.

        Returns:
            Number of orders reconciled.

        Raises:
            DatabaseError: If database operation fails.
        """
        import time

        _init_metrics()
        start_time = time.time()

        reconciled_count = 0
        error_count = 0
        skipped_count = 0

        try:
            with self.database.session() as session:
                order_repo = OrderRepository(session)

                # Get pending, submitted, and partially filled orders
                # CRITICAL: Include SUBMITTED orders to handle crash recovery
                # If system crashes after submitting order but before recording fill,
                # the order must be reconciled on restart
                pending_orders = order_repo.get_by_status(
                    [OrderStatus.PENDING.value, OrderStatus.SUBMITTED.value, OrderStatus.PARTIALLY_FILLED.value]
                )
                total_orders = len(pending_orders)

                for order in pending_orders:
                    if not order.broker_order_id:
                        # Skip orders without broker ID (paper trading or not yet submitted)
                        skipped_count += 1
                        logger.debug(
                            "order_skipped",
                            order_id=order.id,
                            reason="no_broker_order_id",
                        )
                        continue

                    try:
                        # Query broker for order status (with retry logic)
                        broker_order = self._get_order_with_retry(order.broker_order_id)

                        # Map broker status to our OrderStatus enum
                        broker_status = broker_order.get("status", "").upper()
                        new_status = self._map_broker_status(broker_status)

                        # Update if status changed
                        if new_status and new_status.value != order.status:
                            logger.info(
                                "order_status_reconciled",
                                order_id=order.id,
                                broker_order_id=order.broker_order_id,
                                old_status=order.status,
                                new_status=new_status.value,
                            )

                            # Update order status
                            self.execution_service.update_order_status(order.id, new_status)

                            # Update filled quantity if available
                            # CRITICAL: Prevent double-counting fills and detect anomalies
                            if "filledSize" in broker_order:
                                from decimal import Decimal

                                filled_qty = Decimal(str(broker_order["filledSize"]))
                                current_filled = order.filled_quantity or Decimal("0")

                                if filled_qty > current_filled:
                                    # Normal case: fill quantity increased
                                    fill_delta = filled_qty - current_filled
                                    logger.info(
                                        "order_fill_update",
                                        order_id=order.id,
                                        previous_filled=str(current_filled),
                                        new_filled=str(filled_qty),
                                        fill_delta=str(fill_delta),
                                    )
                                    order_repo.update_filled_quantity(order.id, filled_qty)
                                elif filled_qty < current_filled:
                                    # ANOMALY: Broker shows less filled than we have recorded
                                    # This could indicate double-counting or a broker error
                                    logger.error(
                                        "fill_quantity_anomaly_detected",
                                        order_id=order.id,
                                        broker_order_id=order.broker_order_id,
                                        local_filled=str(current_filled),
                                        broker_filled=str(filled_qty),
                                        discrepancy=str(current_filled - filled_qty),
                                        message="Local fill quantity exceeds broker - possible double-counting!",
                                    )
                                    # Do NOT update to avoid data corruption
                                    # This needs manual investigation
                                # If filled_qty == current_filled, no update needed

                            reconciled_count += 1
                            _orders_reconciled.inc(labels={"status": order.status})
                        elif new_status is None:
                            logger.warning(
                                "unknown_broker_status",
                                order_id=order.id,
                                broker_order_id=order.broker_order_id,
                                broker_status=broker_status,
                            )
                        else:
                            # Status unchanged — still check for fill quantity updates
                            # (e.g., PARTIALLY_FILLED with more fills arriving)
                            if "filledSize" in broker_order:
                                from decimal import Decimal

                                filled_qty = Decimal(str(broker_order["filledSize"]))
                                current_filled = order.filled_quantity or Decimal("0")

                                if filled_qty > current_filled:
                                    fill_delta = filled_qty - current_filled
                                    logger.info(
                                        "order_fill_quantity_reconciled",
                                        order_id=order.id,
                                        broker_order_id=order.broker_order_id,
                                        previous_filled=str(current_filled),
                                        new_filled=str(filled_qty),
                                        fill_delta=str(fill_delta),
                                    )
                                    order_repo.update_filled_quantity(order.id, filled_qty)
                                    reconciled_count += 1
                                    _orders_reconciled.inc(labels={"status": order.status})
                                elif filled_qty < current_filled:
                                    logger.error(
                                        "fill_quantity_anomaly_detected",
                                        order_id=order.id,
                                        broker_order_id=order.broker_order_id,
                                        local_filled=str(current_filled),
                                        broker_filled=str(filled_qty),
                                        discrepancy=str(current_filled - filled_qty),
                                        message="Local fill quantity exceeds broker - possible double-counting!",
                                    )

                    except BrokerConnectionError as e:
                        error_count += 1
                        _order_reconciliation_errors.inc()
                        logger.error(
                            "order_reconciliation_connection_error",
                            order_id=order.id,
                            broker_order_id=order.broker_order_id,
                            error=str(e),
                            exc_info=True,
                        )
                    except ExecutionError as e:
                        error_count += 1
                        _order_reconciliation_errors.inc()
                        logger.error(
                            "order_reconciliation_execution_error",
                            order_id=order.id,
                            broker_order_id=order.broker_order_id,
                            error=str(e),
                            exc_info=True,
                        )
                    except Exception as e:
                        error_count += 1
                        _order_reconciliation_errors.inc()
                        logger.warning(
                            "order_reconciliation_failed",
                            order_id=order.id,
                            broker_order_id=order.broker_order_id,
                            error=str(e),
                            exc_info=True,
                        )

            # Record metrics
            duration = time.time() - start_time
            _order_reconciliation_runs_total.inc()
            _order_reconciliation_duration.observe(duration)
            _pending_orders_gauge.set(total_orders - reconciled_count)

            logger.info(
                "order_reconciliation_completed",
                reconciled=reconciled_count,
                errors=error_count,
                skipped=skipped_count,
                total=total_orders,
            )
            return reconciled_count

        except DatabaseError as e:
            duration = time.time() - start_time
            _order_reconciliation_runs_total.inc()
            _order_reconciliation_duration.observe(duration)
            _order_reconciliation_errors.inc()
            logger.error(
                "order_reconciliation_database_error",
                error=str(e),
                exc_info=True,
            )
            raise
        except Exception as e:
            duration = time.time() - start_time
            _order_reconciliation_runs_total.inc()
            _order_reconciliation_duration.observe(duration)
            _order_reconciliation_errors.inc()
            logger.error(
                "order_reconciliation_service_failed",
                error=str(e),
                exc_info=True,
            )
            raise DatabaseError(f"Failed to reconcile orders: {e}") from e

    @retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
    def _get_order_with_retry(self, broker_order_id: str) -> dict:
        """Get order from broker with retry logic.

        Args:
            broker_order_id: Broker order ID.

        Returns:
            Order data from broker.

        Raises:
            BrokerConnectionError: If connection fails after retries.
            ExecutionError: If API call fails.
        """
        return self.clob_client.get_order(broker_order_id)

    def _map_broker_status(self, broker_status: str) -> Optional[OrderStatus]:
        """Map broker order status to our OrderStatus enum.

        Args:
            broker_status: Broker status string.

        Returns:
            OrderStatus enum value or None if unknown.
        """
        status_map = {
            "OPEN": OrderStatus.PENDING,
            "FILLED": OrderStatus.FILLED,
            "PARTIALLY_FILLED": OrderStatus.PARTIALLY_FILLED,
            "CANCELLED": OrderStatus.CANCELLED,
            "REJECTED": OrderStatus.REJECTED,
        }

        return status_map.get(broker_status)

    def reconcile_all_orders(self, limit: int = 100) -> int:
        """Reconcile all recent orders with broker.

        Args:
            limit: Maximum number of orders to reconcile.

        Returns:
            Number of orders reconciled.

        Raises:
            BrokerConnectionError: If connection to broker fails.
            DatabaseError: If database operation fails.
        """
        reconciled_count = 0
        orphan_count = 0
        error_count = 0

        try:
            # Get recent orders from broker (with retry logic)
            broker_orders = self._list_orders_with_retry(limit=limit)

            with self.database.session() as session:
                order_repo = OrderRepository(session)

                for broker_order in broker_orders:
                    broker_order_id = broker_order.get("orderId") or broker_order.get("id")
                    if not broker_order_id:
                        continue

                    try:
                        # Find local order by broker_order_id
                        local_order = order_repo.get_by_broker_order_id(broker_order_id)
                        if not local_order:
                            # CRITICAL: Order exists in broker but not locally
                            # This is an "orphan order" - could be from a crash after API call
                            # but before database persistence
                            orphan_count += 1
                            _order_reconciliation_orphans.inc()

                            orphan_status = broker_order.get("status", "").upper()
                            orphan_market = broker_order.get("market") or broker_order.get("market_id", "unknown")

                            logger.warning(
                                "orphan_broker_order_detected",
                                broker_order_id=broker_order_id,
                                status=orphan_status,
                                market_id=orphan_market,
                                message="Order exists on broker but not in local database",
                            )

                            # Attempt to cancel orphan orders that are still open
                            # This prevents them from filling and creating mystery positions
                            if orphan_status in ("OPEN", "PARTIALLY_FILLED"):
                                try:
                                    if self.clob_client:
                                        self.clob_client.cancel_order(broker_order_id)
                                        logger.warning(
                                            "orphan_order_cancelled",
                                            broker_order_id=broker_order_id,
                                            market_id=orphan_market,
                                            message="Cancelled orphan order to prevent mystery position",
                                        )
                                    else:
                                        logger.error(
                                            "orphan_order_cannot_cancel_no_client",
                                            broker_order_id=broker_order_id,
                                            message="Cannot cancel orphan - no CLOB client available",
                                        )
                                except Exception as cancel_error:
                                    logger.error(
                                        "orphan_order_cancel_failed",
                                        broker_order_id=broker_order_id,
                                        error=str(cancel_error),
                                        message="Failed to cancel orphan order - may create mystery position",
                                    )
                            elif orphan_status == "FILLED":
                                # CRITICAL: Orphan order already filled - we have a mystery position!
                                logger.critical(
                                    "orphan_order_already_filled",
                                    broker_order_id=broker_order_id,
                                    market_id=orphan_market,
                                    filled_size=broker_order.get("filledSize"),
                                    message="CRITICAL: Orphan order was FILLED - position exists on broker but not locally!",
                                )

                            continue

                        # Reconcile status
                        broker_status = broker_order.get("status", "").upper()
                        new_status = self._map_broker_status(broker_status)

                        if new_status and new_status.value != local_order.status:
                            logger.info(
                                "order_status_reconciled",
                                order_id=local_order.id,
                                broker_order_id=broker_order_id,
                                old_status=local_order.status,
                                new_status=new_status.value,
                            )

                            self.execution_service.update_order_status(local_order.id, new_status)
                            reconciled_count += 1
                        elif new_status is None:
                            logger.warning(
                                "unknown_broker_status",
                                order_id=local_order.id,
                                broker_order_id=broker_order_id,
                                broker_status=broker_status,
                            )

                    except Exception as e:
                        error_count += 1
                        logger.warning(
                            "order_reconciliation_item_failed",
                            broker_order_id=broker_order_id,
                            error=str(e),
                            exc_info=True,
                        )

            logger.info(
                "order_reconciliation_all_completed",
                reconciled=reconciled_count,
                orphans=orphan_count,
                errors=error_count,
                total_broker_orders=len(broker_orders),
            )
            return reconciled_count

        except BrokerConnectionError as e:
            logger.error(
                "order_reconciliation_connection_error",
                error=str(e),
                exc_info=True,
            )
            raise
        except DatabaseError as e:
            logger.error(
                "order_reconciliation_database_error",
                error=str(e),
                exc_info=True,
            )
            raise
        except Exception as e:
            logger.error(
                "order_reconciliation_service_failed",
                error=str(e),
                exc_info=True,
            )
            raise BrokerConnectionError(f"Failed to reconcile all orders: {e}") from e

    @retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
    def _list_orders_with_retry(self, limit: int = 100) -> list[dict]:
        """List orders from broker with retry logic.

        Args:
            limit: Maximum number of orders to retrieve.

        Returns:
            List of order data from broker.

        Raises:
            BrokerConnectionError: If connection fails after retries.
            ExecutionError: If API call fails.
        """
        return self.clob_client.list_orders(limit=limit)
