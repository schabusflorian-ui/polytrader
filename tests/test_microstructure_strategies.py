"""
Unit tests for Microstructure Strategies (Agent 15).

Tests:
- ImbalanceReversionStrategy
- InformedFlowFollowingStrategy
"""

import pytest
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import Mock, MagicMock, patch

from polytrader.signals.polymarket.strategies.microstructure_strategies import (
    ImbalanceReversionStrategy,
    InformedFlowFollowingStrategy,
    MicrostructureSignal,
)
from polytrader.signals.polymarket.orderbook_analyzer import (
    OrderbookAnalyzer,
    OrderbookSignals,
    FlowToxicity,
    LiquidityEvent,
    HiddenOrderSignal,
)
from polytrader.signals.polymarket.strategies.base_strategy import Signal
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.market_data import MarketData


@pytest.fixture
def mock_market():
    """Mock market object."""
    market = Mock()
    market.id = "test_market_id"
    market.question = "Test Market?"
    market.end_date = datetime.utcnow() + timedelta(days=7)
    market.liquidity_tier = "HIGH"
    return market


@pytest.fixture
def mock_outcome():
    """Mock outcome object."""
    outcome = Mock()
    outcome.id = "test_outcome_id"
    outcome.name = "Yes"
    outcome.price = Decimal("0.50")
    return outcome


@pytest.fixture
def strategy_context(mock_market, mock_outcome):
    """Create strategy context."""
    return StrategyContext(
        market=mock_market,
        outcome=mock_outcome,
        current_price=Decimal("0.50"),
        hours_to_close=72.0,
        volume_24h=10000.0,
        liquidity_tier="HIGH"
    )


@pytest.fixture
def market_data():
    """Create market data."""
    return MarketData(
        market_id="test_market_id",
        outcome_id="test_outcome_id",
        current_price=Decimal("0.50"),
        volume_24h=10000.0
    )


@pytest.fixture
def mock_orderbook_analyzer():
    """Mock OrderbookAnalyzer."""
    analyzer = Mock(spec=OrderbookAnalyzer)
    return analyzer


