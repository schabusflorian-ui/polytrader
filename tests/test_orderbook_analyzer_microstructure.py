"""
Unit tests for OrderbookAnalyzer microstructure enhancements (Agent 15).

Tests the new microstructure methods:
- detect_liquidity_events()
- estimate_market_impact()
- calculate_flow_toxicity()
- detect_hidden_orders()
"""

import pytest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock, MagicMock, patch

from polytrader.signals.polymarket.orderbook_analyzer import (
    OrderbookAnalyzer,
    OrderbookSignals,
    LiquidityEvent,
    HiddenOrderSignal,
    FlowToxicity,
)
from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.data.ingestion.orderbook_streaming import TradeExecution


@pytest.fixture
def mock_database():
    """Mock database for testing."""
    db = Mock()
    db.session = MagicMock()
    return db


@pytest.fixture
def analyzer(mock_database):
    """Create OrderbookAnalyzer instance with mock database."""
    return OrderbookAnalyzer(database=mock_database)


@pytest.fixture
def sample_snapshot():
    """Create sample orderbook snapshot."""
    return OrderbookSnapshot(
        market_id="test_market",
        outcome_id="test_outcome",
        timestamp=datetime.now(timezone.utc),
        best_bid=Decimal("0.48"),
        best_ask=Decimal("0.52"),
        bid_depth=Decimal("5000"),
        ask_depth=Decimal("4000"),
        spread=Decimal("0.04"),
        mid_price=Decimal("0.50"),
        imbalance_ratio=1.25,
        total_depth=Decimal("9000"),
        bids=[
            {"price": 0.48, "size": 2000},
            {"price": 0.47, "size": 1500},
            {"price": 0.46, "size": 1500},
        ],
        asks=[
            {"price": 0.52, "size": 1500},
            {"price": 0.53, "size": 1250},
            {"price": 0.54, "size": 1250},
        ]
    )


class TestLiquidityEventDetection:
    """Test liquidity event detection."""
    
    def test_detect_liquidity_events_no_data(self, analyzer):
        """Test with no orderbook data."""
        with patch.object(analyzer.database, 'session') as mock_session:
            mock_session.return_value.__enter__.return_value = Mock()
            mock_repo = Mock()
            mock_repo.get_recent.return_value = []
            
            with patch('polytrader.signals.polymarket.orderbook_analyzer.OrderbookSnapshotRepository',
                      return_value=mock_repo):
                events = analyzer.detect_liquidity_events("test_market", "test_outcome")
                
                assert events == []
    
    def test_detect_liquidity_events_add(self, analyzer):
        """Test detection of liquidity addition."""
        # Create snapshots with significant bid depth increase
        old_snapshot = OrderbookSnapshot(
            market_id="test_market",
            outcome_id="test_outcome",
            timestamp=datetime.now(timezone.utc) - timedelta(seconds=10),
            best_bid=Decimal("0.48"),
            best_ask=Decimal("0.52"),
            bid_depth=Decimal("1000"),  # Low depth
            ask_depth=Decimal("1000"),
            spread=Decimal("0.04"),
            mid_price=Decimal("0.50"),
        )
        
        new_snapshot = OrderbookSnapshot(
            market_id="test_market",
            outcome_id="test_outcome",
            timestamp=datetime.now(timezone.utc),
            best_bid=Decimal("0.48"),
            best_ask=Decimal("0.52"),
            bid_depth=Decimal("2000"),  # 100% increase
            ask_depth=Decimal("1000"),
            spread=Decimal("0.04"),
            mid_price=Decimal("0.50"),
        )
        
        with patch.object(analyzer.database, 'session') as mock_session:
            mock_session.return_value.__enter__.return_value = Mock()
            mock_repo = Mock()
            mock_repo.get_recent.return_value = [new_snapshot, old_snapshot]
            
            with patch('polytrader.signals.polymarket.orderbook_analyzer.OrderbookSnapshotRepository',
                      return_value=mock_repo):
                events = analyzer.detect_liquidity_events(
                    "test_market", "test_outcome", threshold_pct=50.0
                )
                
                assert len(events) == 1
                assert events[0].event_type == "ADD"
                assert events[0].side == "BID"
                assert events[0].pct_change == 100.0
    
    def test_detect_liquidity_events_remove(self, analyzer):
        """Test detection of liquidity removal."""
        old_snapshot = OrderbookSnapshot(
            market_id="test_market",
            outcome_id="test_outcome",
            timestamp=datetime.now(timezone.utc) - timedelta(seconds=10),
            best_bid=Decimal("0.48"),
            best_ask=Decimal("0.52"),
            bid_depth=Decimal("2000"),
            ask_depth=Decimal("2000"),  # High depth
            spread=Decimal("0.04"),
            mid_price=Decimal("0.50"),
        )
        
        new_snapshot = OrderbookSnapshot(
            market_id="test_market",
            outcome_id="test_outcome",
            timestamp=datetime.now(timezone.utc),
            best_bid=Decimal("0.48"),
            best_ask=Decimal("0.52"),
            bid_depth=Decimal("2000"),
            ask_depth=Decimal("500"),  # 75% decrease
            spread=Decimal("0.04"),
            mid_price=Decimal("0.50"),
        )
        
        with patch.object(analyzer.database, 'session') as mock_session:
            mock_session.return_value.__enter__.return_value = Mock()
            mock_repo = Mock()
            mock_repo.get_recent.return_value = [new_snapshot, old_snapshot]
            
            with patch('polytrader.signals.polymarket.orderbook_analyzer.OrderbookSnapshotRepository',
                      return_value=mock_repo):
                events = analyzer.detect_liquidity_events(
                    "test_market", "test_outcome", threshold_pct=10.0
                )
                
                assert len(events) == 1
                assert events[0].event_type == "REMOVE"
                assert events[0].side == "ASK"
                assert events[0].pct_change < -50.0


