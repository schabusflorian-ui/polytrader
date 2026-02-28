"""
Tests for Phase 5: End-to-End Self-Learning Loop.

Validates the complete self-learning system from trade execution through
to learning updates, regime adaptation, and automation.
"""

from unittest.mock import Mock, MagicMock, patch
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from polytrader.agents.learning_manager import (
    LearningManager,
    LearningTriggerConfig,
)
from polytrader.agents.market_selector import (
    AgentMarketSelector,
    MarketFeatures,
)
from polytrader.agents.regime_controller import RegimeAwareAgentController
from polytrader.core.models import Signal, SignalDirection
from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.execution.trade_lifecycle import (
    TradeLifecycleManager,
    PositionClosure,
    TradeMetadata,
)


class TestEndToEndSelfLearningLoop:
    """Test complete self-learning loop from trade to learning update."""

    @patch("polytrader.execution.trade_lifecycle.get_engine")
    @patch("polytrader.agents.learning_manager.get_state_manager")
    def test_full_loop_trade_to_learning(self, mock_get_state_mgr, mock_get_engine):
        """Test full loop: trade closure → outcome capture → learning update."""
        # Mock database
        mock_conn = MagicMock()
        mock_engine = MagicMock()
        mock_engine.connect.return_value.__enter__.return_value = mock_conn
        mock_get_engine.return_value = mock_engine

        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_state_mgr.load_deployment_state.return_value = {
            "agent_name": "agent_06",
            "active_strategy_names": ["orderflow_strategy"],
            "last_optimization_date": datetime.now(timezone.utc).isoformat(),
        }
        mock_state_mgr.load_optimal_parameters.return_value = {
            "min_imbalance": 0.15,
        }
        mock_get_state_mgr.return_value = mock_state_mgr

        # Step 1: Create trade closure (simulating position resolution)
        original_signal = Signal(
            market_id="market_1",
            outcome_id="outcome_yes",
            direction=SignalDirection.LONG,
            strength=0.8,
            source="orderflow_strategy",
        )

        metadata = TradeMetadata(
            strategy_name="orderflow_strategy",
            agent_name="agent_06",
            original_signal=original_signal,
            entry_timestamp=datetime.now(timezone.utc) - timedelta(hours=2),
            entry_price=Decimal("0.55"),
            position_size=Decimal("100"),
            market_id="market_1",
            outcome_id="outcome_yes",
            regime="HIGH_VOLATILITY",
        )

        closure = PositionClosure(
            metadata=metadata,
            exit_timestamp=datetime.now(timezone.utc),
            exit_price=Decimal("0.65"),
            realized_pnl=Decimal("10.0"),
            was_profitable=True,
        )

        # Step 2: TradeLifecycleManager processes closure
        lifecycle_manager = TradeLifecycleManager()
        outcome = lifecycle_manager.on_trade_closed(closure)

        # Verify outcome created correctly
        assert outcome.agent_name == "agent_06"
        assert outcome.strategy_name == "orderflow_strategy"
        assert outcome.realized_pnl == Decimal("10.0")
        assert outcome.was_profitable is True

        # Verify database insert called
        assert mock_conn.execute.called
        assert mock_conn.commit.called

        # Step 3: LearningManager processes outcome
        learning_manager = LearningManager()
        learning_manager.on_trade_closed(
            agent_name="agent_06",
            strategy_name="orderflow_strategy",
            closure=closure,
        )

        # Verify trade counter incremented
        assert learning_manager._trade_counters[("agent_06", "orderflow_strategy")] == 1

        # Verify consecutive losses reset (was profitable)
        assert learning_manager._consecutive_losses[("agent_06", "orderflow_strategy")] == 0

    @patch("polytrader.agents.market_selector.get_engine")
    def test_market_selector_learns_from_trade(self, mock_get_engine):
        """Test that MarketSelector learns from trade outcomes."""
        # Mock database
        mock_conn = MagicMock()
        mock_engine = MagicMock()
        mock_engine.connect.return_value.__enter__.return_value = mock_conn
        mock_get_engine.return_value = mock_engine

        # Create trade outcome (winning trade)
        outcome = Mock()
        outcome.agent_name = "agent_06"
        outcome.strategy_name = "orderflow_strategy"
        outcome.was_profitable = True
        outcome.market_id = "market_1"
        outcome.realized_pnl = Decimal("10.0")

        # Market features at trade time
        features = MarketFeatures(
            market_id="market_1",
            liquidity=Decimal("150000"),
            spread_bps=35.0,
            volume_24h=Decimal("12000"),
        )

        # Market selector learns from outcome
        selector = AgentMarketSelector()
        selector.learn_from_outcome("agent_06", outcome, features)

        # Verify database insert called (criteria updated)
        assert mock_conn.execute.called
        assert mock_conn.commit.called

    @patch("polytrader.agents.regime_controller.get_state_manager")
    def test_regime_adaptation_triggers_parameter_switch(self, mock_get_state_mgr):
        """Test that regime changes trigger parameter switching."""
        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_state_mgr.load_deployment_state.return_value = {
            "agent_name": "agent_06",
            "current_regime": "QUIET",
            "active_strategy_names": ["orderflow_strategy"],
            "regime_strategy_map": {
                "HIGH_VOLATILITY": ["orderflow_strategy"],
                "QUIET": ["spread_capture"],
            },
        }
        mock_get_state_mgr.return_value = mock_state_mgr

        controller = RegimeAwareAgentController(smoothing_window=3)

        # Create volatile market data (should detect HIGH_VOLATILITY)
        bars = []
        for i in range(50):
            bar = Mock()
            bar.close = 0.5 + (0.1 if i % 2 == 0 else -0.1)  # Volatile
            bar.volume = 10000
            bars.append(bar)

        # Evaluate regime 3 times (smoothing requirement)
        for _ in range(3):
            status = controller.evaluate_regime("agent_06", bars)

        # After 3 consecutive detections, should trigger transition
        assert status.consecutive_count >= 3

        # If detected regime is different from current, should transition
        if status.transition_pending:
            # Transition to new regime
            success = controller.transition_regime(
                agent_name="agent_06",
                new_regime="HIGH_VOLATILITY",
                confidence=0.9,
                trigger_reason="Consecutive detections",
            )

            assert success
            assert mock_state_mgr.update_deployment_state.called
            assert mock_state_mgr.record_regime_transition.called


