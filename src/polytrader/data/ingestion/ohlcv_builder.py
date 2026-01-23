"""
OHLCV Builder Service

Builds OHLCV bars from trade data for markets where /prices-history is unavailable.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import OHLCVBar
from polytrader.core.types import Timeframe

logger = get_logger(__name__)


class OHLCVBuilder:
    """Builds OHLCV bars from trade data."""

    def __init__(self):
        """Initialize OHLCV builder."""
        pass

    def build_from_trades(
        self,
        trades: list[dict],
        market_id: str,
        outcome_id: str,
        timeframe: Timeframe,
        start_date: datetime,
        end_date: datetime,
    ) -> list[OHLCVBar]:
        """Build OHLCV bars from trade data.

        Aggregates trades into timeframes and calculates OHLCV values.

        Args:
            trades: List of trade dictionaries with keys:
                - timestamp: Unix timestamp (seconds or milliseconds)
                - price: Trade price (float or Decimal)
                - size: Trade size (float or Decimal)
            market_id: Market ID.
            outcome_id: Outcome ID (CLOB token ID).
            timeframe: Target timeframe for bars.
            start_date: Start date for data range.
            end_date: End date for data range.

        Returns:
            List of OHLCVBar objects, sorted by timestamp (oldest first).
        """
        if not trades:
            logger.debug("no_trades_to_build_ohlcv", market_id=market_id, outcome_id=outcome_id)
            return []

        # Calculate timeframe duration in seconds
        timeframe_seconds = self._get_timeframe_seconds(timeframe)

        # Group trades by timeframe bucket
        bars_dict: dict[int, dict] = defaultdict(lambda: {
            "prices": [],
            "sizes": [],
            "timestamps": [],
        })

        for trade in trades:
            # Parse timestamp (handle both seconds and milliseconds)
            ts = trade.get("timestamp")
            if isinstance(ts, str):
                ts = int(float(ts))
            elif isinstance(ts, (int, float)):
                ts = int(ts)
            else:
                continue

            # Convert to seconds if in milliseconds (> year 2100)
            if ts > 4102444800:  # Jan 1, 2100 in seconds
                ts = ts // 1000

            # Parse price
            price = trade.get("price")
            if price is None:
                continue
            try:
                price = Decimal(str(price))
            except (ValueError, TypeError):
                continue

            # Parse size (volume)
            size = trade.get("size", 0)
            try:
                size = Decimal(str(size))
            except (ValueError, TypeError):
                size = Decimal("0")

            # Skip trades outside date range
            trade_dt = datetime.fromtimestamp(ts, tz=None)
            if trade_dt < start_date or trade_dt > end_date:
                continue

            # Calculate bucket timestamp (round down to timeframe boundary)
            bucket_ts = (ts // timeframe_seconds) * timeframe_seconds
            bucket_dt = datetime.fromtimestamp(bucket_ts, tz=None)

            # Store trade data in bucket
            bars_dict[bucket_ts]["prices"].append(price)
            bars_dict[bucket_ts]["sizes"].append(size)
            bars_dict[bucket_ts]["timestamps"].append(ts)

        # Build OHLCV bars from buckets
        bars = []
        for bucket_ts in sorted(bars_dict.keys()):
            bucket = bars_dict[bucket_ts]
            prices = bucket["prices"]
            sizes = bucket["sizes"]

            if not prices:
                continue

            # Calculate OHLCV
            open_price = prices[0]
            close_price = prices[-1]
            high_price = max(prices)
            low_price = min(prices)
            volume = sum(sizes)

            # Create OHLCV bar
            bar = OHLCVBar(
                market_id=market_id,
                outcome_id=outcome_id,
                timestamp=datetime.fromtimestamp(bucket_ts, tz=None),
                timeframe=timeframe,
                open=open_price,
                high=high_price,
                low=low_price,
                close=close_price,
                volume=volume,
            )
            bars.append(bar)

        logger.info(
            "ohlcv_built_from_trades",
            market_id=market_id,
            outcome_id=outcome_id,
            timeframe=timeframe.value,
            trades_count=len(trades),
            bars_count=len(bars),
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        )

        return bars

    def _get_timeframe_seconds(self, timeframe: Timeframe) -> int:
        """Get timeframe duration in seconds.

        Args:
            timeframe: Timeframe enum.

        Returns:
            Duration in seconds.
        """
        timeframe_map = {
            Timeframe.MINUTE_1: 60,
            Timeframe.MINUTE_5: 300,
            Timeframe.MINUTE_15: 900,
            Timeframe.MINUTE_30: 1800,
            Timeframe.HOUR_1: 3600,
            Timeframe.HOUR_4: 14400,
            Timeframe.DAY_1: 86400,
        }
        return timeframe_map.get(timeframe, 3600)  # Default to 1 hour

    def build_multi_timeframe(
        self,
        trades: list[dict],
        market_id: str,
        outcome_id: str,
        timeframes: list[Timeframe],
        start_date: datetime,
        end_date: datetime,
    ) -> dict[str, list[OHLCVBar]]:
        """Build OHLCV bars for multiple timeframes from the same trade data.

        More efficient than calling build_from_trades multiple times.

        Args:
            trades: List of trade dictionaries.
            market_id: Market ID.
            outcome_id: Outcome ID.
            timeframes: List of timeframes to build.
            start_date: Start date for data range.
            end_date: End date for data range.

        Returns:
            Dictionary mapping timeframe value to list of OHLCVBar objects.
        """
        results = {}
        for timeframe in timeframes:
            bars = self.build_from_trades(
                trades=trades,
                market_id=market_id,
                outcome_id=outcome_id,
                timeframe=timeframe,
                start_date=start_date,
                end_date=end_date,
            )
            results[timeframe.value] = bars

        return results
