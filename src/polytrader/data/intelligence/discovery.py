"""
Intelligence Discovery - Enhanced market discovery for continuous operation.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Optional

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.data.ingestion import MarketDiscoveryService
from polytrader.data.intelligence.models import MarketLifecycleState
from polytrader.data.storage import Database, MarketRepository, get_database

logger = get_logger(__name__)


class IntelligenceDiscovery:
    """Enhanced market discovery for continuous intelligence gathering."""

    def __init__(self, database: Optional[Database] = None):
        """Initialize intelligence discovery.

        Args:
            database: Database instance (uses global if None).
        """
        self.settings = get_settings()
        self.database = database or get_database()
        self.discovery_service = MarketDiscoveryService(database=self.database)

        # Track discovery statistics
        self._stats = {
            "total_discovered": 0,
            "new_markets": 0,
            "updated_markets": 0,
            "last_discovery": None,
        }

        logger.info("intelligence_discovery_initialized")

    async def discover_markets(self) -> int:
        """Discover new markets from Polymarket.

        Returns:
            Number of new markets discovered.
        """
        logger.info("discovering_markets")

        try:
            # Run sync discovery in thread to avoid blocking the event loop (M-041)
            count = await asyncio.to_thread(
                self.discovery_service.discover_markets,
                status="open",
                limit=1000,  # Discover up to 1000 markets per cycle
                incremental=True,  # Only fetch new markets
            )

            self._stats["new_markets"] += count
            self._stats["total_discovered"] += count
            self._stats["last_discovery"] = datetime.now(timezone.utc)

            logger.info("markets_discovered", count=count)
            return count

        except Exception as e:
            logger.error("market_discovery_failed", error=str(e), exc_info=True)
            return 0

    def track_market_lifecycle(self, market_id: str) -> MarketLifecycleState:
        """Track lifecycle state of a market.

        Args:
            market_id: Market ID to track.

        Returns:
            Current lifecycle state.
        """
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            market = market_repo.get(market_id)

            if not market:
                return MarketLifecycleState(
                    market_id=market_id,
                    current_state="unknown",
                )

            # Determine lifecycle state
            current_state = "unknown"
            days_until_close = None

            if market.status == "open":
                if market.end_date:
                    days_until_close = (market.end_date - datetime.now(timezone.utc)).days

                    if days_until_close <= 1:
                        current_state = "closing"
                    elif market.volume_24h and market.volume_24h > 1000:
                        current_state = "active"
                    else:
                        current_state = "new"
                else:
                    current_state = "active"

            elif market.status == "closed":
                current_state = "closed"
            elif market.status == "resolved":
                current_state = "resolved"

            # Determine activity level
            activity_level = "unknown"
            if market.volume_24h is not None:
                if market.volume_24h > 10000:
                    activity_level = "high"
                elif market.volume_24h > 1000:
                    activity_level = "medium"
                elif market.volume_24h > 0:
                    activity_level = "low"
                else:
                    activity_level = "dormant"

            return MarketLifecycleState(
                market_id=market_id,
                current_state=current_state,
                days_until_close=days_until_close if days_until_close else None,
                activity_level=activity_level,
            )

    def get_stats(self) -> dict:
        """Get discovery statistics.

        Returns:
            Dictionary with statistics.
        """
        return self._stats.copy()
