"""Unit tests for Polygon event subscriber ABI decoding."""

import pytest
from decimal import Decimal
from datetime import datetime, timezone

from polytrader.data.polygon.event_subscriber import (
    ParsedTrade,
    PolygonEventSubscriber,
    ORDER_FILLED_EVENT_SIGNATURE,
)


class TestParsedTradeFromLogEvent:
    """Test ParsedTrade.from_log_event() ABI decoding."""

    def test_parse_buy_order(self):
        """Test parsing a BUY order (maker gives USDC, receives tokens)."""
        # Sample OrderFilled event log
        # Maker is buying 1000 outcome tokens at $0.65 each = $650 USDC
        log = {
            "transactionHash": "0xabcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890",
            "blockNumber": "0x1234567",
            "topics": [
                # topics[0]: event signature (will be validated by subscriber)
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                # topics[1]: orderHash
                "0x1111111111111111111111111111111111111111111111111111111111111111",
                # topics[2]: maker (padded address)
                "0x000000000000000000000000aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                # topics[3]: taker (padded address)
                "0x000000000000000000000000bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            ],
            "data": (
                "0x"
                # makerAssetId = 0 (USDC - maker gives USDC)
                + "0000000000000000000000000000000000000000000000000000000000000000"
                # takerAssetId = 12345... (outcome token - maker receives tokens)
                + "000000000000000000000000000000000000000000000000000000000001e240"  # 123456
                # makerAmountFilled = 650_000_000 (650 USDC in 6 decimals)
                + "0000000000000000000000000000000000000000000000000000000026be3680"  # 650_000_000
                # takerAmountFilled = 1000_000_000 (1000 tokens in 6 decimals)
                + "000000000000000000000000000000000000000000000000000000003b9aca00"  # 1_000_000_000
                # fee = 1_000_000 (1 USDC fee)
                + "00000000000000000000000000000000000000000000000000000000000f4240"  # 1_000_000
            ),
        }

        trade = ParsedTrade.from_log_event(log)

        assert trade is not None
        assert trade.maker == "0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        assert trade.taker == "0xbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
        assert trade.maker_asset_id == "0"  # USDC
        assert trade.taker_asset_id == "123456"  # Outcome token
        assert trade.maker_amount == Decimal("650")
        assert trade.taker_amount == Decimal("1000")
        assert trade.fee == Decimal("1")
        assert trade.side == "BUY"  # Maker is buying (gives USDC)
        assert trade.size_usd == Decimal("650")  # Amount of USDC
        assert trade.price == Decimal("0.65")  # 650 / 1000
        assert trade.block_number == 0x1234567

    def test_parse_sell_order(self):
        """Test parsing a SELL order (maker gives tokens, receives USDC)."""
        # Maker is selling 1000 outcome tokens at $0.70 each = $700 USDC
        # Note: 789012 in hex = 0xc0a14
        log = {
            "transactionHash": "0x1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef",
            "blockNumber": "0xabcdef",
            "topics": [
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                "0x2222222222222222222222222222222222222222222222222222222222222222",
                "0x000000000000000000000000cccccccccccccccccccccccccccccccccccccccc",
                "0x000000000000000000000000dddddddddddddddddddddddddddddddddddddddd",
            ],
            "data": (
                "0x"
                # makerAssetId = 789012 = 0x000c0a14 (outcome token - maker gives tokens)
                + "00000000000000000000000000000000000000000000000000000000000c0a14"
                # takerAssetId = 0 (USDC - maker receives USDC)
                + "0000000000000000000000000000000000000000000000000000000000000000"
                # makerAmountFilled = 1000_000_000 (1000 tokens)
                + "000000000000000000000000000000000000000000000000000000003b9aca00"
                # takerAmountFilled = 700_000_000 (700 USDC)
                + "0000000000000000000000000000000000000000000000000000000029b92700"
                # fee = 500_000 (0.5 USDC fee)
                + "000000000000000000000000000000000000000000000000000000000007a120"
            ),
        }

        trade = ParsedTrade.from_log_event(log)

        assert trade is not None
        assert trade.maker == "0xcccccccccccccccccccccccccccccccccccccccc"
        assert trade.taker == "0xdddddddddddddddddddddddddddddddddddddddd"
        assert trade.maker_asset_id == "789012"  # Outcome token
        assert trade.taker_asset_id == "0"  # USDC
        assert trade.maker_amount == Decimal("1000")
        assert trade.taker_amount == Decimal("700")
        assert trade.fee == Decimal("0.5")
        assert trade.side == "SELL"  # Maker is selling (gives tokens)
        assert trade.size_usd == Decimal("700")  # Amount of USDC received
        assert trade.price == Decimal("0.7")  # 700 / 1000

    def test_insufficient_topics(self):
        """Test that parsing fails gracefully with insufficient topics."""
        log = {
            "topics": ["0x123", "0x456"],  # Only 2 topics, need 4
            "data": "0x",
        }

        trade = ParsedTrade.from_log_event(log)
        assert trade is None

    def test_insufficient_data_length(self):
        """Test that parsing fails gracefully with insufficient data."""
        log = {
            "topics": [
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                "0x1111111111111111111111111111111111111111111111111111111111111111",
                "0x000000000000000000000000aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                "0x000000000000000000000000bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            ],
            "data": "0x1234",  # Too short - need 320 hex chars
        }

        trade = ParsedTrade.from_log_event(log)
        assert trade is None

    def test_large_trade_values(self):
        """Test parsing a large trade (whale-sized)."""
        # $50,000 trade at 0.55 price
        log = {
            "transactionHash": "0x" + "ff" * 32,
            "blockNumber": "0x100",
            "topics": [
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                "0x" + "aa" * 32,
                "0x" + "00" * 12 + "11" * 20,
                "0x" + "00" * 12 + "22" * 20,
            ],
            "data": (
                "0x"
                # makerAssetId = 0 (USDC)
                + "00" * 32
                # takerAssetId = 999999
                + "00000000000000000000000000000000000000000000000000000000000f423f"
                # makerAmountFilled = 50_000_000_000 ($50,000 in 6 decimals)
                + "0000000000000000000000000000000000000000000000000000000ba43b7400"
                # takerAmountFilled = ~90909 tokens (50000/0.55)
                + "0000000000000000000000000000000000000000000000000000001532f74200"
                # fee = 50_000_000 ($50 fee)
                + "0000000000000000000000000000000000000000000000000000000002faf080"
            ),
        }

        trade = ParsedTrade.from_log_event(log)

        assert trade is not None
        assert trade.size_usd == Decimal("50000")
        assert trade.side == "BUY"
        # Price should be approximately 0.55
        assert float(trade.price) == pytest.approx(0.55, rel=0.01)


class TestPolygonEventSubscriber:
    """Test PolygonEventSubscriber class."""

    def test_compute_event_topic(self):
        """Test that event topic is computed correctly."""
        # Reset class variable
        PolygonEventSubscriber.ORDER_FILLED_TOPIC = None

        topic = PolygonEventSubscriber._compute_event_topic()

        assert topic is not None
        assert topic.startswith("0x")
        assert len(topic) == 66  # 0x + 64 hex chars

    def test_init_defaults(self):
        """Test default initialization."""
        subscriber = PolygonEventSubscriber(
            wss_url="wss://test.example.com",
            enable_market_mapping=False,  # Disable to avoid DB connection
        )

        assert subscriber.min_trade_size_usd == Decimal("500")
        assert subscriber.initial_reconnect_delay == 1.0  # Exponential backoff starts at 1s
        assert subscriber.max_reconnect_attempts == 10
        assert subscriber.events_received == 0
        assert subscriber.trades_parsed == 0

    def test_get_stats(self):
        """Test get_stats returns correct structure."""
        subscriber = PolygonEventSubscriber(
            wss_url="wss://test.example.com",
            enable_market_mapping=False,
        )

        stats = subscriber.get_stats()

        assert "running" in stats
        assert "events_received" in stats
        assert "trades_parsed" in stats
        assert "trades_mapped" in stats
        assert "trades_filtered" in stats
        assert "errors" in stats
        assert "min_trade_size_usd" in stats
        assert stats["min_trade_size_usd"] == 500.0


class TestEventSignature:
    """Test event signature constant."""

    def test_event_signature_format(self):
        """Test that event signature has correct format."""
        assert ORDER_FILLED_EVENT_SIGNATURE == (
            "OrderFilled(bytes32,address,address,uint256,uint256,uint256,uint256,uint256)"
        )


class TestBackwardCompatibility:
    """Test backward-compatible aliases for NewTraderDetector integration."""

    def test_tx_hash_alias(self):
        """Test tx_hash property alias."""
        log = {
            "transactionHash": "0x" + "ab" * 32,
            "blockNumber": "0x100",
            "topics": [
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                "0x" + "11" * 32,
                "0x000000000000000000000000" + "aa" * 20,
                "0x000000000000000000000000" + "bb" * 20,
            ],
            "data": "0x" + "".join(f"{v:064x}" for v in [0, 123456, 1000_000_000, 2000_000_000, 1_000_000]),
        }
        trade = ParsedTrade.from_log_event(log)

        assert trade is not None
        assert trade.tx_hash == trade.transaction_hash
        assert trade.tx_hash == "0x" + "ab" * 32

    def test_usd_value_alias(self):
        """Test usd_value property alias."""
        log = {
            "transactionHash": "0x" + "ff" * 32,
            "blockNumber": "0x100",
            "topics": [
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                "0x" + "11" * 32,
                "0x000000000000000000000000" + "aa" * 20,
                "0x000000000000000000000000" + "bb" * 20,
            ],
            "data": "0x" + "".join(f"{v:064x}" for v in [0, 123456, 5000_000_000, 10000_000_000, 5_000_000]),
        }
        trade = ParsedTrade.from_log_event(log)

        assert trade is not None
        assert trade.usd_value == trade.size_usd
        assert trade.usd_value == Decimal("5000")

    def test_is_maker_giving_usdc_buy(self):
        """Test is_maker_giving_usdc for BUY order."""
        log = {
            "transactionHash": "0x" + "ff" * 32,
            "blockNumber": "0x100",
            "topics": [
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                "0x" + "11" * 32,
                "0x000000000000000000000000" + "aa" * 20,
                "0x000000000000000000000000" + "bb" * 20,
            ],
            "data": "0x" + "".join(f"{v:064x}" for v in [0, 123456, 1000_000_000, 2000_000_000, 1_000_000]),
        }
        trade = ParsedTrade.from_log_event(log)

        assert trade is not None
        assert trade.is_maker_giving_usdc() is True
        assert trade.is_taker_giving_usdc() is False
        assert trade.side == "BUY"

    def test_is_taker_giving_usdc_sell(self):
        """Test is_taker_giving_usdc for SELL order."""
        log = {
            "transactionHash": "0x" + "ff" * 32,
            "blockNumber": "0x100",
            "topics": [
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                "0x" + "11" * 32,
                "0x000000000000000000000000" + "aa" * 20,
                "0x000000000000000000000000" + "bb" * 20,
            ],
            "data": "0x" + "".join(f"{v:064x}" for v in [789012, 0, 2000_000_000, 1400_000_000, 1_400_000]),
        }
        trade = ParsedTrade.from_log_event(log)

        assert trade is not None
        assert trade.is_maker_giving_usdc() is False
        assert trade.is_taker_giving_usdc() is True
        assert trade.side == "SELL"

    def test_get_outcome_token_id(self):
        """Test get_outcome_token_id returns correct token."""
        # BUY: maker gives USDC (0), taker gives tokens
        log_buy = {
            "transactionHash": "0x" + "ff" * 32,
            "blockNumber": "0x100",
            "topics": [
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                "0x" + "11" * 32,
                "0x000000000000000000000000" + "aa" * 20,
                "0x000000000000000000000000" + "bb" * 20,
            ],
            "data": "0x" + "".join(f"{v:064x}" for v in [0, 999888777, 1000_000_000, 2000_000_000, 1_000_000]),
        }
        trade_buy = ParsedTrade.from_log_event(log_buy)
        assert trade_buy.get_outcome_token_id() == "999888777"

        # SELL: maker gives tokens, taker gives USDC (0)
        log_sell = {
            "transactionHash": "0x" + "ff" * 32,
            "blockNumber": "0x100",
            "topics": [
                "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6",
                "0x" + "11" * 32,
                "0x000000000000000000000000" + "aa" * 20,
                "0x000000000000000000000000" + "bb" * 20,
            ],
            "data": "0x" + "".join(f"{v:064x}" for v in [123456789, 0, 2000_000_000, 1400_000_000, 1_400_000]),
        }
        trade_sell = ParsedTrade.from_log_event(log_sell)
        assert trade_sell.get_outcome_token_id() == "123456789"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
