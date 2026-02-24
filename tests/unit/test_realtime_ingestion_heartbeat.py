"""Unit tests for RealtimeIngestionService heartbeat subscription_id alignment (Option B).

Ensures wire market_id (e.g. condition_id 0x...) is normalized to numeric before
building sub_id so record_message matches the IDs used at register.
"""

from unittest.mock import MagicMock, patch

import pytest

from polytrader.data.ingestion.pipeline_monitor import PipelineMonitor
from polytrader.data.ingestion.realtime_ingestion import RealtimeIngestionService


@pytest.fixture
def mock_db():
    return MagicMock()


@pytest.fixture
def service_with_monitor(mock_db):
    """RealtimeIngestionService with a real PipelineMonitor so we can assert heartbeat state."""
    monitor = PipelineMonitor(stale_threshold_seconds=60.0)
    return RealtimeIngestionService(database=mock_db, monitor=monitor)


class TestNormalizeMarketIdForHeartbeat:
    """_normalize_market_id_for_heartbeat and its use in handlers."""

    def test_numeric_passthrough(self, service_with_monitor):
        """Numeric market_id is returned as-is (no DB call for 0x)."""
        result = service_with_monitor._normalize_market_id_for_heartbeat("1349991")
        assert result == "1349991"

    def test_none_passthrough(self, service_with_monitor):
        """None or empty returns as-is."""
        assert service_with_monitor._normalize_market_id_for_heartbeat(None) is None
        assert service_with_monitor._normalize_market_id_for_heartbeat("") == ""

    def test_condition_id_resolves_to_numeric(self, service_with_monitor, mock_db):
        """When market_id is 0x..., resolve_to_db_market_id is called and result returned."""
        with patch(
            "polytrader.data.storage.repositories.MarketRepository"
        ) as repo_cls:
            mock_repo = MagicMock()
            mock_repo.resolve_to_db_market_id.return_value = "1129962"
            mock_session = MagicMock()
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=None)
            mock_db.session.return_value = mock_session
            repo_cls.return_value = mock_repo

            result = service_with_monitor._normalize_market_id_for_heartbeat(
                "0xd2101444fd198889a3dc8b1009fe38e334b03d51a79520240e09bbafbe513136"
            )
            assert result == "1129962"
            mock_repo.resolve_to_db_market_id.assert_called_once()

    def test_condition_id_unresolved_returns_none(self, service_with_monitor, mock_db):
        """When market_id is 0x... and resolver returns None, return None."""
        with patch(
            "polytrader.data.storage.repositories.MarketRepository"
        ) as repo_cls:
            mock_repo = MagicMock()
            mock_repo.resolve_to_db_market_id.return_value = None
            mock_session = MagicMock()
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=None)
            mock_db.session.return_value = mock_session
            repo_cls.return_value = mock_repo

            result = service_with_monitor._normalize_market_id_for_heartbeat("0xabc")
            assert result is None