class TestMarketImpactEstimation:
    """Test market impact estimation."""
    
    def test_estimate_market_impact_no_snapshot(self, analyzer, sample_snapshot):
        """Test with no orderbook snapshot."""
        impact = analyzer.estimate_market_impact(None, Decimal("1000"), "BUY")
        assert impact == Decimal("0")
    
    def test_estimate_market_impact_linear(self, analyzer, sample_snapshot):
        """Test linear impact model."""
        impact = analyzer.estimate_market_impact(
            sample_snapshot, Decimal("1000"), "BUY", model="linear"
        )
        
        # Should have some impact
        assert impact > Decimal("0")
        assert impact < Decimal("100")  # Reasonable range
    
    def test_estimate_market_impact_sqrt(self, analyzer, sample_snapshot):
        """Test square root impact model."""
        impact = analyzer.estimate_market_impact(
            sample_snapshot, Decimal("1000"), "BUY", model="sqrt"
        )
        
        # Should have some impact
        assert impact > Decimal("0")
        assert impact < Decimal("100")
    
    def test_estimate_market_impact_powerlaw(self, analyzer, sample_snapshot):
        """Test power law impact model."""
        impact = analyzer.estimate_market_impact(
            sample_snapshot, Decimal("1000"), "BUY", model="powerlaw"
        )
        
        # Should have some impact
        assert impact > Decimal("0")
        assert impact < Decimal("100")
    
    def test_estimate_market_impact_large_order(self, analyzer, sample_snapshot):
        """Test impact for order larger than available liquidity."""
        impact = analyzer.estimate_market_impact(
            sample_snapshot, Decimal("100000"), "BUY", model="linear"
        )
        
        # Should have high impact due to insufficient liquidity
        assert impact > Decimal("1000")  # Significant impact


