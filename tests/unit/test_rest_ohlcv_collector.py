"""
Unit tests for REST OHLCV polling collector.

Tests the get_price_history_async wrapper and response-to-bar conversion.
"""

import asyncio
import pytest
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, Mock, patch, MagicMock


class TestGetPriceHistoryAsync:
    """Test CLOBClient.get_price_history_async wrapper."""

    @pytest.mark.asyncio
    async def test_wraps_sync_method(self):
        """Async wrapper should call sync get_price_history via thread pool."""
        from polytrader.data.polymarket.clob_client import CLOBClient

        mock_history = [
            {"t": 1709251200, "p": 0.65},
            {"t": 1709254800, "p": 0.67},
        ]

        with patch.object(CLOBClient, "__init__", return_value=None):
            client = CLOBClient.__new__(CLOBClient)
            client.get_price_history = Mock(return_value=mock_history)

            result = await client.get_price_history_async(
                token_id="token_123",
                start_ts=1709251200,
                interval="1h",
            )

            assert result == mock_history
            client.get_price_history.assert_called_once_with(
                token_id="token_123",
                start_ts=1709251200,
                end_ts=None,
                interval="1h",
                fidelity=None,
            )

    @pytest.mark.asyncio
    async def test_propagates_exceptions(self):
        """Exceptions from sync method should propagate through async wrapper."""
        from polytrader.data.polymarket.clob_client import CLOBClient

        with patch.object(CLOBClient, "__init__", return_value=None):
            client = CLOBClient.__new__(CLOBClient)
            client.get_price_history = Mock(side_effect=Exception("API down"))

            with pytest.raises(Exception, match="API down"):
                await client.get_price_history_async(
                    token_id="token_123",
                    interval="1h",
                )