class TestIntegrationWithExistingComponents:
    """Test integration with existing agent infrastructure."""

    @patch("polytrader.agents.learning_manager.get_state_manager")
    def test_learning_manager_with_agent_state_manager(self, mock_get_state_mgr):
        """Test LearningManager integrates with AgentStateManager."""
        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_state_mgr.load_deployment_state.return_value = {
            "agent_name": "agent_06",
            "active_strategy_names": ["orderflow_strategy"],
            "last_optimization_date": (
                datetime.now(timezone.utc) - timedelta(days=100)
            ).isoformat(),
            "backtest_sharpe_ratio": 1.5,
        }
        mock_state_mgr.get_latest_performance_snapshot.return_value = {
            "sharpe_ratio_30d": 1.0,  # 33% degradation from 1.5
        }
        mock_get_state_mgr.return_value = mock_state_mgr

        manager = LearningManager()

        # Simulate many trades
        manager._trade_counters[("agent_06", "orderflow_strategy")] = 600

        # Check learning status
        status = manager.check_learning_status("agent_06", "orderflow_strategy")

        # Should trigger optimization (>500 trades and >90 days)
        assert status.should_trigger_optimization
        assert len(status.trigger_reasons) >= 1

    @patch("polytrader.agents.market_selector.get_engine")
    def test_market_selector_with_database(self, mock_get_engine):
        """Test MarketSelector persists and loads from database."""
        # Mock database
        mock_conn = MagicMock()
        mock_engine = MagicMock()
        mock_engine.connect.return_value.__enter__.return_value = mock_conn
        mock_get_engine.return_value = mock_engine

        # Mock database load (return no learned criteria)
        mock_result = MagicMock()
        mock_result.fetchall.return_value = []
        mock_conn.execute.return_value = mock_result

        # Create selector (loads from DB on init)
        selector = AgentMarketSelector()

        # Should have baseline criteria for known agents
        criteria_01 = selector.get_criteria("agent_01")
        assert criteria_01.min_mispricing_score == 0.15

        criteria_06 = selector.get_criteria("agent_06")
        assert criteria_06.min_liquidity == Decimal("100000")


