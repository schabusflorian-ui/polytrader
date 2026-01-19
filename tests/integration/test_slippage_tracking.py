"""
Integration tests for slippage tracking.
"""

import pytest
from decimal import Decimal
from datetime import datetime

from polytrader.core.models import Order, Trade
from polytrader.core.types import OrderSide, OrderStatus, OrderType
from polytrader.execution.polymarket.slippage_tracker import SlippageTracker, get_slippage_tracker


class TestSlippageTracker:
    """Test slippage tracking functionality."""

    def test_record_trade(self):
        """Test recording a trade with slippage."""
        tracker = SlippageTracker()
        
        order = Order(
            id="order_1",
            market_id="market_1",
            outcome_id="outcome_1",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            price=Decimal("0.50"),  # Expected price
        )
        
        trade = Trade(
            order_id="order_1",
            market_id="market_1",
            outcome_id="outcome_1",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            price=Decimal("0.51"),  # Actual price (1% slippage)
        )
        
        measurement = tracker.record_trade(order, trade, expected_price=order.price)
        
        assert measurement.order_id == "order_1"
        assert measurement.expected_price == Decimal("0.50")
        assert measurement.actual_price == Decimal("0.51")
        assert measurement.slippage_bps > 0  # Positive slippage (paid more)
        assert abs(measurement.slippage_bps - 200.0) < 10.0  # ~200 bps (2%)

    def test_positive_slippage_sell(self):
        """Test positive slippage for sell orders (better price)."""
        tracker = SlippageTracker()
        
        order = Order(
            id="order_2",
            market_id="market_1",
            outcome_id="outcome_1",
            side=OrderSide.SELL,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            price=Decimal("0.50"),  # Expected price
        )
        
        trade = Trade(
            order_id="order_2",
            market_id="market_1",
            outcome_id="outcome_1",
            side=OrderSide.SELL,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            price=Decimal("0.51"),  # Actual price (better!)
        )
        
        measurement = tracker.record_trade(order, trade, expected_price=order.price)
        
        # For SELL, higher price is better (negative slippage)
        assert measurement.slippage_bps < 0

    def test_calculate_metrics(self):
        """Test calculating aggregated slippage metrics."""
        tracker = SlippageTracker()
        
        # Record multiple trades
        for i in range(10):
            order = Order(
                id=f"order_{i}",
                market_id="market_1",
                outcome_id="outcome_1",
                side=OrderSide.BUY,
                order_type=OrderType.MARKET,
                quantity=Decimal("100"),
                price=Decimal("0.50"),
            )
            
            # Vary slippage
            slippage_pct = (i - 5) * 0.001  # -0.5% to +0.5%
            actual_price = Decimal(str(0.50 + slippage_pct))
            
            trade = Trade(
                order_id=f"order_{i}",
                market_id="market_1",
                outcome_id="outcome_1",
                side=OrderSide.BUY,
                order_type=OrderType.MARKET,
                quantity=Decimal("100"),
                price=actual_price,
            )
            
            tracker.record_trade(order, trade, expected_price=order.price)
        
        metrics = tracker.calculate_metrics()
        
        assert metrics.total_trades == 10
        assert metrics.average_slippage_bps is not None
        assert metrics.p50_slippage_bps is not None
        assert metrics.p95_slippage_bps is not None
        assert metrics.p99_slippage_bps is not None

    def test_slippage_by_market(self):
        """Test slippage metrics grouped by market."""
        tracker = SlippageTracker()
        
        # Record trades for different markets
        for market_id in ["market_1", "market_2"]:
            for i in range(5):
                order = Order(
                    id=f"order_{market_id}_{i}",
                    market_id=market_id,
                    outcome_id="outcome_1",
                    side=OrderSide.BUY,
                    order_type=OrderType.MARKET,
                    quantity=Decimal("100"),
                    price=Decimal("0.50"),
                )
                
                trade = Trade(
                    order_id=f"order_{market_id}_{i}",
                    market_id=market_id,
                    outcome_id="outcome_1",
                    side=OrderSide.BUY,
                    order_type=OrderType.MARKET,
                    quantity=Decimal("100"),
                    price=Decimal("0.51"),  # 2% slippage
                )
                
                tracker.record_trade(order, trade, expected_price=order.price)
        
        metrics = tracker.calculate_metrics()
        
        assert "market_1" in metrics.slippage_by_market
        assert "market_2" in metrics.slippage_by_market
        assert metrics.slippage_by_market["market_1"] > 0
        assert metrics.slippage_by_market["market_2"] > 0

    def test_position_size_adjustment(self):
        """Test position size adjustment based on slippage."""
        tracker = SlippageTracker()
        
        # Record high slippage trades
        for i in range(10):
            order = Order(
                id=f"order_{i}",
                market_id="market_1",
                outcome_id="outcome_1",
                side=OrderSide.BUY,
                order_type=OrderType.MARKET,
                quantity=Decimal("100"),
                price=Decimal("0.50"),
            )
            
            trade = Trade(
                order_id=f"order_{i}",
                market_id="market_1",
                outcome_id="outcome_1",
                side=OrderSide.BUY,
                order_type=OrderType.MARKET,
                quantity=Decimal("100"),
                price=Decimal("0.55"),  # 10% slippage (1000 bps)
            )
            
            tracker.record_trade(order, trade, expected_price=order.price)
        
        # Adjust position size
        base_size = Decimal("1000")
        adjusted_size = tracker.get_adjusted_position_size(
            base_size=base_size,
            market_id="market_1",
            order_side=OrderSide.BUY,
            target_slippage_bps=20.0,  # Target 20 bps
        )
        
        # Should be reduced due to high slippage
        assert adjusted_size < base_size
        assert adjusted_size > Decimal("0")  # But not zero

    def test_slippage_threshold_check(self):
        """Test checking if slippage exceeds threshold."""
        tracker = SlippageTracker()
        
        # Record low slippage trades
        for i in range(5):
            order = Order(
                id=f"order_{i}",
                market_id="market_1",
                outcome_id="outcome_1",
                side=OrderSide.BUY,
                order_type=OrderType.MARKET,
                quantity=Decimal("100"),
                price=Decimal("0.50"),
            )
            
            trade = Trade(
                order_id=f"order_{i}",
                market_id="market_1",
                outcome_id="outcome_1",
                side=OrderSide.BUY,
                order_type=OrderType.MARKET,
                quantity=Decimal("100"),
                price=Decimal("0.501"),  # 0.2% slippage (20 bps)
            )
            
            tracker.record_trade(order, trade, expected_price=order.price)
        
        within_threshold, avg_slippage = tracker.check_slippage_threshold(
            market_id="market_1",
            max_slippage_bps=50.0,
        )
        
        assert within_threshold
        assert avg_slippage <= 50.0

    def test_global_tracker(self):
        """Test global tracker instance."""
        tracker1 = get_slippage_tracker()
        tracker2 = get_slippage_tracker()
        
        # Should be the same instance
        assert tracker1 is tracker2
        
        # Record measurement
        order = Order(
            id="global_test",
            market_id="market_1",
            outcome_id="outcome_1",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            price=Decimal("0.50"),
        )
        
        trade = Trade(
            order_id="global_test",
            market_id="market_1",
            outcome_id="outcome_1",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            price=Decimal("0.51"),
        )
        
        tracker1.record_trade(order, trade, expected_price=order.price)
        
        # Should be visible in tracker2
        metrics = tracker2.calculate_metrics()
        assert metrics.total_trades > 0
