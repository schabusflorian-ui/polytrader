"""Integration tests for Polygon event subscriber and insider detection pipeline.

These tests verify the end-to-end flow:
1. Raw Ethereum log events → ParsedTrade
2. ParsedTrade → NewTraderDetector
3. Token ID → Market ID mapping via IdentifierMapper
4. Trade detection → Alert generation
"""

import asyncio
import pytest
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from polytrader.data.polygon.event_subscriber import (
    ParsedTrade,
    PolygonEventSubscriber,
    ORDER_FILLED_EVENT_SIGNATURE,
)


class TestEventSubscriberIntegration:
    """Integration tests for PolygonEventSubscriber."""

    def test_full_log_parsing_flow(self):
        """Test complete flow from raw log to ParsedTrade with all fields."""
        # Real-world-like log event structure
        log = {
            "address": "0xC5d563A36AE78145C45a50134d48A1215220f80a",
            "blockHash": "0x" + "ab" * 32,
            "blockNumber": "0x3456789",
            "transactionHash": "0x" + "cd" * 32,
            "transactionIndex": "0x5",
            "logIndex": "0x3",
            "removed": False,
            "topics": [
                # Event signature
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                # Order hash
                "0x" + "11" * 32,
                # Maker address (padded)
                "0x000000000000000000000000" + "aa" * 20,
                # Taker address (padded)
                "0x000000000000000000000000" + "bb" * 20,
            ],
            "data": self._encode_order_data(
                maker_asset_id=0,  # USDC (buying)
                taker_asset_id=12345678901234567890,  # Large token ID
                maker_amount=5000_000_000,  # $5000 USDC
                taker_amount=10000_000_000,  # 10000 outcome tokens
                fee=5_000_000,  # $5 fee
            ),
        }

        trade = ParsedTrade.from_log_event(log)

        assert trade is not None
        assert trade.transaction_hash == "0x" + "cd" * 32
        assert trade.block_number == 0x3456789
        assert trade.maker == "0x" + "aa" * 20
        assert trade.taker == "0x" + "bb" * 20
        assert trade.side == "BUY"
        assert trade.size_usd == Decimal("5000")
        assert trade.price == Decimal("0.5")  # 5000 / 10000
        assert trade.fee == Decimal("5")

    def test_sell_order_flow(self):
        """Test sell order parsing flow."""
        log = {
            "transactionHash": "0x" + "ef" * 32,
            "blockNumber": "0x1000",
            "topics": [
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                "0x" + "22" * 32,
                "0x000000000000000000000000" + "cc" * 20,
                "0x000000000000000000000000" + "dd" * 20,
            ],
            "data": self._encode_order_data(
                maker_asset_id=9876543210,  # Outcome token (selling)
                taker_asset_id=0,  # USDC
                maker_amount=2000_000_000,  # 2000 tokens
                taker_amount=1400_000_000,  # $1400 USDC
                fee=1_400_000,  # $1.40 fee
            ),
        }

        trade = ParsedTrade.from_log_event(log)

        assert trade is not None
        assert trade.side == "SELL"
        assert trade.size_usd == Decimal("1400")
        assert trade.price == Decimal("0.7")  # 1400 / 2000
        assert trade.maker_asset_id == "9876543210"

    def _encode_order_data(
        self,
        maker_asset_id: int,
        taker_asset_id: int,
        maker_amount: int,
        taker_amount: int,
        fee: int,
    ) -> str:
        """Encode order data as hex string."""
        return "0x" + "".join(
            f"{v:064x}"
            for v in [maker_asset_id, taker_asset_id, maker_amount, taker_amount, fee]
        )


