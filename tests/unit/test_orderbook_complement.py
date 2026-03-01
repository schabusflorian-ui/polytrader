"""Tests for orderbook complement logic for binary No outcomes."""

from decimal import Decimal

import pytest

from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.core.orderbook_utils import complement_orderbook, is_binary_no_outcome


# ── is_binary_no_outcome ──────────────────────────────────────────────


class TestIsBinaryNoOutcome:
    """Tests for is_binary_no_outcome()."""

    def test_binary_no(self):
        assert is_binary_no_outcome("No", "binary") is True

    def test_binary_no_uppercase(self):
        assert is_binary_no_outcome("NO", "binary") is True

    def test_binary_no_lowercase(self):
        assert is_binary_no_outcome("no", "binary") is True

    def test_binary_n_short(self):
        assert is_binary_no_outcome("N", "binary") is True

    def test_binary_no_with_whitespace(self):
        assert is_binary_no_outcome("  No  ", "binary") is True

    def test_binary_yes(self):
        assert is_binary_no_outcome("Yes", "binary") is False

    def test_binary_yes_uppercase(self):
        assert is_binary_no_outcome("YES", "binary") is False

    def test_scalar_no(self):
        assert is_binary_no_outcome("No", "scalar") is False

    def test_multi_no(self):
        assert is_binary_no_outcome("No", "multi") is False

    def test_binary_other_name(self):
        assert is_binary_no_outcome("Trump", "binary") is False

    def test_empty_name(self):
        assert is_binary_no_outcome("", "binary") is False


# ── complement_orderbook ──────────────────────────────────────────────


def _make_snapshot(**kwargs) -> OrderbookSnapshot:
    """Helper to create a snapshot with defaults."""
    defaults = {
        "market_id": "test_market",
        "outcome_id": "test_outcome",
        "best_bid_price": Decimal("0.30"),
        "best_bid_size": Decimal("100"),
        "best_ask_price": Decimal("0.35"),
        "best_ask_size": Decimal("200"),
        "midpoint": Decimal("0.325"),
        "spread": Decimal("0.05"),
    }
    defaults.update(kwargs)
    return OrderbookSnapshot(**defaults)


