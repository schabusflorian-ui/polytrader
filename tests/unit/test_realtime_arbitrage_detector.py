"""
Unit tests for RealtimeArbitrageDetector.

Tests real-time statistical arbitrage detection via WebSocket price updates.
"""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from polytrader.core.types import SignalDirection
from polytrader.signals.polymarket.realtime_arbitrage_detector import (
    ArbitrageOpportunity,
    MarketPriceState,
    RealtimeArbitrageDetector,
)


class TestRealtimeArbitrageDetector:
    """Tests for RealtimeArbitrageDetector."""

    @pytest.fixture
    def mock_database(self):
        """Create mock database."""
        db = MagicMock()
        session = MagicMock()
        db.session.return_value.__enter__ = MagicMock(return_value=session)
        db.session.return_value.__exit__ = MagicMock(return_value=False)
        return db

    @pytest.fixture
    def detector(self, mock_database):
        """Create detector instance."""
        return RealtimeArbitrageDetector(
            database=mock_database,
            min_deviation=Decimal("0.003"),  # 0.3%
            min_outcomes=2,
            cooldown_seconds=5.0,
        )

    @pytest.mark.asyncio
    async def test_no_opportunity_when_prices_sum_to_one(self, detector):
        """Test no opportunity detected when prices sum to 1.0."""
        # Pre-populate market state
        detector._market_states["market_1"] = MarketPriceState(
            market_id="market_1",
            outcome_count=2,
            outcome_prices={
                "outcome_yes": Decimal("0.5"),
            },
        )

        # Send price update that makes sum = 1.0
        result = await detector.on_price_update({
            "market": "market_1",
            "outcome_id": "outcome_no",
            "price": 0.5,
        })

        assert result is None
        assert detector._opportunities_detected == 0

    @pytest.mark.asyncio
    async def test_invalid_price_returns_none(self, detector):
        """Invalid price format logs and returns None without updating state."""
        result = await detector.on_price_update({
            "market": "market_1",
            "outcome_id": "outcome_yes",
            "price": "not_a_number",
        })
        assert result is None
        assert "market_1" not in detector._market_states

    @pytest.mark.asyncio
    async def test_opportunity_detected_when_underpriced(self, detector):
        """Test opportunity detected when market is underpriced (sum < 0.997)."""
        # Pre-populate market state
        detector._market_states["market_1"] = MarketPriceState(
            market_id="market_1",
            outcome_count=2,
            outcome_prices={
                "outcome_yes": Decimal("0.45"),
            },
        )

        # Send price update that makes sum = 0.90 (10% underpriced)
        result = await detector.on_price_update({
            "market": "market_1",
            "outcome_id": "outcome_no",
            "price": 0.45,
        })

        assert result is not None
        assert isinstance(result, ArbitrageOpportunity)
        assert result.direction == SignalDirection.LONG
        assert result.deviation == Decimal("0.10")
        assert detector._opportunities_detected == 1

    @pytest.mark.asyncio
    async def test_opportunity_detected_when_overpriced(self, detector):
        """Test opportunity detected when market is overpriced (sum > 1.003)."""
        # Pre-populate market state
        detector._market_states["market_1"] = MarketPriceState(
            market_id="market_1",
            outcome_count=2,
            outcome_prices={
                "outcome_yes": Decimal("0.55"),
            },
        )

        # Send price update that makes sum = 1.10 (10% overpriced)
        result = await detector.on_price_update({
            "market": "market_1",
            "outcome_id": "outcome_no",
            "price": 0.55,
        })

        assert result is not None
        assert isinstance(result, ArbitrageOpportunity)
        assert result.direction == SignalDirection.SHORT
        assert result.deviation == Decimal("0.10")

    @pytest.mark.asyncio
    async def test_cooldown_prevents_duplicate_signals(self, detector):
        """Test cooldown prevents duplicate signals for same market."""
        # Pre-populate market state with deviation
        detector._market_states["market_1"] = MarketPriceState(
            market_id="market_1",
            outcome_count=2,
            outcome_prices={
                "outcome_yes": Decimal("0.45"),
                "outcome_no": Decimal("0.45"),
            },
        )

        # First signal should succeed
        result1 = await detector.on_price_update({
            "market": "market_1",
            "outcome_id": "outcome_yes",
            "price": 0.44,  # Makes deviation larger
        })
        assert result1 is not None

        # Second signal within cooldown should be blocked
        result2 = await detector.on_price_update({
            "market": "market_1",
            "outcome_id": "outcome_no",
            "price": 0.44,
        })
        assert result2 is None  # Blocked by cooldown

    @pytest.mark.asyncio
    async def test_callback_invoked_on_opportunity(self, detector):
        """Test callback is invoked when opportunity detected."""
        callback = AsyncMock()
        detector.on_opportunity = callback

        # Pre-populate market state with deviation
        detector._market_states["market_1"] = MarketPriceState(
            market_id="market_1",
            outcome_count=2,
            outcome_prices={
                "outcome_yes": Decimal("0.40"),
            },
        )

        await detector.on_price_update({
            "market": "market_1",
            "outcome_id": "outcome_no",
            "price": 0.50,
        })

        callback.assert_called_once()
        call_arg = callback.call_args[0][0]
        assert isinstance(call_arg, ArbitrageOpportunity)

    @pytest.mark.asyncio
    async def test_ignores_incomplete_price_data(self, detector):
        """Test ignores updates with missing fields."""
        result = await detector.on_price_update({
            "market": "market_1",
            # Missing outcome_id and price
        })
        assert result is None

        result = await detector.on_price_update({
            "market": "market_1",
            "outcome_id": "outcome_1",
            # Missing price
        })
        assert result is None

    @pytest.mark.asyncio
    async def test_handles_invalid_price_format(self, detector):
        """Test handles invalid price format gracefully."""
        detector._market_states["market_1"] = MarketPriceState(
            market_id="market_1",
            outcome_count=2,
        )

        result = await detector.on_price_update({
            "market": "market_1",
            "outcome_id": "outcome_1",
            "price": "invalid",
        })
        assert result is None

    @pytest.mark.asyncio
    async def test_waits_for_all_outcomes(self, detector):
        """Test waits for all outcomes before checking arbitrage."""
        # Pre-populate with 3 outcomes expected
        detector._market_states["market_1"] = MarketPriceState(
            market_id="market_1",
            outcome_count=3,
            outcome_prices={
                "outcome_a": Decimal("0.30"),
            },
        )

        # Only 2 outcomes received - should not trigger
        result = await detector.on_price_update({
            "market": "market_1",
            "outcome_id": "outcome_b",
            "price": 0.30,
        })
        assert result is None  # Still waiting for 3rd outcome

    def test_create_signal_from_opportunity_long(self, detector):
        """Test signal creation for LONG opportunity."""
        opportunity = ArbitrageOpportunity(
            market_id="market_1",
            total_price=Decimal("0.90"),
            deviation=Decimal("0.10"),
            direction=SignalDirection.LONG,
            outcomes={
                "outcome_yes": Decimal("0.50"),
                "outcome_no": Decimal("0.40"),
            },
            detected_at=datetime.now(timezone.utc),
        )

        signal = detector.create_signal_from_opportunity(opportunity)

        assert signal.market_id == "market_1"
        assert signal.direction == SignalDirection.LONG
        assert signal.outcome_id == "outcome_yes"  # Highest price
        assert signal.source == "realtime_statistical_arbitrage"
        assert signal.metadata["detection_type"] == "realtime"

    def test_create_signal_from_opportunity_short(self, detector):
        """Test signal creation for SHORT opportunity."""
        opportunity = ArbitrageOpportunity(
            market_id="market_1",
            total_price=Decimal("1.10"),
            deviation=Decimal("0.10"),
            direction=SignalDirection.SHORT,
            outcomes={
                "outcome_yes": Decimal("0.60"),
                "outcome_no": Decimal("0.50"),
            },
            detected_at=datetime.now(timezone.utc),
        )

        signal = detector.create_signal_from_opportunity(opportunity)

        assert signal.market_id == "market_1"
        assert signal.direction == SignalDirection.SHORT
        assert signal.outcome_id == "outcome_no"  # Lowest price (most overpriced)

    def test_get_stats(self, detector):
        """Test statistics reporting."""
        detector._opportunities_detected = 5
        detector._price_updates_processed = 100
        detector._market_states["m1"] = MarketPriceState(market_id="m1")
        detector._market_states["m2"] = MarketPriceState(market_id="m2")

        stats = detector.get_stats()

        assert stats["opportunities_detected"] == 5
        assert stats["price_updates_processed"] == 100
        assert stats["markets_tracked"] == 2

    def test_clear_state(self, detector):
        """Test state clearing."""
        detector._market_states["m1"] = MarketPriceState(market_id="m1")
        detector._last_signal_time["m1"] = datetime.now(timezone.utc)

        detector.clear_state()

        assert len(detector._market_states) == 0
        assert len(detector._last_signal_time) == 0