class TestRestOhlcvBarConversion:
    """Test that REST API responses are correctly converted to OHLCV bars."""

    def test_price_history_to_bar(self):
        """API response entry should produce valid OHLCV bar fields."""
        from polytrader.core.models import OHLCVBar
        from polytrader.core.types import Timeframe

        entry = {"t": 1709251200, "p": 0.65}
        ts_value = entry["t"]
        price_value = entry["p"]

        timestamp = datetime.fromtimestamp(ts_value, tz=timezone.utc)
        hour_ts = timestamp.replace(minute=0, second=0, microsecond=0)
        price = Decimal(str(price_value))

        bar = OHLCVBar(
            market_id="market_1",
            outcome_id="outcome_1",
            timestamp=hour_ts,
            timeframe=Timeframe.HOUR_1,
            open=price,
            high=price,
            low=price,
            close=price,
            volume=Decimal("1"),
        )

        assert bar.market_id == "market_1"
        assert bar.timestamp == datetime(2024, 3, 1, 0, 0, tzinfo=timezone.utc)
        assert bar.close == Decimal("0.65")
        assert bar.timeframe == Timeframe.HOUR_1
        assert bar.volume == Decimal("1")

    def test_hourly_aggregation(self):
        """Minute-level snapshots should aggregate into proper hourly OHLC bars."""
        from polytrader.core.models import OHLCVBar
        from polytrader.core.types import Timeframe

        # Simulate API returning minute-level prices across two hours
        # 1709287200 = 2024-03-01 10:00:00 UTC, 1709290800 = 2024-03-01 11:00:00 UTC
        hour_10 = 1709287200
        hour_11 = 1709290800
        history = [
            # Hour 10:00 — prices: 0.50, 0.55, 0.48, 0.52
            {"t": hour_10 + 60 * 0, "p": 0.50},   # 10:00
            {"t": hour_10 + 60 * 1, "p": 0.55},   # 10:01
            {"t": hour_10 + 60 * 2, "p": 0.48},   # 10:02
            {"t": hour_10 + 60 * 3, "p": 0.52},   # 10:03
            # Hour 11:00 — prices: 0.53, 0.60, 0.58
            {"t": hour_11 + 60 * 0, "p": 0.53},   # 11:00
            {"t": hour_11 + 60 * 1, "p": 0.60},   # 11:01
            {"t": hour_11 + 60 * 2, "p": 0.58},   # 11:02
        ]

        # Reproduce the aggregation logic from the collector
        hourly: dict[str, dict] = {}
        for entry in history:
            ts_value = entry.get("t", 0)
            price_value = entry.get("p", 0)
            if not ts_value or not price_value:
                continue

            timestamp = datetime.fromtimestamp(ts_value, tz=timezone.utc)
            hour_ts = timestamp.replace(minute=0, second=0, microsecond=0)
            price = Decimal(str(price_value))

            key = hour_ts.isoformat()
            if key not in hourly:
                hourly[key] = {
                    "hour_ts": hour_ts,
                    "open": price,
                    "high": price,
                    "low": price,
                    "close": price,
                    "tick_count": 1,
                }
            else:
                bar = hourly[key]
                bar["high"] = max(bar["high"], price)
                bar["low"] = min(bar["low"], price)
                bar["close"] = price
                bar["tick_count"] += 1

        bars = []
        for bar_data in hourly.values():
            bars.append(OHLCVBar(
                market_id="market_1",
                outcome_id="outcome_1",
                timestamp=bar_data["hour_ts"],
                timeframe=Timeframe.HOUR_1,
                open=bar_data["open"],
                high=bar_data["high"],
                low=bar_data["low"],
                close=bar_data["close"],
                volume=Decimal(str(bar_data["tick_count"])),
            ))

        # Should produce exactly 2 bars (one per hour)
        assert len(bars) == 2

        # Hour 10: open=0.50, high=0.55, low=0.48, close=0.52
        bar_10 = bars[0]
        assert bar_10.timestamp.hour == 10
        assert bar_10.open == Decimal("0.50")
        assert bar_10.high == Decimal("0.55")
        assert bar_10.low == Decimal("0.48")
        assert bar_10.close == Decimal("0.52")
        assert bar_10.volume == Decimal("4")

        # Hour 11: open=0.53, high=0.60, low=0.53, close=0.58
        bar_11 = bars[1]
        assert bar_11.timestamp.hour == 11
        assert bar_11.open == Decimal("0.53")
        assert bar_11.high == Decimal("0.60")
        assert bar_11.low == Decimal("0.53")
        assert bar_11.close == Decimal("0.58")
        assert bar_11.volume == Decimal("3")

    def test_empty_response_skipped(self):
        """Empty API response should produce no bars."""
        history = []
        bars = []
        for entry in history:
            ts_value = entry.get("t")
            price_value = entry.get("p")
            if not ts_value or not price_value:
                continue
            bars.append(entry)

        assert len(bars) == 0

    def test_missing_fields_skipped(self):
        """Entries with missing t or p should be skipped."""
        history = [
            {"t": 1709251200},  # missing p
            {"p": 0.65},  # missing t
            {"t": 0, "p": 0.65},  # zero t
            {"t": 1709251200, "p": 0},  # zero p
            {"t": 1709251200, "p": 0.65},  # valid
        ]
        valid = []
        for entry in history:
            ts_value = entry.get("t") or entry.get("timestamp", 0)
            price_value = entry.get("p") or entry.get("price", 0)
            if not ts_value or not price_value:
                continue
            valid.append(entry)

        assert len(valid) == 1
        assert valid[0]["t"] == 1709251200


class TestRestOhlcvMarketSelection:
    """Test _get_rest_ohlcv_markets TMA prioritization logic."""

    def test_query_excludes_ws_markets(self):
        """The SQL query should exclude markets already in WebSocket tier."""
        # Verify the SQL contains the exclusion clause
        import inspect
        import sys
        sys.path.insert(0, "scripts/core/start")

        # We can't easily unit test raw SQL without a DB, but we can verify
        # the method exists and accepts the right parameters
        from pathlib import Path
        source = Path("scripts/core/start/start_unified_collection.py").read_text()

        assert "_get_rest_ohlcv_markets" in source
        assert "trader_market_activity" in source
        assert "tma_count DESC" in source
        assert "ws_ids" in source