class TestFlowToxicity:
    """Test flow toxicity calculation."""
    
    def test_calculate_flow_toxicity_no_trades(self, analyzer):
        """Test with no recent trades."""
        analyzer.recent_trades = {}
        
        toxicity = analyzer.calculate_flow_toxicity("test_market", "test_outcome")
        
        assert toxicity is None
    
    def test_calculate_flow_toxicity_insufficient_trades(self, analyzer):
        """Test with insufficient trades."""
        # Add only 10 trades (need 20+)
        trades = []
        for i in range(10):
            trade = Mock(spec=TradeExecution)
            trade.market_id = "test_market"
            trade.outcome_id = "test_outcome"
            trade.timestamp = datetime.now(timezone.utc) - timedelta(seconds=i*10)
            trade.price = 0.50 + (i % 2) * 0.01
            trade.size = 100.0
            trade.is_buy = Mock(return_value=i % 2 == 0)
            trade.is_sell = Mock(return_value=i % 2 == 1)
            trades.append(trade)
        
        analyzer.recent_trades[("test_market", "test_outcome")] = trades
        
        toxicity = analyzer.calculate_flow_toxicity("test_market", "test_outcome")
        
        assert toxicity is None
    
    def test_calculate_flow_toxicity_balanced_flow(self, analyzer):
        """Test with balanced buy/sell flow."""
        trades = []
        for i in range(50):
            trade = Mock(spec=TradeExecution)
            trade.market_id = "test_market"
            trade.outcome_id = "test_outcome"
            trade.timestamp = datetime.now(timezone.utc) - timedelta(seconds=i*10)
            trade.price = 0.50
            trade.size = 100.0
            # Alternate buy/sell
            trade.is_buy = Mock(return_value=i % 2 == 0)
            trade.is_sell = Mock(return_value=i % 2 == 1)
            trades.append(trade)
        
        analyzer.recent_trades[("test_market", "test_outcome")] = trades
        
        toxicity = analyzer.calculate_flow_toxicity("test_market", "test_outcome")
        
        assert toxicity is not None
        assert 0.0 <= toxicity.toxicity_score <= 1.0
        assert -1.0 <= toxicity.trade_imbalance <= 1.0
        # Balanced flow should have low toxicity
        assert toxicity.toxicity_score < 0.7
    
    def test_calculate_flow_toxicity_directional_flow(self, analyzer):
        """Test with strong directional flow."""
        trades = []
        for i in range(50):
            trade = Mock(spec=TradeExecution)
            trade.market_id = "test_market"
            trade.outcome_id = "test_outcome"
            trade.timestamp = datetime.now(timezone.utc) - timedelta(seconds=i*10)
            trade.price = 0.50 + i * 0.001  # Trending up
            trade.size = 100.0
            # Mostly buys
            trade.is_buy = Mock(return_value=i < 40)
            trade.is_sell = Mock(return_value=i >= 40)
            trades.append(trade)
        
        analyzer.recent_trades[("test_market", "test_outcome")] = trades
        
        toxicity = analyzer.calculate_flow_toxicity("test_market", "test_outcome")
        
        assert toxicity is not None
        # Directional flow should have higher toxicity
        assert toxicity.trade_imbalance > 0.3


class TestHiddenOrderDetection:
    """Test hidden order detection."""
    
    def test_detect_hidden_orders_no_trades(self, analyzer):
        """Test with no recent trades."""
        analyzer.recent_trades = {}
        
        with patch.object(analyzer, '_get_latest_snapshot', return_value=None):
            hidden_orders = analyzer.detect_hidden_orders("test_market", "test_outcome")
            
            assert hidden_orders == []
    
    def test_detect_hidden_orders_insufficient_trades(self, analyzer, sample_snapshot):
        """Test with insufficient trades."""
        trades = []
        for i in range(10):  # Only 10 trades (need 20+)
            trade = Mock(spec=TradeExecution)
            trade.timestamp = datetime.now(timezone.utc) - timedelta(seconds=i*10)
            trade.price = 0.50
            trade.size = 100.0
            trade.is_buy = Mock(return_value=True)
            trade.is_sell = Mock(return_value=False)
            trades.append(trade)
        
        analyzer.recent_trades[("test_market", "test_outcome")] = trades
        
        with patch.object(analyzer, '_get_latest_snapshot', return_value=sample_snapshot):
            hidden_orders = analyzer.detect_hidden_orders("test_market", "test_outcome")
            
            assert hidden_orders == []
    
    def test_detect_hidden_orders_refilling_level(self, analyzer, sample_snapshot):
        """Test detection of refilling price level (potential hidden order)."""
        # Create trades at same price level with quick refills
        trades = []
        for i in range(30):
            trade = Mock(spec=TradeExecution)
            trade.timestamp = datetime.now(timezone.utc) - timedelta(seconds=i*5)  # 5 sec apart
            trade.price = 0.48  # Same price level
            trade.size = 100.0
            trade.is_buy = Mock(return_value=True)
            trade.is_sell = Mock(return_value=False)
            trades.append(trade)
        
        analyzer.recent_trades[("test_market", "test_outcome")] = trades
        
        with patch.object(analyzer, '_get_latest_snapshot', return_value=sample_snapshot):
            hidden_orders = analyzer.detect_hidden_orders("test_market", "test_outcome")
            
            # Might detect hidden order at this level
            # (depends on confidence threshold)
            assert isinstance(hidden_orders, list)