class TestArbitrageOpportunity:
    """Tests for ArbitrageOpportunity dataclass."""

    def test_opportunity_creation(self):
        """Test ArbitrageOpportunity creation."""
        opp = ArbitrageOpportunity(
            market_id="market_1",
            total_price=Decimal("0.95"),
            deviation=Decimal("0.05"),
            direction=SignalDirection.LONG,
            outcomes={"yes": Decimal("0.45"), "no": Decimal("0.50")},
            detected_at=datetime.now(timezone.utc),
            urgency="HIGH",
        )

        assert opp.market_id == "market_1"
        assert opp.total_price == Decimal("0.95")
        assert opp.deviation == Decimal("0.05")
        assert opp.urgency == "HIGH"


class TestMarketPriceState:
    """Tests for MarketPriceState dataclass."""

    def test_state_creation(self):
        """Test MarketPriceState creation."""
        state = MarketPriceState(
            market_id="market_1",
            outcome_count=2,
        )

        assert state.market_id == "market_1"
        assert state.outcome_count == 2
        assert len(state.outcome_prices) == 0

    def test_price_tracking(self):
        """Test price tracking in state."""
        state = MarketPriceState(market_id="market_1")
        state.outcome_prices["yes"] = Decimal("0.55")
        state.outcome_prices["no"] = Decimal("0.45")

        total = sum(state.outcome_prices.values())
        assert total == Decimal("1.00")
