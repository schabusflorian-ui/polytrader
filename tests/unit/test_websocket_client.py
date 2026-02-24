"""
Unit tests for Polymarket WebSocketClient.

M-031: websocket_connection_closed logs code and reason for diagnosis.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from websockets.exceptions import ConnectionClosed
from websockets.frames import Close

from polytrader.data.polymarket.websocket_client import WebSocketClient


class _AsyncIterRaises:
    """Async iterator that raises on first __anext__."""

    def __init__(self, exc: BaseException) -> None:
        self._exc = exc

    def __aiter__(self) -> "_AsyncIterRaises":
        return self

    async def __anext__(self) -> None:
        raise self._exc


class TestWebSocketClientConnectionClosedLogging:
    """Test that ConnectionClosed is logged with code and reason (M-031)."""

    @pytest.mark.asyncio
    async def test_connection_closed_logs_code_and_reason_from_rcvd(self) -> None:
        """When ConnectionClosed has rcvd close frame, log includes code and reason."""
        client = WebSocketClient()
        client.websocket = _AsyncIterRaises(
            ConnectionClosed(
                rcvd=Close(1001, "going away"),
                sent=None,
            )
        )
        client.running = True
        client.reconnect_attempts = client.max_reconnect_attempts  # No reconnection

        with patch(
            "polytrader.data.polymarket.websocket_client.logger"
        ) as mock_logger:
            await client.listen()

        mock_logger.warning.assert_called_once()
        call = mock_logger.warning.call_args
        assert call[0][0] == "websocket_connection_closed"
        assert call[1]["code"] == 1001
        assert call[1]["reason"] == "going away"

    @pytest.mark.asyncio
    async def test_connection_closed_logs_code_and_reason_from_sent(self) -> None:
        """When ConnectionClosed has only sent (no rcvd), log uses sent code/reason."""
        client = WebSocketClient()
        client.websocket = _AsyncIterRaises(
            ConnectionClosed(
                rcvd=None,
                sent=Close(1000, "normal closure"),
            )
        )
        client.running = True
        client.reconnect_attempts = client.max_reconnect_attempts

        with patch(
            "polytrader.data.polymarket.websocket_client.logger"
        ) as mock_logger:
            await client.listen()

        mock_logger.warning.assert_called_once()
        call = mock_logger.warning.call_args
        assert call[0][0] == "websocket_connection_closed"
        assert call[1]["code"] == 1000
        assert call[1]["reason"] == "normal closure"

    @pytest.mark.asyncio
    async def test_connection_closed_no_rcvd_sent_no_crash(self) -> None:
        """When ConnectionClosed has no rcvd/sent, we log and do not crash.

        Some websockets versions set deprecated e.code/e.reason (e.g. 1006) when
        rcvd/sent are None; we log whatever is available.
        """
        client = WebSocketClient()
        client.websocket = _AsyncIterRaises(
            ConnectionClosed(rcvd=None, sent=None)
        )
        client.running = True
        client.reconnect_attempts = client.max_reconnect_attempts

        with patch(
            "polytrader.data.polymarket.websocket_client.logger"
        ) as mock_logger:
            await client.listen()

        mock_logger.warning.assert_called_once()
        call = mock_logger.warning.call_args
        assert call[0][0] == "websocket_connection_closed"
        assert "code" in call[1]
        assert "reason" in call[1]


class TestWebSocketStats:
    """Tests for WebSocketStats tracking."""

    @pytest.fixture(autouse=True)
    def reset_stats(self):
        """Reset stats before and after each test."""
        from polytrader.data.polymarket.websocket_client import _websocket_stats
        _websocket_stats.reset()
        yield
        _websocket_stats.reset()

    def test_stats_record_connect(self):
        """Test that connection is recorded correctly."""
        from polytrader.data.polymarket.websocket_client import (
            _websocket_stats,
            get_websocket_stats,
        )

        _websocket_stats.record_connect()

        stats = get_websocket_stats()
        assert stats["total_connects"] == 1
        assert stats["connected"] is True
        assert stats["uptime_seconds"] is not None
        assert stats["current_reconnect_attempt"] == 0

    def test_stats_record_disconnect(self):
        """Test that disconnection is recorded correctly."""
        from polytrader.data.polymarket.websocket_client import (
            _websocket_stats,
            get_websocket_stats,
        )

        _websocket_stats.record_connect()
        _websocket_stats.record_disconnect()

        stats = get_websocket_stats()
        assert stats["total_connects"] == 1
        assert stats["total_disconnects"] == 1
        assert stats["connected"] is False
        assert stats["uptime_seconds"] is None

    def test_stats_record_reconnect(self):
        """Test that reconnection attempts are tracked."""
        from polytrader.data.polymarket.websocket_client import (
            _websocket_stats,
            get_websocket_stats,
        )

        _websocket_stats.record_reconnect(1)
        _websocket_stats.record_reconnect(2)

        stats = get_websocket_stats()
        assert stats["total_reconnects"] == 2
        assert stats["current_reconnect_attempt"] == 2

    def test_stats_record_messages(self):
        """Test that message stats are tracked correctly."""
        from polytrader.data.polymarket.websocket_client import (
            _websocket_stats,
            get_websocket_stats,
        )

        _websocket_stats.record_message_received()
        _websocket_stats.record_message_received()
        _websocket_stats.record_message_sent()
        _websocket_stats.record_message_error()

        stats = get_websocket_stats()
        assert stats["messages_received"] == 2
        assert stats["messages_sent"] == 1
        assert stats["message_errors"] == 1

    def test_stats_record_connection_failure(self):
        """Test that connection failures are tracked."""
        from polytrader.data.polymarket.websocket_client import (
            _websocket_stats,
            get_websocket_stats,
        )

        _websocket_stats.record_connection_failure()
        _websocket_stats.record_connection_failure()

        stats = get_websocket_stats()
        assert stats["connection_failures"] == 2

    def test_stats_update_subscriptions(self):
        """Test that subscription count is updated."""
        from polytrader.data.polymarket.websocket_client import (
            _websocket_stats,
            get_websocket_stats,
        )

        _websocket_stats.update_subscriptions(5)

        stats = get_websocket_stats()
        assert stats["active_subscriptions"] == 5

    def test_stats_accumulate(self):
        """Test that stats accumulate across multiple operations."""
        from polytrader.data.polymarket.websocket_client import (
            _websocket_stats,
            get_websocket_stats,
        )

        # Simulate a connection lifecycle
        _websocket_stats.record_connect()
        _websocket_stats.update_subscriptions(3)
        _websocket_stats.record_message_received()
        _websocket_stats.record_message_received()
        _websocket_stats.record_message_sent()
        _websocket_stats.record_disconnect()
        _websocket_stats.record_reconnect(1)
        _websocket_stats.record_connect()
        _websocket_stats.update_subscriptions(3)

        stats = get_websocket_stats()
        assert stats["total_connects"] == 2
        assert stats["total_disconnects"] == 1
        assert stats["total_reconnects"] == 1
        assert stats["messages_received"] == 2
        assert stats["messages_sent"] == 1
        assert stats["active_subscriptions"] == 3
        assert stats["connected"] is True

    def test_stats_uptime_none_when_disconnected(self):
        """Test that uptime is None when not connected."""
        from polytrader.data.polymarket.websocket_client import get_websocket_stats

        stats = get_websocket_stats()
        assert stats["connected"] is False
        assert stats["uptime_seconds"] is None
