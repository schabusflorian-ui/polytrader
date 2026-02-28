"""
Event system for component communication.

Simple in-memory event bus for event-driven workflows.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class EventType(str, Enum):
    """Event types for the trading system."""

    # Market events
    MARKET_DISCOVERED = "market_discovered"
    MARKET_UPDATED = "market_updated"
    MARKET_RESOLVED = "market_resolved"

    # Signal events
    SIGNAL_GENERATED = "signal_generated"
    SIGNAL_AGGREGATED = "signal_aggregated"

    # Order events
    ORDER_CREATED = "order_created"
    ORDER_SUBMITTED = "order_submitted"
    ORDER_FILLED = "order_filled"
    ORDER_CANCELLED = "order_cancelled"

    # Position events
    POSITION_OPENED = "position_opened"
    POSITION_CLOSED = "position_closed"
    POSITION_UPDATED = "position_updated"

    # System events
    SYSTEM_STARTED = "system_started"
    SYSTEM_STOPPED = "system_stopped"
    HEALTH_CHECK = "health_check"
    ERROR = "error"

    # Intelligence events
    INTELLIGENCE_UPDATED = "intelligence_updated"
    OPPORTUNITY_DETECTED = "opportunity_detected"
    MARKET_QUALITY_CHANGED = "market_quality_changed"
    ANOMALY_DETECTED = "anomaly_detected"

    # Risk events
    RISK_DASHBOARD_UPDATE = "risk_dashboard_update"


@dataclass
class Event:
    """Event data structure."""

    event_type: EventType
    timestamp: datetime
    data: dict[str, Any]
    source: Optional[str] = None

    def __post_init__(self) -> None:
        """Set timestamp if not provided."""
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc)


EventHandler = Callable[[Event], None]
AsyncEventHandler = Callable[[Event], Any]


class EventBus:
    """Simple in-memory event bus for event-driven communication.

    Supports both sync and async event handlers.
    """

    def __init__(self) -> None:
        """Initialize event bus."""
        self._handlers: dict[EventType, list[EventHandler | AsyncEventHandler]] = {}
        self._async_handlers: dict[EventType, list[AsyncEventHandler]] = {}
        self._lock = asyncio.Lock()
        self._event_count = 0

    def subscribe(
        self,
        event_type: EventType,
        handler: EventHandler | AsyncEventHandler,
        async_handler: bool = False,
    ) -> None:
        """Subscribe to an event type.

        Args:
            event_type: Event type to subscribe to.
            handler: Handler function (sync or async).
            async_handler: Whether handler is async (default: auto-detect).
        """
        if async_handler or asyncio.iscoroutinefunction(handler):
            if event_type not in self._async_handlers:
                self._async_handlers[event_type] = []
            self._async_handlers[event_type].append(handler)
        else:
            if event_type not in self._handlers:
                self._handlers[event_type] = []
            self._handlers[event_type].append(handler)

        logger.debug(
            "event_handler_subscribed",
            event_type=event_type.value,
            async_handler=async_handler or asyncio.iscoroutinefunction(handler),
        )

    def unsubscribe(self, event_type: EventType, handler: EventHandler | AsyncEventHandler) -> None:
        """Unsubscribe from an event type.

        Args:
            event_type: Event type to unsubscribe from.
            handler: Handler function to remove.
        """
        if event_type in self._handlers:
            if handler in self._handlers[event_type]:
                self._handlers[event_type].remove(handler)

        if event_type in self._async_handlers:
            if handler in self._async_handlers[event_type]:
                self._async_handlers[event_type].remove(handler)

        logger.debug("event_handler_unsubscribed", event_type=event_type.value)

    async def publish(self, event_type: EventType, data: dict[str, Any], source: Optional[str] = None) -> None:
        """Publish an event.

        Args:
            event_type: Event type.
            data: Event data.
            source: Event source (optional).
        """
        async with self._lock:
            self._event_count += 1

        event = Event(
            event_type=event_type,
            timestamp=datetime.now(timezone.utc),
            data=data,
            source=source,
        )

        # Handle sync handlers
        if event_type in self._handlers:
            for handler in self._handlers[event_type]:
                try:
                    handler(event)
                except Exception as e:
                    logger.error(
                        "event_handler_error",
                        event_type=event_type.value,
                        error=str(e),
                        exc_info=True,
                    )

        # Handle async handlers
        if event_type in self._async_handlers:
            for handler in self._async_handlers[event_type]:
                try:
                    await handler(event)
                except Exception as e:
                    logger.error(
                        "async_event_handler_error",
                        event_type=event_type.value,
                        error=str(e),
                        exc_info=True,
                    )

        logger.debug(
            "event_published",
            event_type=event_type.value,
            source=source,
            event_count=self._event_count,
        )

    def get_event_count(self) -> int:
        """Get total number of events published.

        Returns:
            Total event count.
        """
        return self._event_count

    def clear_handlers(self) -> None:
        """Clear all event handlers."""
        self._handlers.clear()
        self._async_handlers.clear()
        logger.debug("event_handlers_cleared")