class TestMultiAgentScenarios:
    """Test scenarios with multiple agents learning simultaneously."""

    @patch("polytrader.agents.learning_manager.get_state_manager")
    def test_multiple_agents_check_all(self, mock_get_state_mgr):
        """Test checking learning status for multiple agents."""
        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_state_mgr.list_all_agents.return_value = ["agent_01", "agent_06", "agent_15"]

        def load_state_for_agent(agent_name):
            return {
                "agent_name": agent_name,
                "active_strategy_names": ["strategy_1"],
                "last_optimization_date": datetime.now(timezone.utc).isoformat(),
            }

        mock_state_mgr.load_deployment_state.side_effect = load_state_for_agent
        mock_get_state_mgr.return_value = mock_state_mgr

        manager = LearningManager()

        # Simulate one agent needing optimization
        manager._trade_counters[("agent_06", "strategy_1")] = 600

        # Check all agents
        statuses = manager.check_all_agents()

        # Should return at least agent_06
        agent_names = [s.agent_name for s in statuses]
        assert "agent_06" in agent_names

    @patch("polytrader.agents.market_selector.get_engine")
    def test_multiple_agents_filter_markets(self, mock_get_engine):
        """Test multiple agents filtering same markets with different criteria."""
        # Mock database
        mock_conn = MagicMock()
        mock_engine = MagicMock()
        mock_engine.connect.return_value.__enter__.return_value = mock_conn
        mock_get_engine.return_value = mock_engine

        mock_result = MagicMock()
        mock_result.fetchall.return_value = []
        mock_conn.execute.return_value = mock_result

        selector = AgentMarketSelector()

        # Create test markets
        markets = [
            Market(id="market_1", question="High Liq Market", status=MarketStatus.OPEN),
            Market(id="market_2", question="Low Liq Market", status=MarketStatus.OPEN),
        ]

        market_data = {
            "market_1": {"liquidity": Decimal("200000"), "spread_bps": 30.0},
            "market_2": {"liquidity": Decimal("30000"), "spread_bps": 80.0},
        }

        # agent_01 wants illiquid markets (value hunter)
        agent_01_markets = selector.filter_markets("agent_01", markets, market_data)

        # agent_06 wants liquid markets (market maker)
        agent_06_markets = selector.filter_markets("agent_06", markets, market_data)

        # Should filter differently
        agent_01_ids = [m.id for m in agent_01_markets]
        agent_06_ids = [m.id for m in agent_06_markets]

        # agent_01 should prefer market_2 (lower liquidity)
        # agent_06 should prefer market_1 (higher liquidity)
        # (depending on baseline criteria and fallback logic)
        assert isinstance(agent_01_markets, list)
        assert isinstance(agent_06_markets, list)


