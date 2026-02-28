"""
Unit tests for AntiArbitrageFilter.

Tests should_skip_market, is_arbitrage_dominated, and arbitrage persistence.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.signals.polymarket.anti_arbitrage_filter import AntiArbitrageFilter


def _make_market(
    market_id: str = "test-market",
    volume_24h: Decimal = Decimal("10000"),
    category: str | None = "politics",
) -> Market:
    return Market(
        id=market_id,
        slug=f"slug-{market_id}",
        question="Test market?",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        volume_24h=volume_24h,
        liquidity=Decimal("20000"),
        category=category,
    )


def _make_orderbook(best_bid: float, best_ask: float):
    """Orderbook mock with best_bid() and best_ask() as callable methods returning (price, size) tuples."""
    bid_val = Decimal(str(best_bid))
    ask_val = Decimal(str(best_ask))
    size = Decimal("100")  # Mock size
    return SimpleNamespace(
        best_bid=lambda: (bid_val, size),
        best_ask=lambda: (ask_val, size),
        best_bid_price=bid_val,
        best_ask_price=ask_val,
        timestamp=datetime.now(timezone.utc),
    )


class TestAntiArbitrageFilter:
    """Tests for AntiArbitrageFilter."""

    def test_should_skip_market_returns_tuple_bool_str(self):
        """should_skip_market returns (bool, str)."""
        f = AntiArbitrageFilter()
        market = _make_market(volume_24h=Decimal("1000"))  # Low volume, no orderbook
        skip, reason = f.should_skip_market(market)
        assert isinstance(skip, bool)
        assert isinstance(reason, str)
        # One red flag (e.g. none if no orderbook, no high volume) -> should_skip False
        # With no orderbook and volume 1000 we have 0 red flags -> skip False, reason ""
        assert skip is False
        assert reason == ""

    def test_should_skip_market_with_two_red_flags_returns_true(self):
        """When 2+ red flags, should_skip is True and reason is non-empty."""
        f = AntiArbitrageFilter()
        # High volume + tight spread (< 30 bps) = 2 red flags
        market = _make_market(volume_24h=Decimal("600000"))  # > 500k
        # Spread < 30 bps: (ask-bid)/mid*10000 < 30 -> spread 0.0014, mid 0.5 -> 28 bps
        tight_ob = _make_orderbook(0.4993, 0.5007)
        skip, reason = f.should_skip_market(market, orderbook=tight_ob)
        assert skip is True
        assert "Tight spread" in reason or "High volume" in reason

    def test_is_arbitrage_dominated_consistent_with_should_skip(self):
        """is_arbitrage_dominated matches should_skip_market bool."""
        f = AntiArbitrageFilter()
        market_low = _make_market(volume_24h=Decimal("1000"))
        assert f.is_arbitrage_dominated(market_low) is False
        market_high = _make_market(volume_24h=Decimal("600000"))
        tight_ob = _make_orderbook(0.4993, 0.5007)  # < 30 bps
        assert f.is_arbitrage_dominated(market_high, orderbook=tight_ob) is True

    def test_calculate_arbitrage_persistence_short_history_returns_opportunity(self):
        """With < 2 snapshots, persistence returns 60.0 (opportunity)."""
        f = AntiArbitrageFilter()
        result = f.calculate_arbitrage_persistence([])
        assert result == 60.0
        result = f.calculate_arbitrage_persistence([_make_orderbook(0.5, 0.5)])
        assert result == 60.0

    def test_calculate_arbitrage_persistence_tight_arbitrage_returns_low(self):
        """When no deviation > threshold, persistence is low (0.1 = HFT)."""
        f = AntiArbitrageFilter()
        # All snapshots within 2 cents of 1.0
        history = [
            _make_orderbook(0.49, 0.51),
            _make_orderbook(0.50, 0.50),
            _make_orderbook(0.495, 0.505),
        ]
        result = f.calculate_arbitrage_persistence(history)
        assert result <= 1.0  # Fast correction

    def test_detect_cross_market_arbitrage_no_external_returns_false(self):
        """Without external_price, detect_cross_market_arbitrage returns False."""
        f = AntiArbitrageFilter()
        market = _make_market()
        assert f.detect_cross_market_arbitrage(market) is False
        assert f.detect_cross_market_arbitrage(market, external_price=None) is False

    def test_calculate_arbitrage_persistence_for_market_with_history(self):
        """calculate_arbitrage_persistence_for_market with provided history delegates correctly."""
        f = AntiArbitrageFilter()
        market = _make_market()
        history = [
            _make_orderbook(0.49, 0.51),
            _make_orderbook(0.50, 0.50),
        ]
        result = f.calculate_arbitrage_persistence_for_market(
            market, orderbook_history=history
        )
        # With 2 snapshots and tight arbitrage (no deviation > threshold), returns 0.1 (HFT)
        assert result == 0.1