class TestSubscriberProcessingFlow:
    """Test the subscriber's event processing pipeline."""

    @pytest.fixture
    def subscriber(self):
        """Create subscriber with market mapping disabled for unit testing."""
        return PolygonEventSubscriber(
            wss_url="wss://test.example.com",
            min_trade_size_usd=Decimal("500"),
            enable_market_mapping=False,
        )

    @pytest.mark.asyncio
    async def test_process_log_filters_by_topic(self, subscriber):
        """Test that non-OrderFilled events are filtered out."""
        # Event with wrong topic
        log = {
            "topics": [
                "0x1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef",
                "0x" + "11" * 32,
                "0x000000000000000000000000" + "aa" * 20,
                "0x000000000000000000000000" + "bb" * 20,
            ],
            "data": "0x" + "00" * 160,
        }

        trades_received = []

        async def on_trade(trade):
            trades_received.append(trade)

        subscriber._on_trade = on_trade
        await subscriber._process_log_event(log)

        # Should not produce any trades
        assert len(trades_received) == 0
        assert subscriber.trades_parsed == 0

    @pytest.mark.asyncio
    async def test_process_log_filters_by_size(self, subscriber):
        """Test that small trades are filtered out."""
        # Trade below minimum size ($400 < $500)
        log = {
            "transactionHash": "0x" + "ff" * 32,
            "blockNumber": "0x100",
            "topics": [
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                "0x" + "11" * 32,
                "0x000000000000000000000000" + "aa" * 20,
                "0x000000000000000000000000" + "bb" * 20,
            ],
            "data": "0x" + "".join(
                f"{v:064x}"
                for v in [0, 123456, 400_000_000, 800_000_000, 400_000]  # $400
            ),
        }

        trades_received = []

        async def on_trade(trade):
            trades_received.append(trade)

        subscriber._on_trade = on_trade
        await subscriber._process_log_event(log)

        # Should be filtered
        assert len(trades_received) == 0
        assert subscriber.trades_filtered == 1
        assert subscriber.trades_parsed == 0

    @pytest.mark.asyncio
    async def test_process_log_passes_large_trades(self, subscriber):
        """Test that large trades pass through to callback."""
        # Trade above minimum size ($1000 > $500)
        log = {
            "transactionHash": "0x" + "ff" * 32,
            "blockNumber": "0x100",
            "topics": [
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                "0x" + "11" * 32,
                "0x000000000000000000000000" + "aa" * 20,
                "0x000000000000000000000000" + "bb" * 20,
            ],
            "data": "0x" + "".join(
                f"{v:064x}"
                for v in [0, 123456, 1000_000_000, 2000_000_000, 1_000_000]  # $1000
            ),
        }

        trades_received = []

        async def on_trade(trade):
            trades_received.append(trade)

        subscriber._on_trade = on_trade
        await subscriber._process_log_event(log)

        # Should pass through
        assert len(trades_received) == 1
        assert subscriber.trades_parsed == 1
        assert trades_received[0].size_usd == Decimal("1000")


class TestMarketMappingIntegration:
    """Test token-to-market mapping integration."""

    @pytest.mark.asyncio
    async def test_market_mapping_with_mock_mapper(self):
        """Test market mapping using mocked IdentifierMapper."""
        subscriber = PolygonEventSubscriber(
            wss_url="wss://test.example.com",
            min_trade_size_usd=Decimal("500"),
            enable_market_mapping=True,
        )

        # Mock the identifier mapper
        mock_mapper = MagicMock()
        mock_mapper.find_market_by_token.return_value = {
            "market_id": "will-btc-hit-100k",
            "condition_id": "0xabc123",
            "token_ids": ["123456789"],
        }
        subscriber._identifier_mapper = mock_mapper

        # Create a trade
        trade = ParsedTrade(
            transaction_hash="0x" + "ff" * 32,
            block_number=100,
            timestamp=datetime.now(tz=timezone.utc),
            order_hash="0x" + "11" * 32,
            maker="0x" + "aa" * 20,
            taker="0x" + "bb" * 20,
            maker_asset_id="0",
            taker_asset_id="123456789",
            maker_amount=Decimal("1000"),
            taker_amount=Decimal("2000"),
            fee=Decimal("1"),
            side="BUY",
            size_usd=Decimal("1000"),
            price=Decimal("0.5"),
        )

        # Map the trade
        await subscriber._map_trade_to_market(trade)

        # Verify mapping was called and result applied
        mock_mapper.find_market_by_token.assert_called_once_with("123456789")
        assert trade.market_id == "will-btc-hit-100k"
        assert subscriber.trades_mapped == 1


class TestNewTraderDetectorIntegration:
    """Test integration between event subscriber and NewTraderDetector."""

    @pytest.mark.asyncio
    async def test_detector_receives_parsed_trades(self):
        """Test that NewTraderDetector can process trades from event subscriber."""
        from polytrader.analytics.new_trader_detector import DetectedTrade

        # Simulate parsed trade from event subscriber
        parsed_trade = ParsedTrade(
            transaction_hash="0x" + "ff" * 32,
            block_number=100,
            timestamp=datetime.now(tz=timezone.utc),
            order_hash="0x" + "11" * 32,
            maker="0x" + "aa" * 20,
            taker="0x" + "bb" * 20,
            maker_asset_id="0",
            taker_asset_id="123456",
            maker_amount=Decimal("5000"),
            taker_amount=Decimal("10000"),
            fee=Decimal("5"),
            side="BUY",
            size_usd=Decimal("5000"),
            price=Decimal("0.5"),
            market_id="test-market-123",
        )

        # Convert to DetectedTrade format used by NewTraderDetector
        detected_trade = DetectedTrade(
            tx_hash=parsed_trade.transaction_hash,
            trader_address=parsed_trade.maker,  # For BUY, maker is the buyer
            market_id=parsed_trade.market_id or "unknown",
            outcome_id=parsed_trade.taker_asset_id,
            side=parsed_trade.side.lower(),
            size_usd=parsed_trade.size_usd,
            price=float(parsed_trade.price),
            timestamp=parsed_trade.timestamp,
            is_maker=True,
            counterparty=parsed_trade.taker,
            block_number=parsed_trade.block_number,
        )

        # Verify conversion
        assert detected_trade.tx_hash == parsed_trade.transaction_hash
        assert detected_trade.trader_address == parsed_trade.maker
        assert detected_trade.size_usd == Decimal("5000")
        assert detected_trade.side == "buy"
        assert detected_trade.market_id == "test-market-123"


