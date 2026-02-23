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