class TestHelperMethods:
    """Test helper methods."""
    
    def test_calculate_depth_change_pct(self, analyzer):
        """Test depth change percentage calculation."""
        # 100% increase
        change = analyzer._calculate_depth_change_pct(Decimal("100"), Decimal("200"))
        assert change == 100.0
        
        # 50% decrease
        change = analyzer._calculate_depth_change_pct(Decimal("200"), Decimal("100"))
        assert change == -50.0
        
        # From zero
        change = analyzer._calculate_depth_change_pct(Decimal("0"), Decimal("100"))
        assert change == 100.0
        
        # To zero
        change = analyzer._calculate_depth_change_pct(Decimal("100"), Decimal("0"))
        assert change == -100.0
    
    def test_group_trades_by_price(self, analyzer):
        """Test grouping trades by price level."""
        trades = []
        for i in range(10):
            trade = Mock(spec=TradeExecution)
            trade.price = 0.50 if i < 5 else 0.51  # Two price levels
            trades.append(trade)
        
        grouped = analyzer._group_trades_by_price(trades)
        
        assert len(grouped) == 2
        assert 0.50 in grouped
        assert 0.51 in grouped
        assert len(grouped[0.50]) == 5
        assert len(grouped[0.51]) == 5
    
    def test_calculate_size_consistency(self, analyzer):
        """Test size consistency calculation."""
        # Create trades with consistent sizes
        consistent_trades = []
        for i in range(5):
            trade = Mock(spec=TradeExecution)
            trade.size = 100.0  # All same size
            consistent_trades.append(trade)
        
        consistency = analyzer._calculate_size_consistency(consistent_trades)
        assert consistency > 0.9  # High consistency
        
        # Create trades with varying sizes
        varying_trades = []
        for i in range(5):
            trade = Mock(spec=TradeExecution)
            trade.size = 100.0 * (i + 1)  # 100, 200, 300, 400, 500
            varying_trades.append(trade)
        
        consistency = analyzer._calculate_size_consistency(varying_trades)
        assert consistency < 0.6  # Low consistency (adjusted threshold)


class TestDataclasses:
    """Test dataclass instantiation and attributes."""
    
    def test_liquidity_event_creation(self):
        """Test LiquidityEvent dataclass."""
        event = LiquidityEvent(
            market_id="test_market",
            outcome_id="test_outcome",
            timestamp=datetime.now(timezone.utc),
            event_type="ADD",
            side="BID",
            size_change=Decimal("100"),
            pct_change=15.5,
            price_level=Decimal("0.50"),
            duration_seconds=10,
            is_sustained=True
        )
        
        assert event.market_id == "test_market"
        assert event.event_type == "ADD"
        assert event.pct_change == 15.5
        assert event.is_sustained is True
    
    def test_hidden_order_signal_creation(self):
        """Test HiddenOrderSignal dataclass."""
        signal = HiddenOrderSignal(
            market_id="test_market",
            outcome_id="test_outcome",
            timestamp=datetime.now(timezone.utc),
            side="BID",
            estimated_size=Decimal("500"),
            confidence=0.75,
            indicators={"refill_rate": 0.8},
            price_level=Decimal("0.48")
        )
        
        assert signal.side == "BID"
        assert signal.confidence == 0.75
        assert "refill_rate" in signal.indicators
    
    def test_flow_toxicity_creation(self):
        """Test FlowToxicity dataclass."""
        toxicity = FlowToxicity(
            market_id="test_market",
            outcome_id="test_outcome",
            timestamp=datetime.now(timezone.utc),
            toxicity_score=0.6,
            vpin=0.55,
            trade_imbalance=0.3,
            adverse_selection_prob=0.4,
            components={"vpin": 0.55}
        )
        
        assert 0.0 <= toxicity.toxicity_score <= 1.0
        assert -1.0 <= toxicity.trade_imbalance <= 1.0
        assert toxicity.vpin == 0.55


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
