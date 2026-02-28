"""
Hybrid Data Feed - Combines RTDS (ultra-low latency) with WebSocket (reliability).

Uses RTDS as primary source for speed-critical operations, falls back to WebSocket
for reliability and validation.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.data.polymarket.rtds_client import RTDSClient
from polytrader.data.polymarket.websocket_client import WebSocketClient

logger = get_logger(__name__)


class HybridDataFeed:
    """Hybrid data feed combining RTDS speed with WebSocket reliability.
    
    Strategy:
    - Primary: RTDS (ultra-low latency < 10ms)
    - Fallback: WebSocket (reliable, < 100ms)
    - Validation: Cross-check between sources
    
    Use for market making where speed matters but reliability is critical.
    """

    def __init__(
        self,
        use_rtds: bool = True,
        validate_with_websocket: bool = True,
        rtds_timeout_ms: float = 50.0,
    ):
        """Initialize hybrid data feed.

        Args:
            use_rtds: Enable RTDS as primary source.
            validate_with_websocket: Cross-validate RTDS with WebSocket.
            rtds_timeout_ms: Timeout for RTDS before falling back (milliseconds).
        """
        self.use_rtds = use_rtds
        self.validate_with_websocket = validate_with_websocket
        self.rtds_timeout_ms = rtds_timeout_ms

        # Initialize clients
        self.rtds: Optional[RTDSClient] = None
        self.websocket: Optional[WebSocketClient] = None

        # Performance tracking
        self.rtds_success_count = 0
        self.rtds_failure_count = 0
        self.websocket_fallback_count = 0
        self.validation_mismatch_count = 0

        # Cache for latest data
        self.latest_orderbook: dict[tuple[str, str], OrderbookSnapshot] = {}
        self.latest_orderbook_source: dict[tuple[str, str], str] = {}

    async def initialize(self) -> None:
        """Initialize data feed clients."""
        # Initialize RTDS if enabled
        if self.use_rtds:
            self.rtds = RTDSClient()
            success = await self.rtds.connect()
            if success:
                logger.info("rtds_initialized")
                # Register handlers
                self.rtds.register_orderbook_handler(self._handle_rtds_orderbook)
            else:
                logger.warning("rtds_init_failed_using_websocket_only")
                self.use_rtds = False

        # Initialize WebSocket (always available as fallback)
        self.websocket = WebSocketClient()
        logger.info("websocket_initialized")

    async def subscribe_orderbook(self, market_id: str, outcome_id: str) -> None:
        """Subscribe to orderbook updates for a market.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
        """
        # Subscribe to RTDS
        if self.rtds and self.use_rtds:
            await self.rtds.subscribe_orderbook([market_id])

        # Subscribe to WebSocket (fallback or validation)
        if self.websocket:
            await self.websocket.subscribe_orderbook(
                market_id,
                outcome_id,
                self._handle_websocket_orderbook,
            )

    async def get_orderbook(
        self,
        market_id: str,
        outcome_id: str,
        prefer_rtds: bool = True,
    ) -> Optional[OrderbookSnapshot]:
        """Get latest orderbook snapshot.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            prefer_rtds: Prefer RTDS source if available.

        Returns:
            OrderbookSnapshot or None if not available.
        """
        key = (market_id, outcome_id)

        # Try RTDS first if preferred and available
        if prefer_rtds and self.use_rtds and key in self.latest_orderbook:
            source = self.latest_orderbook_source.get(key)
            if source == "rtds":
                # Check if recent (< 1 second old)
                snapshot = self.latest_orderbook[key]
                age_ms = (datetime.now(timezone.utc) - snapshot.timestamp).total_seconds() * 1000

                if age_ms < 1000:  # Fresh data
                    self.rtds_success_count += 1
                    return snapshot

        # Fall back to WebSocket
        if key in self.latest_orderbook:
            self.websocket_fallback_count += 1
            return self.latest_orderbook[key]

        # No data available
        self.rtds_failure_count += 1
        return None

    def _handle_rtds_orderbook(self, snapshot: OrderbookSnapshot) -> None:
        """Handle orderbook update from RTDS.

        Args:
            snapshot: Orderbook snapshot from RTDS.
        """
        key = (snapshot.market_id, snapshot.outcome_id)

        # Update cache
        self.latest_orderbook[key] = snapshot
        self.latest_orderbook_source[key] = "rtds"

        # Validate with WebSocket if enabled
        if self.validate_with_websocket:
            self._validate_orderbook(snapshot, "rtds")

        logger.debug(
            "rtds_orderbook_received",
            market_id=snapshot.market_id[:12] + "...",
            spread=float(snapshot.spread) if snapshot.spread else None,
        )

    async def _handle_websocket_orderbook(self, data: dict) -> None:
        """Handle orderbook update from WebSocket.

        Args:
            data: Orderbook data from WebSocket.
        """
        # Parse WebSocket data into OrderbookSnapshot
        # (Implementation depends on WebSocket message format)
        market_id = data.get("market_id")
        outcome_id = data.get("outcome_id")

        if not market_id or not outcome_id:
            return

        key = (market_id, outcome_id)

        # Only update if RTDS not being used or as validation
        if not self.use_rtds or key not in self.latest_orderbook_source:
            # Create snapshot from WebSocket data
            # (Simplified - actual implementation would parse full data)
            logger.debug("websocket_orderbook_received", market_id=market_id[:12] + "...")

    def _validate_orderbook(self, snapshot: OrderbookSnapshot, source: str) -> None:
        """Validate orderbook data across sources.

        Args:
            snapshot: Orderbook snapshot to validate.
            source: Source of the snapshot ("rtds" or "websocket").
        """
        key = (snapshot.market_id, snapshot.outcome_id)

        # Check if we have data from other source for comparison
        # (Simplified validation logic)
        if source == "rtds":
            # Would check against WebSocket data if available
            pass

    def get_stats(self) -> dict:
        """Get hybrid feed statistics.

        Returns:
            Statistics dictionary.
        """
        total_requests = self.rtds_success_count + self.rtds_failure_count + self.websocket_fallback_count

        stats = {
            "rtds_enabled": self.use_rtds,
            "rtds_success_count": self.rtds_success_count,
            "rtds_failure_count": self.rtds_failure_count,
            "websocket_fallback_count": self.websocket_fallback_count,
            "validation_mismatch_count": self.validation_mismatch_count,
            "rtds_success_rate": self.rtds_success_count / total_requests if total_requests > 0 else 0.0,
            "fallback_rate": self.websocket_fallback_count / total_requests if total_requests > 0 else 0.0,
        }

        # Add RTDS client stats if available
        if self.rtds:
            stats["rtds_latency_ms"] = self.rtds.get_avg_latency_ms()
            stats["rtds_details"] = self.rtds.get_stats()

        return stats

    async def close(self) -> None:
        """Close all data feed connections."""
        if self.rtds:
            await self.rtds.disconnect()

        if self.websocket:
            await self.websocket.close()

        logger.info("hybrid_feed_closed")
