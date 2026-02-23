"""
Tests for Polymarket domain models (Market, Outcome, etc.).
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError as PydanticValidationError

from polytrader.core.exceptions import ValidationError as PolytraderValidationError
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType


class TestMarketIdValidator:
    """Market.id must not be a condition_id (0x...)."""

    def test_rejects_hex_id(self) -> None:
        """Market(id="0x...") raises ValidationError."""
        with pytest.raises((PolytraderValidationError, PydanticValidationError)) as exc_info:
            Market(
                id="0xabc",
                question="Test?",
                status=MarketStatus.OPEN,
                market_type=MarketType.BINARY,
            )
        assert "0x" in str(exc_info.value).lower() or "condition_id" in str(exc_info.value).lower()

    def test_rejects_long_hex_id(self) -> None:
        """Market(id="0xd21014...") raises."""
        with pytest.raises((PolytraderValidationError, PydanticValidationError)):
            Market(
                id="0xd2101444fd198889a3dc8b1009fe38e334b03d51a79520240e09bbafbe513136",
                question="Test?",
                status=MarketStatus.OPEN,
                market_type=MarketType.BINARY,
            )

    def test_accepts_numeric_id(self) -> None:
        """Market(id="1129962") is valid."""
        m = Market(
            id="1129962",
            question="Test?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
        )
        assert m.id == "1129962"

    def test_accepts_alphanumeric_id(self) -> None:
        """Market(id="market_1") is valid."""
        m = Market(
            id="market_1",
            question="Test?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
        )
        assert m.id == "market_1"