class TestHandlePriceUpdateHeartbeatAlignment:
    """_handle_price_update uses normalized market_id for record_message."""

    @pytest.mark.asyncio
    async def test_condition_id_in_payload_normalized_before_record_message(
        self, service_with_monitor, mock_db
    ):
        """When payload has condition_id, record_message is called with numeric sub_id."""
        with patch(
            "polytrader.data.storage.repositories.MarketRepository"
        ) as repo_cls:
            mock_repo = MagicMock()
            mock_repo.resolve_to_db_market_id.return_value = "1349991"
            mock_session = MagicMock()
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=None)
            mock_db.session.return_value = mock_session
            repo_cls.return_value = mock_repo

            record_message_calls = []

            def capture_record_message(stream_type: str, sub_id: str):
                record_message_calls.append((stream_type, sub_id))

            service_with_monitor.monitor.record_message = capture_record_message

            with patch(
                "polytrader.data.ingestion.realtime_ingestion.OutcomeRepository"
            ), patch(
                "polytrader.data.storage.repositories.PositionRepository"
            ):
                payload = {
                    "market": "0xabc123",
                    "asset_id": "token99",
                    "price": 0.55,
                }
                await service_with_monitor._handle_price_update(payload)

            mock_repo.resolve_to_db_market_id.assert_called_with("0xabc123")
            assert len(record_message_calls) == 1
            assert record_message_calls[0][0] == "price"
            assert record_message_calls[0][1] == "price:1349991:token99"

    @pytest.mark.asyncio
    async def test_condition_id_unresolved_skips_record_message(
        self, service_with_monitor, mock_db
    ):
        """When payload has 0x and resolver returns None, record_message is not called."""
        with patch(
            "polytrader.data.storage.repositories.MarketRepository"
        ) as repo_cls:
            mock_repo = MagicMock()
            mock_repo.resolve_to_db_market_id.return_value = None
            mock_session = MagicMock()
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=None)
            mock_db.session.return_value = mock_session
            repo_cls.return_value = mock_repo

            record_message_calls = []

            def capture_record_message(stream_type: str, sub_id: str):
                record_message_calls.append((stream_type, sub_id))

            service_with_monitor.monitor.record_message = capture_record_message

            with patch(
                "polytrader.data.ingestion.realtime_ingestion.OutcomeRepository"
            ), patch(
                "polytrader.data.storage.repositories.PositionRepository"
            ):
                payload = {
                    "market": "0xunresolved",
                    "asset_id": "token99",
                    "price": 0.55,
                }
                await service_with_monitor._handle_price_update(payload)

            # record_message should not have been called (we skip when 0x and resolved None)
            assert len(record_message_calls) == 0

    @pytest.mark.asyncio
    async def test_numeric_in_payload_record_message_called(self, service_with_monitor, mock_db):
        """When payload has numeric market_id, record_message is called with that id."""
        record_message_calls = []

        def capture_record_message(stream_type: str, sub_id: str):
            record_message_calls.append((stream_type, sub_id))

        service_with_monitor.monitor.record_message = capture_record_message

        with patch(
            "polytrader.data.ingestion.realtime_ingestion.OutcomeRepository"
        ), patch(
            "polytrader.data.storage.repositories.PositionRepository"
        ):
            payload = {"market": "1349991", "asset_id": "token99", "price": 0.55}
            await service_with_monitor._handle_price_update(payload)

        assert len(record_message_calls) == 1
        assert record_message_calls[0][0] == "price"
        assert record_message_calls[0][1] == "price:1349991:token99"


class TestHandleOrderbookUpdateHeartbeatAlignment:
    """_handle_orderbook_update uses normalized market_id for record_message."""

    @pytest.mark.asyncio
    async def test_condition_id_normalized_in_orderbook_handler(
        self, service_with_monitor, mock_db
    ):
        """When orderbook payload has condition_id, record_message uses numeric sub_id."""
        with patch(
            "polytrader.data.storage.repositories.MarketRepository"
        ) as repo_cls:
            mock_repo = MagicMock()
            mock_repo.resolve_to_db_market_id.return_value = "1349991"
            mock_session = MagicMock()
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=None)
            mock_db.session.return_value = mock_session
            repo_cls.return_value = mock_repo

            record_message_calls = []

            def capture_record_message(stream_type: str, sub_id: str):
                record_message_calls.append((stream_type, sub_id))

            service_with_monitor.monitor.record_message = capture_record_message

            with patch(
                "polytrader.data.ingestion.orderbook_ingestion.OrderbookIngestionService"
            ):
                payload = {"market": "0xabc123", "asset_id": "token99"}
                await service_with_monitor._handle_orderbook_update(payload)

            assert len(record_message_calls) == 1
            assert record_message_calls[0][0] == "orderbook"
            assert record_message_calls[0][1] == "orderbook:1349991:token99"