class TestEndToEndFlow:
    """End-to-end tests simulating the full pipeline."""

    @pytest.mark.asyncio
    async def test_websocket_message_to_trade_detection(self):
        """Test full flow from WebSocket message to trade detection."""
        subscriber = PolygonEventSubscriber(
            wss_url="wss://test.example.com",
            min_trade_size_usd=Decimal("500"),
            enable_market_mapping=False,
        )

        # Simulate raw WebSocket message
        import json

        ws_message = json.dumps({
            "jsonrpc": "2.0",
            "method": "eth_subscription",
            "params": {
                "subscription": "0x1234",
                "result": {
                    "address": "0xC5d563A36AE78145C45a50134d48A1215220f80a",
                    "transactionHash": "0x" + "ab" * 32,
                    "blockNumber": "0x1234567",
                    "topics": [
                        "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                        "0x" + "11" * 32,
                        "0x000000000000000000000000" + "aa" * 20,
                        "0x000000000000000000000000" + "bb" * 20,
                    ],
                    "data": "0x" + "".join(
                        f"{v:064x}"
                        for v in [0, 999999, 10000_000_000, 20000_000_000, 10_000_000]
                    ),
                },
            },
        })

        trades_received = []

        async def on_trade(trade):
            trades_received.append(trade)

        subscriber._on_trade = on_trade

        # Process the message
        await subscriber._handle_message(ws_message)

        # Verify trade was detected
        assert len(trades_received) == 1
        assert subscriber.events_received == 1
        assert subscriber.trades_parsed == 1

        trade = trades_received[0]
        assert trade.size_usd == Decimal("10000")
        assert trade.side == "BUY"
        assert trade.price == Decimal("0.5")


class TestRealWorldScenarios:
    """Test real-world scenarios and edge cases."""

    def test_very_large_token_id(self):
        """Test handling of very large token IDs (256-bit)."""
        # Token IDs on Polygon can be very large numbers
        large_token_id = 2**200  # Very large number

        log = {
            "transactionHash": "0x" + "ff" * 32,
            "blockNumber": "0x100",
            "topics": [
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                "0x" + "11" * 32,
                "0x000000000000000000000000" + "aa" * 20,
                "0x000000000000000000000000" + "bb" * 20,
            ],
            "data": "0x" + "".join([
                f"{large_token_id:064x}",  # maker asset (large token)
                f"{0:064x}",  # taker asset (USDC)
                f"{1000_000_000:064x}",  # maker amount
                f"{500_000_000:064x}",  # taker amount
                f"{500_000:064x}",  # fee
            ]),
        }

        trade = ParsedTrade.from_log_event(log)

        assert trade is not None
        assert trade.maker_asset_id == str(large_token_id)
        assert trade.side == "SELL"

    def test_zero_fee_trade(self):
        """Test handling of trades with zero fee."""
        log = {
            "transactionHash": "0x" + "ff" * 32,
            "blockNumber": "0x100",
            "topics": [
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                "0x" + "11" * 32,
                "0x000000000000000000000000" + "aa" * 20,
                "0x000000000000000000000000" + "bb" * 20,
            ],
            "data": "0x" + "".join(
                f"{v:064x}"
                for v in [0, 123456, 1000_000_000, 2000_000_000, 0]  # Zero fee
            ),
        }

        trade = ParsedTrade.from_log_event(log)

        assert trade is not None
        assert trade.fee == Decimal("0")

    def test_high_precision_price(self):
        """Test handling of trades with high precision price."""
        # Trade at unusual price point
        log = {
            "transactionHash": "0x" + "ff" * 32,
            "blockNumber": "0x100",
            "topics": [
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                "0x" + "11" * 32,
                "0x000000000000000000000000" + "aa" * 20,
                "0x000000000000000000000000" + "bb" * 20,
            ],
            "data": "0x" + "".join(
                f"{v:064x}"
                for v in [0, 123456, 333_333_333, 1000_000_000, 333_333]  # ~0.333 price
            ),
        }

        trade = ParsedTrade.from_log_event(log)

        assert trade is not None
        # Price should be approximately 0.333
        assert abs(float(trade.price) - 0.333333) < 0.001


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
