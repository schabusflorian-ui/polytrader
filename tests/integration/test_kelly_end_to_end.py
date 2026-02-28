"""
Integration tests for Kelly engine end-to-end flow.

Tests the complete integration:
1. Signal generation → 2. Integrated evaluation → 3. Kelly sizing → 4. Order creation → 5. Settlement
"""

import os
from decimal import Decimal
from datetime import datetime, timezone
from unittest.mock import Mock, MagicMock, patch

import pytest

from polytrader.core.models import Signal, Position, Order
from polytrader.core.models_polymarket import Market, Outcome, OrderbookSnapshot
from polytrader.core.types import SignalDirection, OrderSide, OrderType
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.signal_aggregator import AggregatedSignal

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db



class TestKellyEndToEndIntegration:
    """Integration tests for complete Kelly flow."""

    @pytest.fixture
    def sample_market(self):
        """Create a sample market."""
        return Market(
            id="test_market_001",
            question="Will Bitcoin reach $100k by EOY?",
            slug="btc-100k-eoy",
            outcomes=[],
            status="open",  # Changed from 'active' to 'open'
            volume=Decimal("50000"),
            liquidity=Decimal("10000"),
            end_date=datetime(2026, 12, 31),
        )

    @pytest.fixture
    def sample_outcome(self):
        """Create a sample outcome."""
        return Outcome(
            id="test_outcome_yes",
            market_id="test_market_001",
            name="Yes",
            price=Decimal("0.60"),
            resolved_price=None,
            is_winning=None,
        )

    @pytest.fixture
    def sample_orderbook(self, sample_market, sample_outcome):
        """Create a sample orderbook snapshot."""
        return OrderbookSnapshot(
            market_id=sample_market.id,
            outcome_id=sample_outcome.id,
            timestamp=datetime.now(timezone.utc),
            bids=[
                {"price": Decimal("0.60"), "size": Decimal("1000")},
                {"price": Decimal("0.59"), "size": Decimal("2000")},
                {"price": Decimal("0.58"), "size": Decimal("3000")},
            ],
            asks=[
                {"price": Decimal("0.61"), "size": Decimal("1000")},
                {"price": Decimal("0.62"), "size": Decimal("2000")},
                {"price": Decimal("0.63"), "size": Decimal("3000")},
            ],
            spread=Decimal("0.01"),
        )

    @pytest.fixture
    def strategy_result_with_orderbook(self, sample_market, sample_orderbook):
        """Create a strategy result with market data including orderbook."""
        market_data = MarketData(
            market=sample_market,
            orderbook=sample_orderbook,
        )
        
        return StrategyResult(
            strategy_name="test_strategy",
            signals=[
                Signal(
                    market_id=sample_market.id,
                    outcome_id="test_outcome_yes",
                    direction=SignalDirection.LONG,
                    strength=0.8,
                    source="test_strategy",
                )
            ],
            confidence=0.75,
            market_conditions={"volatility": "normal"},
            metadata={"test": "data"},
            timestamp=datetime.now(timezone.utc),
            market_data=market_data,  # Include market data with orderbook
        )

    def test_feature_flag_enables_kelly_engine(self):
        """Test that USE_KELLY_BET_SIZING feature flag enables Kelly engine."""
        # Set feature flag
        os.environ["USE_KELLY_BET_SIZING"] = "true"
        
        try:
            from polytrader.signals.polymarket.trade_planner import TradePlanner
            
            # Mock database to avoid DB dependency
            with patch("polytrader.signals.polymarket.trade_planner.get_database"):
                planner = TradePlanner(use_new_framework=True)
                
                # Kelly engine should be initialized
                assert planner.signal_to_order.bet_sizing_engine is not None
                
        finally:
            os.environ.pop("USE_KELLY_BET_SIZING", None)

    def test_feature_flag_disables_kelly_engine(self):
        """Test that Kelly engine is disabled when feature flag is false."""
        # Set feature flag to false
        os.environ["USE_KELLY_BET_SIZING"] = "false"
        
        try:
            from polytrader.signals.polymarket.trade_planner import TradePlanner
            
            # Mock database to avoid DB dependency
            with patch("polytrader.signals.polymarket.trade_planner.get_database"):
                planner = TradePlanner(use_new_framework=True)
                
                # Kelly engine should be None
                assert planner.signal_to_order.bet_sizing_engine is None
                
        finally:
            os.environ.pop("USE_KELLY_BET_SIZING", None)

    def test_orderbook_flows_to_kelly_engine(
        self,
        sample_market,
        sample_outcome,
        sample_orderbook,
        strategy_result_with_orderbook,
    ):
        """Test that orderbook data flows from strategy result to Kelly engine."""
        from polytrader.signals.polymarket.signal_to_order import SignalToOrderPipeline
        from polytrader.signals.polymarket.integrated_strategy_evaluator import IntegratedStrategyEvaluator
        from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
        from polytrader.risk.polymarket.kelly.config import KellyConfig
        from polytrader.risk.polymarket.edge_calculator import EdgeCalculator
        
        # Create Kelly engine
        kelly_config = KellyConfig()
        mock_risk_manager = Mock()
        mock_performance_tracker = Mock()
        
        kelly_engine = KellyBetSizingEngine(
            config=kelly_config,
            risk_manager=mock_risk_manager,
            performance_tracker=mock_performance_tracker,
        )
        
        # Create integrated evaluator
        integrated_evaluator = IntegratedStrategyEvaluator(
            edge_calculator=EdgeCalculator(min_edge_threshold=0.05),
            kelly_engine=kelly_engine,
            performance_tracker=mock_performance_tracker,
            min_edge_threshold=0.05,
            min_confidence_score=0.6,
        )
        
        # Create signal-to-order pipeline
        pipeline = SignalToOrderPipeline(
            bet_sizing_engine=kelly_engine,
            risk_manager=mock_risk_manager,
            integrated_evaluator=integrated_evaluator,
            use_integrated_evaluation=True,
        )
        
        # Create aggregated signal
        signal = AggregatedSignal(
            market_id=sample_market.id,
            outcome_id=sample_outcome.id,
            direction=SignalDirection.LONG,
            strength=0.8,
            # Note: source_signals removed as it's not part of AggregatedSignal
            strategy_name="test_strategy",
            market_context={},
            timestamp=datetime.now(timezone.utc),
        )
        
        # Mock risk manager validation
        mock_risk_manager.validate_order_size.return_value = True
        
        # Process signal
        order = pipeline.process_signal(
            signal=signal,
            account_equity=10000.0,
            current_positions={},
            market=sample_market,
            entry_price=0.60,
            strategy_result=strategy_result_with_orderbook,
        )
        
        # Order should be created (not None)
        assert order is not None
        assert isinstance(order, Order)
        assert order.market_id == sample_market.id
        assert order.outcome_id == sample_outcome.id

    def test_bet_settlement_updates_kelly_engine(self, sample_market, sample_outcome):
        """Test that bet settlements update Kelly engine state."""
        from polytrader.execution.polymarket.resolution_monitor import ResolutionMonitor
        from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
        from polytrader.risk.polymarket.kelly.config import KellyConfig
        
        # Create Kelly engine
        kelly_config = KellyConfig()
        mock_risk_manager = Mock()
        mock_performance_tracker = Mock()
        
        kelly_engine = KellyBetSizingEngine(
            config=kelly_config,
            risk_manager=mock_risk_manager,
            performance_tracker=mock_performance_tracker,
        )
        
        # Spy on update_bet_settlement
        original_update = kelly_engine.update_bet_settlement
        kelly_engine.update_bet_settlement = Mock(side_effect=original_update)
        
        # Create resolution monitor with Kelly engine
        mock_database = Mock()
        mock_gamma_client = Mock()
        
        resolution_monitor = ResolutionMonitor(
            database=mock_database,
            gamma_client=mock_gamma_client,
            kelly_engine=kelly_engine,
        )
        
        # Mock database session and repositories
        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        
        # Mock position repository
        mock_position_repo = Mock()
        
        # Create mock position
        mock_position = Mock()
        mock_position.outcome_id = sample_outcome.id
        mock_position.entry_price = Decimal("0.55")
        mock_position.outcome_token_quantity = Decimal("100")
        mock_position.id = "pos_001"
        
        mock_position_repo.get_by_market.return_value = [mock_position]
        
        # Mock outcome repository
        mock_outcome_repo = Mock()
        mock_outcome = Mock()
        mock_outcome.id = sample_outcome.id
        mock_outcome.is_winning = True
        mock_outcome_repo.get.return_value = mock_outcome
        mock_outcome_repo.get_by_market.return_value = [mock_outcome]
        
        # Patch repository creation
        with patch("polytrader.execution.polymarket.resolution_monitor.PositionRepository", return_value=mock_position_repo):
            with patch("polytrader.execution.polymarket.resolution_monitor.OutcomeRepository", return_value=mock_outcome_repo):
                # Call settlement
                resolution_monitor._settle_positions(sample_market.id, sample_outcome.id)
                
                # Verify Kelly engine was notified
                kelly_engine.update_bet_settlement.assert_called_once()
                
                # Verify call arguments
                call_args = kelly_engine.update_bet_settlement.call_args
                assert call_args[1]["bet_id"] == f"{sample_market.id}_{sample_outcome.id}"
                assert call_args[1]["was_profitable"] is True
                assert call_args[1]["closing_price"] == Decimal("1.0")

    def test_kelly_metrics_are_collected(self):
        """Test that Kelly engine collects metrics during sizing."""
        from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
        from polytrader.risk.polymarket.kelly.config import KellyConfig
        from polytrader.risk.polymarket.bet_sizing_interface import BetSizingRequest
        from polytrader.core.models import Signal
        from polytrader.core.models_polymarket import Market
        
        # Create Kelly engine
        kelly_config = KellyConfig()
        mock_risk_manager = Mock()
        mock_performance_tracker = Mock()
        
        kelly_engine = KellyBetSizingEngine(
            config=kelly_config,
            risk_manager=mock_risk_manager,
            performance_tracker=mock_performance_tracker,
        )
        
        # Create bet sizing request
        market = Market(
            id="test_market",
            question="Test?",
            slug="test",
            outcomes=[],
            status="open",  # Changed from 'active' to 'open'
            volume=Decimal("10000"),
            liquidity=Decimal("5000"),
        )
        
        signal = Signal(
            market_id="test_market",
            outcome_id="test_outcome",
            direction=SignalDirection.LONG,
            strength=0.8,
            source="test",
        )
        
        request = BetSizingRequest(
            signal=signal,
            strategy_confidence=0.75,
            account_equity=Decimal("10000"),
            market=market,
            current_positions={},
            entry_price=Decimal("0.60"),
            win_probability=0.70,
        )
        
        # Calculate position size
        result = kelly_engine.calculate_position_size(request)
        
        # Verify result has metrics
        assert result.kelly_fraction is not None
        assert result.risk_metrics is not None
        assert "edge_after_fees" in result.risk_metrics
        
        # Verify metrics are collected
        metrics_collector = kelly_engine.get_metrics()
        recent_metrics = metrics_collector.get_recent_metrics(limit=1)
        
        assert len(recent_metrics) > 0
        assert recent_metrics[0].kelly_fraction == result.kelly_fraction


class TestKellyPortfolioOptimization:
    """Integration tests for portfolio-level Kelly optimization."""

    def test_portfolio_batch_processing_placeholder(self):
        """Placeholder test for portfolio batch processing.
        
        This will be implemented when batch processing is added to SignalToOrderPipeline.
        """
        # TODO: Implement when process_signals_batch is added
        pass

    def test_correlation_aware_sizing_placeholder(self):
        """Placeholder test for correlation-aware sizing.
        
        This will verify that correlated bets result in reduced position sizes.
        """
        # TODO: Implement correlation test
        pass


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