class TestImbalanceReversionStrategy:
    """Test ImbalanceReversionStrategy."""
    
    def test_strategy_name(self, mock_orderbook_analyzer):
        """Test strategy name."""
        strategy = ImbalanceReversionStrategy(orderbook_analyzer=mock_orderbook_analyzer)
        assert strategy.name == "microstructure_imbalance_reversion"
    
    def test_no_orderbook_signals(self, mock_orderbook_analyzer, strategy_context, market_data):
        """Test when no orderbook signals available."""
        strategy = ImbalanceReversionStrategy(orderbook_analyzer=mock_orderbook_analyzer)
        mock_orderbook_analyzer.analyze_order_book.return_value = None
        
        result = strategy.generate_signal(strategy_context, market_data)
        
        assert len(result.signals) == 0
        assert "No orderbook data" in result.metadata["reasoning"]
    
    def test_entry_extreme_bid_imbalance(self, mock_orderbook_analyzer, strategy_context, market_data):
        """Test entry signal with extreme bid imbalance."""
        strategy = ImbalanceReversionStrategy(orderbook_analyzer=mock_orderbook_analyzer)
        
        # Create signals with extreme bid imbalance (>3:1)
        ob_signals = OrderbookSignals(
            market_id="test_market_id",
            outcome_id="test_outcome_id",
            timestamp=datetime.utcnow(),
            spread_pct=2.0,  # Low spread
            imbalance_ratio=4.0,  # 4:1 bid imbalance (extreme)
            total_depth=Decimal("5000"),
            buy_pressure=0.7,
            sell_pressure=0.3,
            net_flow=0.4,
            informed_score=0.3,  # Low informed score (good for reversion)
            large_order_count=1,
            signal_strength=0.6,
            confidence=0.7
        )
        
        mock_orderbook_analyzer.analyze_order_book.return_value = ob_signals
        mock_orderbook_analyzer.calculate_flow_toxicity.return_value = FlowToxicity(
            market_id="test_market_id",
            outcome_id="test_outcome_id",
            timestamp=datetime.utcnow(),
            toxicity_score=0.3,  # Low toxicity
            vpin=0.3,
            trade_imbalance=0.2,
            adverse_selection_prob=0.2,
            components={}
        )
        mock_orderbook_analyzer.detect_liquidity_events.return_value = []
        
        result = strategy.generate_signal(strategy_context, market_data)
        
        # Should generate SELL signal (fade the bid imbalance)
        assert len(result.signals) == 1
        signal = result.signals[0]
        assert signal.direction == "SELL"
        assert signal.confidence > 0.4
        assert "Extreme bid imbalance" in str(result.metadata["reasoning"])
    
    def test_entry_extreme_ask_imbalance(self, mock_orderbook_analyzer, strategy_context, market_data):
        """Test entry signal with extreme ask imbalance."""
        strategy = ImbalanceReversionStrategy(orderbook_analyzer=mock_orderbook_analyzer)
        
        # Create signals with extreme ask imbalance (1:4)
        ob_signals = OrderbookSignals(
            market_id="test_market_id",
            outcome_id="test_outcome_id",
            timestamp=datetime.utcnow(),
            spread_pct=2.0,
            imbalance_ratio=0.25,  # 1:4 ask imbalance (extreme)
            total_depth=Decimal("5000"),
            buy_pressure=0.3,
            sell_pressure=0.7,
            net_flow=-0.4,
            informed_score=0.3,
            large_order_count=1,
            signal_strength=0.6,
            confidence=0.7
        )
        
        mock_orderbook_analyzer.analyze_order_book.return_value = ob_signals
        mock_orderbook_analyzer.calculate_flow_toxicity.return_value = FlowToxicity(
            market_id="test_market_id",
            outcome_id="test_outcome_id",
            timestamp=datetime.utcnow(),
            toxicity_score=0.3,
            vpin=0.3,
            trade_imbalance=-0.2,
            adverse_selection_prob=0.2,
            components={}
        )
        mock_orderbook_analyzer.detect_liquidity_events.return_value = []
        
        result = strategy.generate_signal(strategy_context, market_data)
        
        # Should generate BUY signal (fade the ask imbalance)
        assert len(result.signals) == 1
        signal = result.signals[0]
        assert signal.direction == "BUY"
        assert signal.confidence > 0.4
    
    def test_entry_rejected_high_toxicity(self, mock_orderbook_analyzer, strategy_context, market_data):
        """Test entry rejected due to high toxicity."""
        strategy = ImbalanceReversionStrategy(orderbook_analyzer=mock_orderbook_analyzer)
        
        ob_signals = OrderbookSignals(
            market_id="test_market_id",
            outcome_id="test_outcome_id",
            timestamp=datetime.utcnow(),
            spread_pct=2.0,
            imbalance_ratio=4.0,  # Extreme imbalance
            total_depth=Decimal("5000"),
            buy_pressure=0.7,
            sell_pressure=0.3,
            net_flow=0.4,
            informed_score=0.3,
            large_order_count=1,
            signal_strength=0.6,
            confidence=0.7
        )
        
        mock_orderbook_analyzer.analyze_order_book.return_value = ob_signals
        mock_orderbook_analyzer.calculate_flow_toxicity.return_value = FlowToxicity(
            market_id="test_market_id",
            outcome_id="test_outcome_id",
            timestamp=datetime.utcnow(),
            toxicity_score=0.8,  # HIGH toxicity (bad for reversion)
            vpin=0.8,
            trade_imbalance=0.5,
            adverse_selection_prob=0.7,
            components={}
        )
        mock_orderbook_analyzer.detect_liquidity_events.return_value = []
        
        result = strategy.generate_signal(strategy_context, market_data)
        
        # Should NOT generate signal
        assert len(result.signals) == 0
        assert "Flow too toxic" in str(result.metadata["reasoning"])
    
    def test_entry_rejected_wide_spread(self, mock_orderbook_analyzer, strategy_context, market_data):
        """Test entry rejected due to wide spread."""
        strategy = ImbalanceReversionStrategy(orderbook_analyzer=mock_orderbook_analyzer)
        
        ob_signals = OrderbookSignals(
            market_id="test_market_id",
            outcome_id="test_outcome_id",
            timestamp=datetime.utcnow(),
            spread_pct=5.0,  # Wide spread (>3%)
            imbalance_ratio=4.0,
            total_depth=Decimal("5000"),
            buy_pressure=0.7,
            sell_pressure=0.3,
            net_flow=0.4,
            informed_score=0.3,
            large_order_count=1,
            signal_strength=0.6,
            confidence=0.7
        )
        
        mock_orderbook_analyzer.analyze_order_book.return_value = ob_signals
        mock_orderbook_analyzer.calculate_flow_toxicity.return_value = FlowToxicity(
            market_id="test_market_id",
            outcome_id="test_outcome_id",
            timestamp=datetime.utcnow(),
            toxicity_score=0.3,
            vpin=0.3,
            trade_imbalance=0.2,
            adverse_selection_prob=0.2,
            components={}
        )
        mock_orderbook_analyzer.detect_liquidity_events.return_value = []
        
        result = strategy.generate_signal(strategy_context, market_data)
        
        # Should NOT generate signal
        assert len(result.signals) == 0
        assert "Spread too wide" in str(result.metadata["reasoning"])
    
    def test_exit_imbalance_normalized(self, mock_orderbook_analyzer, strategy_context, market_data):
        """Test exit when imbalance normalizes."""
        strategy = ImbalanceReversionStrategy(orderbook_analyzer=mock_orderbook_analyzer)
        
        # First create an active position by generating entry signal
        entry_signals = OrderbookSignals(
            market_id="test_market_id",
            outcome_id="test_outcome_id",
            timestamp=datetime.utcnow(),
            spread_pct=2.0,
            imbalance_ratio=4.0,
            total_depth=Decimal("5000"),
            buy_pressure=0.7,
            sell_pressure=0.3,
            net_flow=0.4,
            informed_score=0.3,
            large_order_count=1,
            signal_strength=0.6,
            confidence=0.7
        )
        
        mock_orderbook_analyzer.analyze_order_book.return_value = entry_signals
        mock_orderbook_analyzer.calculate_flow_toxicity.return_value = FlowToxicity(
            market_id="test_market_id",
            outcome_id="test_outcome_id",
            timestamp=datetime.utcnow(),
            toxicity_score=0.3,
            vpin=0.3,
            trade_imbalance=0.2,
            adverse_selection_prob=0.2,
            components={}
        )
        mock_orderbook_analyzer.detect_liquidity_events.return_value = []
        
        # Generate entry signal
        entry_result = strategy.generate_signal(strategy_context, market_data)
        assert len(entry_result.signals) == 1
        
        # Now imbalance normalizes
        normalized_signals = OrderbookSignals(
            market_id="test_market_id",
            outcome_id="test_outcome_id",
            timestamp=datetime.utcnow(),
            spread_pct=2.0,
            imbalance_ratio=1.2,  # Normalized (< 1.5:1)
            total_depth=Decimal("5000"),
            buy_pressure=0.5,
            sell_pressure=0.5,
            net_flow=0.0,
            informed_score=0.3,
            large_order_count=1,
            signal_strength=0.0,
            confidence=0.5
        )
        
        mock_orderbook_analyzer.analyze_order_book.return_value = normalized_signals
        
        # Generate exit signal
        exit_result = strategy.generate_signal(strategy_context, market_data)
        
        assert len(exit_result.signals) == 1
        exit_signal = exit_result.signals[0]
        assert exit_signal.direction == "BUY"  # Close SELL position
        assert "Imbalance normalized" in str(exit_result.metadata["reasoning"])