class TestComplementOrderbook:
    """Tests for complement_orderbook()."""

    def test_prices_complement_and_swap(self):
        """Bid price becomes 1 - old ask, ask price becomes 1 - old bid."""
        snapshot = _make_snapshot(
            best_bid_price=Decimal("0.30"),
            best_ask_price=Decimal("0.35"),
        )
        result = complement_orderbook(snapshot)

        assert result.best_bid_price == Decimal("0.65")  # 1 - 0.35
        assert result.best_ask_price == Decimal("0.70")  # 1 - 0.30

    def test_sizes_swap(self):
        """Bid size becomes old ask size and vice versa."""
        snapshot = _make_snapshot(
            best_bid_size=Decimal("100"),
            best_ask_size=Decimal("200"),
        )
        result = complement_orderbook(snapshot)

        assert result.best_bid_size == Decimal("200")
        assert result.best_ask_size == Decimal("100")

    def test_midpoint_complements(self):
        """Midpoint becomes 1 - old midpoint."""
        snapshot = _make_snapshot(midpoint=Decimal("0.325"))
        result = complement_orderbook(snapshot)

        assert result.midpoint == Decimal("0.675")

    def test_spread_preserved(self):
        """Spread is unchanged (symmetric under complement)."""
        snapshot = _make_snapshot(spread=Decimal("0.05"))
        result = complement_orderbook(snapshot)

        assert result.spread == Decimal("0.05")

    def test_none_prices_pass_through(self):
        """None bid/ask prices are handled gracefully."""
        snapshot = _make_snapshot(
            best_bid_price=None,
            best_bid_size=None,
            best_ask_price=None,
            best_ask_size=None,
            midpoint=None,
        )
        result = complement_orderbook(snapshot)

        assert result.best_bid_price is None
        assert result.best_ask_price is None
        assert result.best_bid_size is None
        assert result.best_ask_size is None
        assert result.midpoint is None

    def test_partial_none_bid(self):
        """Only ask exists — new bid gets complement of ask, new ask is None."""
        snapshot = _make_snapshot(
            best_bid_price=None,
            best_bid_size=None,
            best_ask_price=Decimal("0.40"),
            best_ask_size=Decimal("150"),
        )
        result = complement_orderbook(snapshot)

        assert result.best_bid_price == Decimal("0.60")  # 1 - 0.40
        assert result.best_bid_size == Decimal("150")     # old ask size
        assert result.best_ask_price is None
        assert result.best_ask_size is None

    def test_round_trip(self):
        """complement(complement(snapshot)) returns original values."""
        original = _make_snapshot(
            best_bid_price=Decimal("0.30"),
            best_bid_size=Decimal("100"),
            best_ask_price=Decimal("0.35"),
            best_ask_size=Decimal("200"),
            midpoint=Decimal("0.325"),
            spread=Decimal("0.05"),
        )
        result = complement_orderbook(complement_orderbook(original))

        assert result.best_bid_price == original.best_bid_price
        assert result.best_ask_price == original.best_ask_price
        assert result.best_bid_size == original.best_bid_size
        assert result.best_ask_size == original.best_ask_size
        assert result.midpoint == original.midpoint
        assert result.spread == original.spread

    def test_depth_lists_complement_and_swap(self):
        """Full depth bids/asks lists complement prices and swap."""
        snapshot = _make_snapshot(
            bids=[
                {"price": "0.30", "size": "100"},
                {"price": "0.29", "size": "200"},
            ],
            asks=[
                {"price": "0.35", "size": "150"},
                {"price": "0.36", "size": "250"},
            ],
        )
        result = complement_orderbook(snapshot)

        # Old asks become new bids (complemented)
        assert len(result.bids) == 2
        assert Decimal(result.bids[0]["price"]) == Decimal("0.65")  # 1 - 0.35
        assert result.bids[0]["size"] == "150"
        assert Decimal(result.bids[1]["price"]) == Decimal("0.64")  # 1 - 0.36
        assert result.bids[1]["size"] == "250"

        # Old bids become new asks (complemented)
        assert len(result.asks) == 2
        assert Decimal(result.asks[0]["price"]) == Decimal("0.70")  # 1 - 0.30
        assert result.asks[0]["size"] == "100"
        assert Decimal(result.asks[1]["price"]) == Decimal("0.71")  # 1 - 0.29
        assert result.asks[1]["size"] == "200"

    def test_depth_metrics_swap(self):
        """bid_depth and ask_depth swap, imbalance inverts."""
        snapshot = _make_snapshot(
            bid_depth=Decimal("500"),
            ask_depth=Decimal("1000"),
            total_depth=Decimal("1500"),
            imbalance_ratio=0.5,
        )
        result = complement_orderbook(snapshot)

        assert result.bid_depth == Decimal("1000")
        assert result.ask_depth == Decimal("500")
        assert result.total_depth == Decimal("1500")
        assert result.imbalance_ratio == pytest.approx(2.0)

    def test_ids_preserved(self):
        """market_id, outcome_id, timestamp are unchanged."""
        snapshot = _make_snapshot(market_id="m1", outcome_id="o1")
        result = complement_orderbook(snapshot)

        assert result.market_id == "m1"
        assert result.outcome_id == "o1"
        assert result.timestamp == snapshot.timestamp

    def test_returns_new_instance(self):
        """complement_orderbook returns a new snapshot, not the same object."""
        snapshot = _make_snapshot()
        result = complement_orderbook(snapshot)

        assert result is not snapshot

    def test_realistic_no_outcome_prices(self):
        """Test with realistic Polymarket No outcome data.

        Example: Market where Yes=0.97, No=0.03
        CLOB stores Yes-convention: bid=0.026, ask=0.029 (for the No token book)
        After complement: bid=1-0.029=0.971, ask=1-0.026=0.974 (No perspective)
        """
        snapshot = _make_snapshot(
            best_bid_price=Decimal("0.026"),
            best_bid_size=Decimal("5000"),
            best_ask_price=Decimal("0.029"),
            best_ask_size=Decimal("3000"),
            midpoint=Decimal("0.0275"),
        )
        result = complement_orderbook(snapshot)

        assert result.best_bid_price == Decimal("0.971")   # 1 - 0.029
        assert result.best_ask_price == Decimal("0.974")   # 1 - 0.026
        assert result.best_bid_size == Decimal("3000")      # swapped
        assert result.best_ask_size == Decimal("5000")      # swapped
        assert result.midpoint == Decimal("0.9725")         # 1 - 0.0275
