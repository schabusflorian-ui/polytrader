"""
Price ingestion service.

Ingests OHLCV price bars from orderbook data or API.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import OHLCVBar
from polytrader.core.types import Timeframe
from polytrader.data.polymarket import CLOBClient
from polytrader.data.storage import Database, OHLCVBarRepository, get_database

logger = get_logger(__name__)


class PriceIngestionService:
    """Service for ingesting price data (OHLCV bars)."""

    def __init__(self, database: Optional[Database] = None, clob_client: Optional[CLOBClient] = None) -> None:
        """Initialize price ingestion service.

        Args:
            database: Database instance (uses global if None).
            clob_client: CLOB API client (creates new if None).
        """
        self.database = database or get_database()
        self.clob_client = clob_client or CLOBClient()

    def ingest_price_bar(self, bar: OHLCVBar) -> None:
        """Ingest a single OHLCV bar.

        Args:
            bar: OHLCV bar to ingest.
        """
        with self.database.session() as session:
            repo = OHLCVBarRepository(session)
            repo.create(bar)
            logger.debug("price_bar_ingested", market_id=bar.market_id, outcome_id=bar.outcome_id)

    def ingest_price_bars(self, bars: list[OHLCVBar]) -> int:
        """Bulk ingest OHLCV bars (optimized for high-frequency writes).

        Args:
            bars: List of OHLCV bars to ingest.

        Returns:
            Number of bars ingested.
        """
        if not bars:
            return 0

        with self.database.session() as session:
            repo = OHLCVBarRepository(session)
            repo.bulk_create(bars)
            logger.info("price_bars_ingested", count=len(bars))
            return len(bars)

    def create_bar_from_orderbook(
        self,
        market_id: str,
        outcome_id: str,
        timeframe: Timeframe,
        timestamp: datetime,
        midpoint_price: Decimal,
        volume: Decimal = Decimal("0"),
    ) -> OHLCVBar:
        """Create OHLCV bar from orderbook midpoint price.

        For simplicity, uses midpoint as OHLC (can be enhanced with actual high/low from orderbook).

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            timeframe: Bar timeframe.
            timestamp: Bar timestamp.
            midpoint_price: Midpoint price from orderbook.
            volume: Trading volume.

        Returns:
            OHLCV bar model.
        """
        return OHLCVBar(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=timestamp,
            timeframe=timeframe,
            open=midpoint_price,
            high=midpoint_price,  # Can be enhanced with actual high
            low=midpoint_price,  # Can be enhanced with actual low
            close=midpoint_price,
            volume=volume,
        )

    def get_current_price(self, market_id: str, outcome_id: str) -> Optional[Decimal]:
        """Get current price from CLOB API.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID (CLOB token ID).

        Returns:
            Current midpoint price or None if unavailable.
        """
        try:
            midpoint = self.clob_client.get_midpoint(market_id, outcome_id)
            return Decimal(str(midpoint))
        except Exception as e:
            logger.warning("price_fetch_failed", market_id=market_id, outcome_id=outcome_id, error=str(e))
            return None

    def close(self) -> None:
        """Close API client connections."""
        self.clob_client.close()