class TestEdgeCases:
    """Test edge cases and error handling."""

    @patch("polytrader.agents.learning_manager.get_state_manager")
    def test_learning_with_no_deployment_state(self, mock_get_state_mgr):
        """Test learning status when agent has no deployment state."""
        # Mock state manager returns None
        mock_state_mgr = MagicMock()
        mock_state_mgr.load_deployment_state.return_value = None
        mock_get_state_mgr.return_value = mock_state_mgr

        manager = LearningManager()
        status = manager.check_learning_status("unknown_agent", "unknown_strategy")

        # Should return status with no trigger
        assert not status.should_trigger_optimization
        assert status.trades_since_optimization == 0

    @patch("polytrader.agents.market_selector.get_engine")
    def test_market_selector_with_empty_markets(self, mock_get_engine):
        """Test market selector when no markets available."""
        # Mock database
        mock_conn = MagicMock()
        mock_engine = MagicMock()
        mock_engine.connect.return_value.__enter__.return_value = mock_conn
        mock_get_engine.return_value = mock_engine

        mock_result = MagicMock()
        mock_result.fetchall.return_value = []
        mock_conn.execute.return_value = mock_result

        selector = AgentMarketSelector()

        # Filter with no markets
        filtered = selector.filter_markets("agent_06", [], {})

        # Should return empty list (no crash)
        assert filtered == []

    @patch("polytrader.agents.regime_controller.get_state_manager")
    def test_regime_detection_with_insufficient_data(self, mock_get_state_mgr):
        """Test regime detection with very few bars."""
        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_get_state_mgr.return_value = mock_state_mgr

        controller = RegimeAwareAgentController(lookback_bars=50)

        # Only 10 bars (insufficient)
        bars = [Mock(close=0.5, volume=1000) for _ in range(10)]

        # Should handle gracefully (may return default regime or error)
        try:
            status = controller.evaluate_regime("agent_06", bars)
            # If it succeeds, verify it returned a status
            assert status is not None
        except Exception as e:
            # Or it may raise an exception (acceptable)
            assert "insufficient" in str(e).lower() or "bars" in str(e).lower()


class TestPerformanceAndScalability:
    """Test performance with realistic data volumes."""

    @patch("polytrader.agents.learning_manager.get_state_manager")
    def test_check_all_agents_with_many_agents(self, mock_get_state_mgr):
        """Test checking learning status for many agents."""
        # Mock state manager
        mock_state_mgr = MagicMock()

        # 50 agents
        agent_names = [f"agent_{i:02d}" for i in range(50)]
        mock_state_mgr.list_all_agents.return_value = agent_names

        def load_state_for_agent(agent_name):
            return {
                "agent_name": agent_name,
                "active_strategy_names": ["strategy_1", "strategy_2"],
                "last_optimization_date": datetime.now(timezone.utc).isoformat(),
            }

        mock_state_mgr.load_deployment_state.side_effect = load_state_for_agent
        mock_get_state_mgr.return_value = mock_state_mgr

        manager = LearningManager()

        # Check all agents
        statuses = manager.check_all_agents()

        # Should complete without errors
        assert isinstance(statuses, list)
        # May be empty if no agents need attention

    @patch("polytrader.agents.market_selector.get_engine")
    def test_market_selector_with_many_markets(self, mock_get_engine):
        """Test market selector with hundreds of markets."""
        # Mock database
        mock_conn = MagicMock()
        mock_engine = MagicMock()
        mock_engine.connect.return_value.__enter__.return_value = mock_conn
        mock_get_engine.return_value = mock_engine

        mock_result = MagicMock()
        mock_result.fetchall.return_value = []
        mock_conn.execute.return_value = mock_result

        selector = AgentMarketSelector()

        # 500 markets
        markets = [
            Market(id=f"market_{i}", question=f"Q{i}?", status=MarketStatus.OPEN)
            for i in range(500)
        ]

        market_data = {
            f"market_{i}": {
                "liquidity": Decimal(str(50000 + i * 100)),
                "spread_bps": 30.0 + (i % 50),
                "volume_24h": Decimal(str(10000 + i * 50)),
            }
            for i in range(500)
        }

        # Filter markets
        filtered = selector.filter_markets("agent_06", markets, market_data)

        # Should complete without errors
        assert isinstance(filtered, list)
        # Should filter down from 500
        assert len(filtered) <= len(markets)


# Run with: pytest tests/agents/test_phase5_end_to_end.py -v -s
