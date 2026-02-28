"""
Bounded in-memory order queue for CLOB outage resilience.

When the circuit breaker is OPEN (CLOB API unreachable), orders are queued
instead of being lost. When the circuit closes, queued orders are drained
and re-submitted.

Memory budget: ~100 orders × ~2KB each = ~200KB (well within 2GB Railway limit).
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market, OrderbookSnapshot

logger = get_logger(__name__)


@dataclass
class QueuedOrder:
    """An order waiting to be re-submitted after CLOB recovery."""

    order: Order
    market: Market
    orderbook: Optional[OrderbookSnapshot]
    current_price: Optional[Decimal]
    queued_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    ttl_seconds: int = 300  # 5 minute default TTL

    def is_expired(self) -> bool:
        """Check if this queued order has exceeded its TTL."""
        age = (datetime.now(timezone.utc) - self.queued_at).total_seconds()
        return age > self.ttl_seconds


class OrderQueue:
    """Bounded in-memory queue for orders during CLOB outage.

    Thread-safe. Orders older than their TTL are automatically discarded
    on drain. Queue is bounded to prevent unbounded memory growth.
    """

    def __init__(self, max_size: int = 100, default_ttl_seconds: int = 300):
        self._max_size = max_size
        self._default_ttl_seconds = default_ttl_seconds
        self._queue: deque[QueuedOrder] = deque()
        self._lock = threading.Lock()
        self._total_enqueued = 0
        self._total_expired = 0
        self._total_drained = 0

    def enqueue(
        self,
        order: Order,
        market: Market,
        orderbook: Optional[OrderbookSnapshot] = None,
        current_price: Optional[Decimal] = None,
        ttl_seconds: Optional[int] = None,
    ) -> bool:
        """Add an order to the queue.

        Returns True if successfully enqueued, False if queue is full.
        """
        with self._lock:
            if len(self._queue) >= self._max_size:
                logger.warning(
                    "order_queue_full",
                    order_id=order.id,
                    queue_size=len(self._queue),
                    max_size=self._max_size,
                )
                return False

            queued = QueuedOrder(
                order=order,
                market=market,
                orderbook=orderbook,
                current_price=current_price,
                ttl_seconds=ttl_seconds or self._default_ttl_seconds,
            )
            self._queue.append(queued)
            self._total_enqueued += 1

            logger.info(
                "order_queued",
                order_id=order.id,
                market_id=order.market_id,
                side=order.side.value if hasattr(order.side, "value") else str(order.side),
                quantity=str(order.quantity),
                queue_size=len(self._queue),
                ttl_seconds=queued.ttl_seconds,
            )
            return True

    def drain(self) -> list[QueuedOrder]:
        """Remove and return all non-expired orders from the queue.

        Expired orders are discarded with logging.
        """
        with self._lock:
            if not self._queue:
                return []

            valid: list[QueuedOrder] = []
            expired_count = 0

            while self._queue:
                item = self._queue.popleft()
                if item.is_expired():
                    expired_count += 1
                    logger.info(
                        "queued_order_expired",
                        order_id=item.order.id,
                        age_seconds=(datetime.now(timezone.utc) - item.queued_at).total_seconds(),
                        ttl_seconds=item.ttl_seconds,
                    )
                else:
                    valid.append(item)

            self._total_expired += expired_count
            self._total_drained += len(valid)

            if valid or expired_count:
                logger.info(
                    "order_queue_drained",
                    valid_orders=len(valid),
                    expired_orders=expired_count,
                )

            return valid

    def size(self) -> int:
        """Current number of orders in the queue."""
        with self._lock:
            return len(self._queue)

    def clear_expired(self) -> int:
        """Remove expired orders without draining valid ones."""
        with self._lock:
            before = len(self._queue)
            self._queue = deque(
                item for item in self._queue if not item.is_expired()
            )
            removed = before - len(self._queue)
            self._total_expired += removed
            if removed > 0:
                logger.info("expired_orders_cleared", count=removed)
            return removed

    def clear(self) -> int:
        """Clear all orders from the queue. Returns count of cleared orders."""
        with self._lock:
            count = len(self._queue)
            self._queue.clear()
            if count > 0:
                logger.info("order_queue_cleared", count=count)
            return count

    def stats(self) -> dict:
        """Queue statistics for monitoring."""
        with self._lock:
            return {
                "current_size": len(self._queue),
                "max_size": self._max_size,
                "total_enqueued": self._total_enqueued,
                "total_drained": self._total_drained,
                "total_expired": self._total_expired,
            }


# Global singleton
_global_queue: Optional[OrderQueue] = None
_global_lock = threading.Lock()


def get_order_queue() -> OrderQueue:
    """Get or create the global order queue singleton."""
    global _global_queue
    if _global_queue is None:
        with _global_lock:
            if _global_queue is None:
                _global_queue = OrderQueue()
    return _global_queue


def set_order_queue(queue: OrderQueue) -> None:
    """Set the global order queue (for testing)."""
    global _global_queue
    _global_queue = queue