class TestInformedFlowFollowingStrategy:
    """Test InformedFlowFollowingStrategy."""
    
    def test_strategy_name(self, mock_orderbook_analyzer):
        """Test strategy name."""
        strategy = InformedFlowFollowingStrategy(orderbook_analyzer=mock_orderbook_analyzer)
        assert strategy.name == "microstructure_informed_flow"
    
    def test_entry_high_informed_score(self, mock_orderbook_analyzer, strategy_context, market_data):
        """Test entry with high informed trading score."""
        strategy = InformedFlowFollowingStrategy(orderbook_analyzer=mock_orderbook_analyzer)
        
        # Create signals with high informed score
        ob_signals = OrderbookSignals(
            market_id="test_market_id",
            outcome_id="test_outcome_id",
            timestamp=datetime.utcnow(),
            spread_pct=2.0,
            imbalance_ratio=1.5,
            total_depth=Decimal("5000"),
            buy_pressure=0.7,
            sell_pressure=0.3,
            net_flow=0.4,  # Directional (>0.3)
            informed_score=0.8,  # High informed score (>0.7)
            large_order_count=3,  # Multiple large orders (>2)
            signal_strength=0.6,
            confidence=0.7
        )
        
        mock_orderbook_analyzer.analyze_order_book.return_value = ob_signals
        mock_orderbook_analyzer.detect_hidden_orders.return_value = []
        
        result = strategy.generate_signal(strategy_context, market_data)
        
        # Should generate BUY signal (follow the flow)
        assert len(result.signals) == 1
        signal = result.signals[0]
        assert signal.direction == "BUY"
        assert signal.confidence > 0.5
        assert "Informed flow detected" in str(result.metadata["reasoning"])
    
    def test_entry_with_hidden_orders(self, mock_orderbook_analyzer, strategy_context, market_data):
        """Test entry signal boosted by aligned hidden orders."""
        strategy = InformedFlowFollowingStrategy(orderbook_analyzer=mock_orderbook_analyzer)
        
        ob_signals = OrderbookSignals(
            market_id="test_market_id",
            outcome_id="test_outcome_id",
            timestamp=datetime.utcnow(),
            spread_pct=2.0,
            imbalance_ratio=1.5,
            total_depth=Decimal("5000"),
            buy_pressure=0.7,
            sell_pressure=0.3,
            net_flow=0.4,
            informed_score=0.8,
            large_order_count=3,
            signal_strength=0.6,
            confidence=0.7
        )
        
        # Hidden orders on BUY side (aligned with flow)
        hidden_orders = [
            HiddenOrderSignal(
                market_id="test_market_id",
                outcome_id="test_outcome_id",
                timestamp=datetime.utcnow(),
                side="BID",
                estimated_size=Decimal("1000"),
                confidence=0.8,
                indicators={},
                price_level=Decimal("0.48")
            )
        ]
        
        mock_orderbook_analyzer.analyze_order_book.return_value = ob_signals
        mock_orderbook_analyzer.detect_hidden_orders.return_value = hidden_orders
        
        result = strategy.generate_signal(strategy_context, market_data)
        
        # Should generate signal with boosted confidence
        assert len(result.signals) == 1
        signal = result.signals[0]
        assert signal.direction == "BUY"
        assert signal.confidence > 0.7  # Boosted
        assert "Hidden orders detected" in str(result.metadata["reasoning"])
    
    def test_entry_rejected_low_informed_score(self, mock_orderbook_analyzer, strategy_context, market_data):
        """Test entry rejected due to low informed score."""
        strategy = InformedFlowFollowingStrategy(orderbook_analyzer=mock_orderbook_analyzer)
        
        ob_signals = OrderbookSignals(
            market_id="test_market_id",
            outcome_id="test_outcome_id",
            timestamp=datetime.utcnow(),
            spread_pct=2.0,
            imbalance_ratio=1.5,
            total_depth=Decimal("5000"),
            buy_pressure=0.7,
            sell_pressure=0.3,
            net_flow=0.4,
            informed_score=0.5,  # Low (<0.7)
            large_order_count=3,
            signal_strength=0.6,
            confidence=0.7
        )
        
        mock_orderbook_analyzer.analyze_order_book.return_value = ob_signals
        mock_orderbook_analyzer.detect_hidden_orders.return_value = []
        
        result = strategy.generate_signal(strategy_context, market_data)
        
        # Should NOT generate signal
        assert len(result.signals) == 0
        assert "Informed score too low" in str(result.metadata["reasoning"])
    
    def test_exit_informed_score_drops(self, mock_orderbook_analyzer, strategy_context, market_data):
        """Test exit when informed score drops."""
        strategy = InformedFlowFollowingStrategy(orderbook_analyzer=mock_orderbook_analyzer)
        
        # First create active position
        entry_signals = OrderbookSignals(
            market_id="test_market_id",
            outcome_id="test_outcome_id",
            timestamp=datetime.utcnow(),
            spread_pct=2.0,
            imbalance_ratio=1.5,
            total_depth=Decimal("5000"),
            buy_pressure=0.7,
            sell_pressure=0.3,
            net_flow=0.4,
            informed_score=0.8,
            large_order_count=3,
            signal_strength=0.6,
            confidence=0.7
        )
        
        mock_orderbook_analyzer.analyze_order_book.return_value = entry_signals
        mock_orderbook_analyzer.detect_hidden_orders.return_value = []
        
        # Generate entry
        entry_result = strategy.generate_signal(strategy_context, market_data)
        assert len(entry_result.signals) == 1
        
        # Now informed score drops
        exit_signals = OrderbookSignals(
            market_id="test_market_id",
            outcome_id="test_outcome_id",
            timestamp=datetime.utcnow(),
            spread_pct=2.0,
            imbalance_ratio=1.5,
            total_depth=Decimal("5000"),
            buy_pressure=0.5,
            sell_pressure=0.5,
            net_flow=0.0,
            informed_score=0.3,  # Dropped below 0.5
            large_order_count=1,
            signal_strength=0.0,
            confidence=0.5
        )
        
        mock_orderbook_analyzer.analyze_order_book.return_value = exit_signals
        
        # Generate exit
        exit_result = strategy.generate_signal(strategy_context, market_data)
        
        assert len(exit_result.signals) == 1
        exit_signal = exit_result.signals[0]
        assert exit_signal.direction == "SELL"  # Close BUY position
        assert "Informed score dropped" in str(exit_result.metadata["reasoning"])


class TestMicrostructureSignalDataclass:
    """Test MicrostructureSignal dataclass."""
    
    def test_microstructure_signal_creation(self):
        """Test MicrostructureSignal creation."""
        signal = Signal(
            market_id="test",
            outcome_id="test",
            direction="BUY",
            confidence=0.8,
            strategy_name="test_strategy",
            timestamp=datetime.utcnow()
        )
        
        ob_signals = OrderbookSignals(
            market_id="test",
            outcome_id="test",
            timestamp=datetime.utcnow(),
            spread_pct=2.0,
            imbalance_ratio=1.5,
            total_depth=Decimal("5000"),
            buy_pressure=0.7,
            sell_pressure=0.3,
            net_flow=0.4,
            informed_score=0.8,
            large_order_count=3,
            signal_strength=0.6,
            confidence=0.7
        )
        
        micro_signal = MicrostructureSignal(
            signal=signal,
            microstructure_signals=ob_signals,
            liquidity_events=[],
            toxicity=None,
            hidden_orders=[],
            reasoning=["Test reasoning"]
        )
        
        assert micro_signal.signal.direction == "BUY"
        assert micro_signal.microstructure_signals.informed_score == 0.8
        assert len(micro_signal.reasoning) == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
