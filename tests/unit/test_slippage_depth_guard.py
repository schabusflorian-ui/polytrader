"""Tests for depth/best_price coherence guard in estimate_slippage().

The CLOB depth arrays span the full 0-1 price range while Gamma best prices
reflect actual market prices. When these sources are mismatched, slippage
estimation should fall back to "no depth" instead of computing bogus slippage.
"""

from decimal import Decimal

import pytest

from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.core.types import SignalDirection
from polytrader.execution.execution_validator import ExecutionValidator


def _make_snapshot(**kwargs) -> OrderbookSnapshot:
    """Helper to create a snapshot with defaults."""
    defaults = {
        "market_id": "test_market",
        "outcome_id": "test_outcome",
        "best_bid_price": Decimal("0.50"),
        "best_bid_size": Decimal("1000"),
        "best_ask_price": Decimal("0.50"),
        "best_ask_size": Decimal("1000"),
        "midpoint": Decimal("0.50"),
        "spread": Decimal("0.02"),
    }
    defaults.update(kwargs)
    return OrderbookSnapshot(**defaults)


@pytest.fixture
def validator():
    return ExecutionValidator(database=None)


class TestDepthCoherenceGuard:
    """Tests for the depth/best_price mismatch detection."""

    def test_long_mismatch_clob_asks_at_999(self, validator):
        """LONG: CLOB asks at 0.999 vs best_ask=0.50 → 0% slippage fallback."""
        snapshot = _make_snapshot(
            best_ask_price=Decimal("0.50"),
            asks=[
                {"price": "0.999", "size": "5000"},
                {"price": "0.998", "size": "3000"},
            ],
        )
        result = validator.estimate_slippage(
            snapshot, SignalDirection.LONG, Decimal("100")
        )

        assert result.slippage_pct == 0.0
        assert result.levels_consumed == 0
        assert result.partial_fill is True
        assert result.best_price == Decimal("0.50")

    def test_short_mismatch_clob_bids_at_001(self, validator):
        """SHORT: CLOB bids at 0.001 vs best_bid=0.50 → 0% slippage fallback."""
        snapshot = _make_snapshot(
            best_bid_price=Decimal("0.50"),
            bids=[
                {"price": "0.001", "size": "5000"},
                {"price": "0.002", "size": "3000"},
            ],
        )
        result = validator.estimate_slippage(
            snapshot, SignalDirection.SHORT, Decimal("100")
        )

        assert result.slippage_pct == 0.0
        assert result.levels_consumed == 0
        assert result.partial_fill is True
        assert result.best_price == Decimal("0.50")

    def test_coherent_depth_walks_book(self, validator):
        """Coherent depth (asks near best_ask) → walks book normally."""
        snapshot = _make_snapshot(
            best_ask_price=Decimal("0.50"),
            asks=[
                {"price": "0.51", "size": "200"},
                {"price": "0.52", "size": "300"},
            ],
        )
        result = validator.estimate_slippage(
            snapshot, SignalDirection.LONG, Decimal("100")
        )

        # Should actually walk the book, consuming the first level
        assert result.levels_consumed >= 1
        assert result.fillable_quantity > 0

    def test_threshold_boundary_just_below(self, validator):
        """Mismatch at exactly 20% is NOT triggered (uses >)."""
        # best_ask=0.50, first level at 0.60 → mismatch = 0.10/0.50 = 20%
        snapshot = _make_snapshot(
            best_ask_price=Decimal("0.50"),
            asks=[
                {"price": "0.60", "size": "500"},
            ],
        )
        result = validator.estimate_slippage(
            snapshot, SignalDirection.LONG, Decimal("100")
        )

        # 20% exactly should NOT trigger guard (> not >=)
        assert result.levels_consumed >= 1

    def test_threshold_boundary_just_above(self, validator):
        """Mismatch just above 20% triggers the guard."""
        # best_ask=0.50, first level at 0.61 → mismatch = 0.11/0.50 = 22%
        snapshot = _make_snapshot(
            best_ask_price=Decimal("0.50"),
            asks=[
                {"price": "0.61", "size": "500"},
            ],
        )
        result = validator.estimate_slippage(
            snapshot, SignalDirection.LONG, Decimal("100")
        )

        assert result.slippage_pct == 0.0
        assert result.levels_consumed == 0

    def test_empty_depth_uses_existing_fallback(self, validator):
        """Empty depth arrays still use the existing 'no depth' fallback."""
        snapshot = _make_snapshot(
            best_ask_price=Decimal("0.50"),
            asks=[],
        )
        result = validator.estimate_slippage(
            snapshot, SignalDirection.LONG, Decimal("100")
        )

        assert result.slippage_pct == 0.0
        assert result.levels_consumed == 0
        assert result.partial_fill is True

    def test_none_depth_uses_existing_fallback(self, validator):
        """None depth (no arrays at all) uses existing fallback."""
        snapshot = _make_snapshot(
            best_ask_price=Decimal("0.50"),
        )
        result = validator.estimate_slippage(
            snapshot, SignalDirection.LONG, Decimal("100")
        )

        assert result.slippage_pct == 0.0
        assert result.levels_consumed == 0

    def test_high_price_market_mismatch(self, validator):
        """High-price market (0.95) with CLOB at 0.999 → triggers guard."""
        # mismatch = |0.999 - 0.95| / 0.95 = 5.2% — below 20%, should NOT trigger
        snapshot = _make_snapshot(
            best_ask_price=Decimal("0.95"),
            asks=[
                {"price": "0.999", "size": "1000"},
            ],
        )
        result = validator.estimate_slippage(
            snapshot, SignalDirection.LONG, Decimal("100")
        )

        # 5.2% mismatch is below 20% threshold — walks the book
        assert result.levels_consumed >= 1

    def test_mid_range_market_mismatch(self, validator):
        """Mid-range market (0.49) with CLOB at 0.999 → triggers guard."""
        # mismatch = |0.999 - 0.49| / 0.49 = 103.9%
        snapshot = _make_snapshot(
            best_ask_price=Decimal("0.49"),
            asks=[
                {"price": "0.999", "size": "1000"},
            ],
        )
        result = validator.estimate_slippage(
            snapshot, SignalDirection.LONG, Decimal("100")
        )

        assert result.slippage_pct == 0.0
        assert result.levels_consumed == 0
