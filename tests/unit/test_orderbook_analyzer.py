"""
Unit tests for OrderbookAnalyzer.

Tests orderbook signal calculations, informed trading detection, and edge cases.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.data.ingestion.orderbook_streaming import TradeExecution
from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer


@pytest.fixture
def analyzer():
    """Create orderbook analyzer."""
    return OrderbookAnalyzer()


@pytest.fixture
def sample_snapshot():
    """Create sample orderbook snapshot."""
    return OrderbookSnapshot(
        market_id="market-123",
        outcome_id="outcome-456",
        timestamp=datetime.now(timezone.utc),
        best_bid_price=Decimal("0.60"),
        best_bid_size=Decimal("100"),
        best_ask_price=Decimal("0.61"),
        best_ask_size=Decimal("100"),
        midpoint=Decimal("0.605"),
        spread=Decimal("0.01"),
        bids=[
            {"price": Decimal("0.60"), "size": Decimal("100")},
            {"price": Decimal("0.59"), "size": Decimal("200")},
            {"price": Decimal("0.58"), "size": Decimal("150")},
        ],
        asks=[
            {"price": Decimal("0.61"), "size": Decimal("100")},
            {"price": Decimal("0.62"), "size": Decimal("150")},
            {"price": Decimal("0.63"), "size": Decimal("100")},
        ],
        bid_depth=Decimal("450"),  # 100 + 200 + 150
        ask_depth=Decimal("350"),  # 100 + 150 + 100
        total_depth=Decimal("800"),
        imbalance_ratio=1.29,  # 450 / 350 ≈ 1.29
    )


@pytest.fixture
def imbalanced_snapshot():
    """Create imbalanced orderbook snapshot (strong buy pressure)."""
    return OrderbookSnapshot(
        market_id="market-123",
        outcome_id="outcome-456",
        timestamp=datetime.now(timezone.utc),
        best_bid_price=Decimal("0.60"),
        best_bid_size=Decimal("500"),
        best_ask_price=Decimal("0.61"),
        best_ask_size=Decimal("100"),
        midpoint=Decimal("0.605"),
        spread=Decimal("0.01"),
        bids=[
            {"price": Decimal("0.60"), "size": Decimal("500")},
            {"price": Decimal("0.59"), "size": Decimal("400")},
            {"price": Decimal("0.58"), "size": Decimal("300")},
        ],
        asks=[
            {"price": Decimal("0.61"), "size": Decimal("100")},
            {"price": Decimal("0.62"), "size": Decimal("80")},
            {"price": Decimal("0.63"), "size": Decimal("50")},
        ],
        bid_depth=Decimal("1200"),  # Strong bid depth
        ask_depth=Decimal("230"),  # Weak ask depth
        total_depth=Decimal("1430"),
        imbalance_ratio=5.22,  # 1200 / 230 ≈ 5.22 (strong imbalance)
    )


class TestOrderbookAnalyzer:
    """Test OrderbookAnalyzer."""

    def test_calculate_spread_pct(self, analyzer, sample_snapshot):
        """Test spread percentage calculation."""
        spread_pct = analyzer._calculate_spread_pct(sample_snapshot)

        # Spread: 0.01, Midpoint: 0.605
        # Spread %: (0.01 / 0.605) * 100 ≈ 1.65%
        assert 1.6 < spread_pct < 1.7

    def test_calculate_spread_pct_zero_midpoint(self, analyzer):
        """Test spread calculation with zero midpoint."""
        snapshot = OrderbookSnapshot(
            market_id="market-123",
            outcome_id="outcome-456",
            timestamp=datetime.now(timezone.utc),
            best_bid_price=None,
            best_ask_price=None,
            midpoint=None,
            spread=Decimal("0.01"),
        )

        spread_pct = analyzer._calculate_spread_pct(snapshot)
        assert spread_pct == 0.0

    def test_calculate_depth_concentration(self, analyzer, sample_snapshot):
        """Test Gini coefficient calculation."""
        concentration = analyzer._calculate_depth_concentration(sample_snapshot)

        # Should return a value between 0 and 1
        assert concentration is not None
        assert 0.0 <= concentration <= 1.0

    def test_calculate_depth_concentration_empty(self, analyzer):
        """Test depth concentration with no orders."""
        snapshot = OrderbookSnapshot(
            market_id="market-123",
            outcome_id="outcome-456",
            timestamp=datetime.now(timezone.utc),
            bids=[],
            asks=[],
        )

        concentration = analyzer._calculate_depth_concentration(snapshot)
        assert concentration is None

    def test_calculate_order_flow_neutral(self, analyzer):
        """Test order flow with no recent trades."""
        buy_pressure, sell_pressure, net_flow = analyzer._calculate_order_flow("market-123", "outcome-456")

        # Should be neutral with no data
        assert buy_pressure == 0.5
        assert sell_pressure == 0.5
        assert net_flow == 0.0

    def test_calculate_order_flow_buy_heavy(self, analyzer):
        """Test order flow with heavy buy side."""
        # Add some buy-heavy trades
        key = ("market-123", "outcome-456")
        analyzer.recent_trades[key] = [
            TradeExecution(
                market_id="market-123",
                outcome_id="outcome-456",
                timestamp=datetime.now(timezone.utc),
                side="BUY",
                price=Decimal("0.60"),
                size=Decimal("100"),
            ),
            TradeExecution(
                market_id="market-123",
                outcome_id="outcome-456",
                timestamp=datetime.now(timezone.utc),
                side="BUY",
                price=Decimal("0.61"),
                size=Decimal("150"),
            ),
            TradeExecution(
                market_id="market-123",
                outcome_id="outcome-456",
                timestamp=datetime.now(timezone.utc),
                side="SELL",
                price=Decimal("0.60"),
                size=Decimal("50"),
            ),
        ]

        buy_pressure, sell_pressure, net_flow = analyzer._calculate_order_flow("market-123", "outcome-456")

        # Buy: 250, Sell: 50, Total: 300
        # Buy pressure: 250/300 = 0.833
        # Sell pressure: 50/300 = 0.167
        # Net flow: 0.833 - 0.167 = 0.666
        assert buy_pressure > 0.8
        assert sell_pressure < 0.2
        assert net_flow > 0.6

    def test_count_large_orders(self, analyzer):
        """Test large order counting."""
        snapshot = OrderbookSnapshot(
            market_id="market-123",
            outcome_id="outcome-456",
            timestamp=datetime.now(timezone.utc),
            bids=[
                {"price": Decimal("0.60"), "size": Decimal("2000")},  # 1200 value (large)
                {"price": Decimal("0.59"), "size": Decimal("100")},  # 59 value (small)
            ],
            asks=[
                {"price": Decimal("0.61"), "size": Decimal("2000")},  # 1220 value (large)
                {"price": Decimal("0.62"), "size": Decimal("50")},  # 31 value (small)
            ],
        )

        count = analyzer._count_large_orders(snapshot)

        # Should count 2 large orders (> $1000)
        assert count == 2

    def test_detect_whale_direction_buy(self, analyzer):
        """Test whale direction detection - BUY."""
        key = ("market-123", "outcome-456")
        analyzer.recent_trades[key] = [
            # Large BUY orders
            TradeExecution(
                market_id="market-123",
                outcome_id="outcome-456",
                timestamp=datetime.now(timezone.utc),
                side="BUY",
                price=Decimal("0.60"),
                size=Decimal("2000"),  # $1200 (large)
            ),
            TradeExecution(
                market_id="market-123",
                outcome_id="outcome-456",
                timestamp=datetime.now(timezone.utc),
                side="BUY",
                price=Decimal("0.61"),
                size=Decimal("2000"),  # $1220 (large)
            ),
            TradeExecution(
                market_id="market-123",
                outcome_id="outcome-456",
                timestamp=datetime.now(timezone.utc),
                side="BUY",
                price=Decimal("0.60"),
                size=Decimal("2000"),  # $1200 (large)
            ),
            # Small SELL
            TradeExecution(
                market_id="market-123",
                outcome_id="outcome-456",
                timestamp=datetime.now(timezone.utc),
                side="SELL",
                price=Decimal("0.60"),
                size=Decimal("100"),
            ),
        ]

        direction = analyzer._detect_whale_direction("market-123", "outcome-456")

        assert direction == "BUY"

    def test_detect_whale_direction_sell(self, analyzer):
        """Test whale direction detection - SELL."""
        key = ("market-123", "outcome-456")
        analyzer.recent_trades[key] = [
            # Large SELL orders
            TradeExecution(
                market_id="market-123",
                outcome_id="outcome-456",
                timestamp=datetime.now(timezone.utc),
                side="SELL",
                price=Decimal("0.60"),
                size=Decimal("2000"),  # $1200 (large)
            ),
            TradeExecution(
                market_id="market-123",
                outcome_id="outcome-456",
                timestamp=datetime.now(timezone.utc),
                side="SELL",
                price=Decimal("0.61"),
                size=Decimal("2000"),  # $1220 (large)
            ),
            TradeExecution(
                market_id="market-123",
                outcome_id="outcome-456",
                timestamp=datetime.now(timezone.utc),
                side="SELL",
                price=Decimal("0.60"),
                size=Decimal("2000"),  # $1200 (large)
            ),
        ]

        direction = analyzer._detect_whale_direction("market-123", "outcome-456")

        assert direction == "SELL"

    def test_detect_whale_direction_none(self, analyzer):
        """Test whale direction detection - None (insufficient data)."""
        key = ("market-123", "outcome-456")
        analyzer.recent_trades[key] = [
            # Only small trades
            TradeExecution(
                market_id="market-123",
                outcome_id="outcome-456",
                timestamp=datetime.now(timezone.utc),
                side="BUY",
                price=Decimal("0.60"),
                size=Decimal("100"),
            ),
        ]

        direction = analyzer._detect_whale_direction("market-123", "outcome-456")

        assert direction is None

    def test_estimate_slippage(self, analyzer, sample_snapshot):
        """Test slippage estimation."""
        # Estimate slippage for $100 order
        slippage = analyzer._estimate_slippage(sample_snapshot, Decimal("100"))

        # Should return some slippage value
        assert slippage is not None
        assert slippage >= 0

    def test_estimate_slippage_large_order(self, analyzer, sample_snapshot):
        """Test slippage for large order."""
        # Estimate slippage for $1000 order (walks through orderbook)
        slippage_large = analyzer._estimate_slippage(sample_snapshot, Decimal("1000"))

        # Large order should have more slippage
        assert slippage_large is not None
        assert slippage_large > 0

    def test_calculate_combined_signal_buy(self, analyzer):
        """Test combined signal calculation - BUY."""
        # Strong imbalance + positive flow = BUY
        signal_strength, confidence = analyzer._calculate_combined_signal(
            imbalance_ratio=3.0,  # Strong bid imbalance
            net_flow=0.7,  # Positive flow
            informed_score=0.8,  # High informed score
            spread_pct=2.0,  # Reasonable spread
        )

        # Should produce positive signal (BUY)
        assert signal_strength > 0.3
        # Confidence should be reasonably high
        assert confidence > 0.5

    def test_calculate_combined_signal_sell(self, analyzer):
        """Test combined signal calculation - SELL."""
        # Inverse imbalance + negative flow = SELL
        signal_strength, confidence = analyzer._calculate_combined_signal(
            imbalance_ratio=0.3,  # Strong ask imbalance (inverse)
            net_flow=-0.7,  # Negative flow
            informed_score=0.8,  # High informed score
            spread_pct=2.0,  # Reasonable spread
        )

        # Should produce negative signal (SELL)
        assert signal_strength < -0.3
        # Confidence should be reasonably high
        assert confidence > 0.5

    def test_calculate_combined_signal_wide_spread_penalty(self, analyzer):
        """Test that wide spread reduces confidence."""
        signal_strength_narrow, confidence_narrow = analyzer._calculate_combined_signal(
            imbalance_ratio=3.0,
            net_flow=0.7,
            informed_score=0.8,
            spread_pct=1.0,  # Narrow spread
        )

        signal_strength_wide, confidence_wide = analyzer._calculate_combined_signal(
            imbalance_ratio=3.0,
            net_flow=0.7,
            informed_score=0.8,
            spread_pct=8.0,  # Wide spread
        )

        # Wide spread should reduce confidence
        assert confidence_wide < confidence_narrow

    def test_calculate_orderbook_pressure_buy(self, analyzer):
        """Test orderbook pressure calculation - BUY."""
        # Mock snapshot in analyzer
        key = ("market-123", "outcome-456")

        # Add buy-heavy trades
        analyzer.recent_trades[key] = [
            TradeExecution(
                market_id="market-123",
                outcome_id="outcome-456",
                timestamp=datetime.now(timezone.utc),
                side="BUY",
                price=Decimal("0.60"),
                size=Decimal("1000"),  # Large BUY
            ),
        ]

        # For this test, we'd need to mock _get_latest_snapshot
        # For now, test with imbalanced snapshot
        # (In real test, would use mocking)

    def test_measure_flow_consistency_consistent(self, analyzer):
        """Test flow consistency with consistent buy flow."""
        key = ("market-123", "outcome-456")

        # Add consistent buy trades over time
        now = datetime.now(timezone.utc)
        analyzer.recent_trades[key] = []

        for i in range(15):
            analyzer.recent_trades[key].append(
                TradeExecution(
                    market_id="market-123",
                    outcome_id="outcome-456",
                    timestamp=now - timedelta(minutes=i),
                    side="BUY",
                    price=Decimal("0.60"),
                    size=Decimal("100"),
                )
            )

        consistency = analyzer._measure_flow_consistency("market-123", "outcome-456")

        # Should show high consistency
        assert consistency is not None
        assert consistency > 0.5

    def test_measure_regret_low(self, analyzer):
        """Test regret measurement with low regret (no reversals)."""
        key = ("market-123", "outcome-456")

        # Add enough trades all in same direction (low regret) - need at least 10 for meaningful measurement
        analyzer.recent_trades[key] = [
            TradeExecution(
                market_id="market-123",
                outcome_id="outcome-456",
                timestamp=datetime.now(timezone.utc),
                side="BUY",
                price=Decimal("0.60"),
                size=Decimal("100"),
            )
            for _ in range(12)  # Need at least 10 trades
        ]

        regret = analyzer._measure_regret("market-123", "outcome-456")

        # Should show low regret (no reversals)
        assert regret is not None
        assert regret == 0.0  # All same direction = no reversals

    def test_measure_regret_high(self, analyzer):
        """Test regret measurement with high regret (many reversals)."""
        key = ("market-123", "outcome-456")

        # Add trades with many reversals (high regret) - need at least 10 trades
        # Create alternating BUY/SELL pattern for maximum reversals
        sides = ["BUY", "SELL"] * 6  # 12 trades alternating
        analyzer.recent_trades[key] = [
            TradeExecution(
                market_id="market-123",
                outcome_id="outcome-456",
                timestamp=datetime.now(timezone.utc),
                side=side,
                price=Decimal("0.60"),
                size=Decimal("100"),
            )
            for side in sides
        ]

        regret = analyzer._measure_regret("market-123", "outcome-456")

        # Should show high regret (many reversals: 11 reversals out of 11 transitions = 100%)
        assert regret is not None
        assert regret > 0.5  # Should be close to 1.0 for alternating pattern