class TestSubscriptionIdAlignmentEndToEnd:
    """End-to-end: register (numeric) → wire messages (0x + numeric) → health_check shows healthy."""

    @pytest.mark.asyncio
    async def test_register_then_messages_then_health_check_healthy(
        self, service_with_monitor, mock_db
    ):
        """Simulate start() registration with numeric IDs; process price messages (one 0x, one numeric); assert health_check shows 2 healthy, 0 stale."""
        # 1. Register subscriptions exactly as RealtimeIngestionService.start() does (numeric market_id from DB)
        service_with_monitor.monitor.heartbeat.register("price:1349991:tok1")
        service_with_monitor.monitor.heartbeat.register("price:1349992:tok2")

        # 2. Resolve 0x -> numeric for first market; second stays numeric
        with patch(
            "polytrader.data.storage.repositories.MarketRepository"
        ) as repo_cls:
            mock_repo = MagicMock()
            mock_repo.resolve_to_db_market_id.return_value = "1349991"
            mock_session = MagicMock()
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=None)
            mock_db.session.return_value = mock_session
            repo_cls.return_value = mock_repo

            with patch(
                "polytrader.data.ingestion.realtime_ingestion.OutcomeRepository"
            ), patch(
                "polytrader.data.storage.repositories.PositionRepository"
            ):
                # Message 1: wire sends condition_id; normalized to 1349991 -> record_message("price", "price:1349991:tok1")
                await service_with_monitor._handle_price_update(
                    {"market": "0xabc123", "asset_id": "tok1", "price": 0.55}
                )
                # Message 2: wire sends numeric; passthrough -> record_message("price", "price:1349992:tok2")
                await service_with_monitor._handle_price_update(
                    {"market": "1349992", "asset_id": "tok2", "price": 0.45}
                )

        # 3. Health check: same subscription_ids that were registered received record_message
        health = service_with_monitor.monitor.health_check()
        hb = health["heartbeat"]
        assert hb["total_subscriptions"] == 2
        assert hb["healthy"] == 2
        assert hb["stale"] == 0
        assert hb["total_messages"] == 2
        assert "price:1349991:tok1" not in (hb.get("stale_ids") or [])
        assert "price:1349992:tok2" not in (hb.get("stale_ids") or [])


class TestHeartbeatSkipCounter:
    """Tests for _heartbeat_skip_count tracking when IDs can't be resolved."""

    @pytest.mark.asyncio
    async def test_skip_counter_incremented_on_unresolved_condition_id(
        self, service_with_monitor, mock_db
    ):
        """When 0x market_id can't be resolved, _heartbeat_skip_count increments."""
        with patch(
            "polytrader.data.storage.repositories.MarketRepository"
        ) as repo_cls:
            mock_repo = MagicMock()
            mock_repo.resolve_to_db_market_id.return_value = None  # Unresolved
            mock_session = MagicMock()
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=None)
            mock_db.session.return_value = mock_session
            repo_cls.return_value = mock_repo

            with patch(
                "polytrader.data.ingestion.realtime_ingestion.OutcomeRepository"
            ), patch(
                "polytrader.data.storage.repositories.PositionRepository"
            ):
                # Initial count should be 0
                assert service_with_monitor._heartbeat_skip_count == 0

                # Send message with unresolvable 0x market_id
                await service_with_monitor._handle_price_update(
                    {"market": "0xunresolved1", "asset_id": "tok1", "price": 0.55}
                )
                assert service_with_monitor._heartbeat_skip_count == 1

                # Send another unresolvable message
                await service_with_monitor._handle_price_update(
                    {"market": "0xunresolved2", "asset_id": "tok2", "price": 0.45}
                )
                assert service_with_monitor._heartbeat_skip_count == 2

    @pytest.mark.asyncio
    async def test_skip_counter_not_incremented_for_numeric_ids(
        self, service_with_monitor, mock_db
    ):
        """Numeric market_ids don't increment skip counter."""
        with patch(
            "polytrader.data.ingestion.realtime_ingestion.OutcomeRepository"
        ), patch(
            "polytrader.data.storage.repositories.PositionRepository"
        ):
            initial_count = service_with_monitor._heartbeat_skip_count

            await service_with_monitor._handle_price_update(
                {"market": "1349991", "asset_id": "tok1", "price": 0.55}
            )

            # Count should not have changed
            assert service_with_monitor._heartbeat_skip_count == initial_count
