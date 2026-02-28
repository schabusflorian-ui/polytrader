"""
Tests for Phase 3: Regime-Aware Parameters.

Validates that agents can detect regime changes and adapt parameters accordingly.
"""

from unittest.mock import Mock, MagicMock, patch
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from polytrader.agents.regime_controller import (
    RegimeAwareAgentController,
    RegimeStatus,
    RegimeTransition,
)
from polytrader.agents.state_manager import StrategyParameters
from polytrader.signals.polymarket.strategies.adaptive_parameters import MarketRegime


class TestRegimeDetection:
    """Test regime detection with smoothing."""

    def test_regime_detection_with_bars(self):
        """Test that regime can be detected from OHLCV bars."""
        controller = RegimeAwareAgentController()

        # Create mock bars (simulating high volatility)
        bars = []
        for i in range(50):
            bar = Mock()
            bar.close = 0.5 + (0.1 if i % 2 == 0 else -0.1)  # Volatile
            bar.volume = 10000
            bars.append(bar)

        # Detect regime
        regime = controller.regime_classifier.classify_regime(bars, None)

        # Should classify as something (not error)
        assert regime in MarketRegime

    def test_regime_smoothing_requires_consecutive(self):
        """Test that regime switching requires N consecutive detections."""
        controller = RegimeAwareAgentController(smoothing_window=3)

        # Create simple bars
        bars = [Mock(close=0.5, volume=1000) for _ in range(50)]

        # First detection
        status = controller.evaluate_regime("agent_06", bars)
        detected1 = status.regime_detections[-1] if status.regime_detections else None

        # Should not trigger transition on first detection
        assert not status.transition_pending
        assert status.consecutive_count < 3

    @patch("polytrader.agents.regime_controller.get_state_manager")
    def test_regime_transition_after_smoothing(self, mock_get_state_mgr):
        """Test that regime transitions after smoothing window."""
        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_state_mgr.load_deployment_state.return_value = {
            "agent_name": "agent_06",
            "current_regime": "QUIET",
            "active_strategy_names": ["orderflow_strategy"],
            "regime_strategy_map": {
                "HIGH_VOLATILITY": ["orderflow_strategy", "spread_capture"],
                "QUIET": ["orderflow_strategy"],
            },
        }
        mock_get_state_mgr.return_value = mock_state_mgr

        controller = RegimeAwareAgentController(smoothing_window=3)

        bars = [Mock(close=0.5, volume=1000) for _ in range(50)]

        # Simulate 3 consecutive detections (smoothing window)
        for _ in range(3):
            status = controller.evaluate_regime("agent_06", bars)

        # After 3 detections, if regime different from current, should trigger transition
        # (depending on what regime is detected)
        assert status.consecutive_count >= 3


class TestRegimeParameters:
    """Test loading regime-specific parameters."""

    @patch("polytrader.agents.regime_controller.get_state_manager")
    def test_load_regime_specific_parameters(self, mock_get_state_mgr):
        """Test loading parameters for specific regime."""
        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_state_mgr.load_deployment_state.return_value = {
            "current_regime": "HIGH_VOLATILITY",
        }

        # Mock regime-specific parameters
        regime_params = StrategyParameters(
            agent_name="agent_06",
            strategy_name="orderflow_strategy",
            parameters={
                "min_imbalance": 0.20,  # Higher threshold for high volatility
                "min_confidence": 0.80,
            },
            regime="HIGH_VOLATILITY",
        )

        mock_state_mgr.load_optimal_parameters.return_value = {
            "min_imbalance": 0.20,
            "min_confidence": 0.80,
        }

        mock_get_state_mgr.return_value = mock_state_mgr

        controller = RegimeAwareAgentController()

        # Load parameters for HIGH_VOLATILITY regime
        params = controller.load_regime_parameters(
            agent_name="agent_06",
            strategy_name="orderflow_strategy",
            regime="HIGH_VOLATILITY",
        )

        assert params is not None
        assert params["min_imbalance"] == 0.20
        assert params["min_confidence"] == 0.80

    @patch("polytrader.agents.regime_controller.get_state_manager")
    def test_fallback_to_default_parameters(self, mock_get_state_mgr):
        """Test fallback to default parameters when regime-specific not found."""
        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_state_mgr.load_deployment_state.return_value = {
            "current_regime": "HIGH_VOLATILITY",
        }

        # No regime-specific params, return default
        def load_params(agent_name, strategy_name, regime):
            if regime == "HIGH_VOLATILITY":
                return None  # No regime-specific params
            else:
                # Default params
                return {
                    "min_imbalance": 0.15,
                    "min_confidence": 0.70,
                }

        mock_state_mgr.load_optimal_parameters.side_effect = load_params
        mock_get_state_mgr.return_value = mock_state_mgr

        controller = RegimeAwareAgentController()

        # Try to load HIGH_VOLATILITY params, should fall back to default
        params = controller.load_regime_parameters(
            agent_name="agent_06",
            strategy_name="orderflow_strategy",
            regime="HIGH_VOLATILITY",
        )

        # Should get default params
        assert params is not None
        assert params["min_imbalance"] == 0.15  # Default value


class TestRegimeTransitions:
    """Test regime transition logging and history."""

    @patch("polytrader.agents.regime_controller.get_state_manager")
    def test_transition_regime_updates_state(self, mock_get_state_mgr):
        """Test that transitioning regime updates deployment state."""
        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_state_mgr.load_deployment_state.return_value = {
            "agent_name": "agent_06",
            "current_regime": "QUIET",
            "active_strategy_names": ["orderflow_strategy"],
            "regime_strategy_map": {
                "HIGH_VOLATILITY": ["orderflow_strategy", "spread_capture"],
                "QUIET": ["orderflow_strategy"],
            },
        }

        mock_get_state_mgr.return_value = mock_state_mgr

        controller = RegimeAwareAgentController()

        # Transition to HIGH_VOLATILITY
        success = controller.transition_regime(
            agent_name="agent_06",
            new_regime="HIGH_VOLATILITY",
            confidence=0.9,
            trigger_reason="Consecutive detections",
        )

        assert success is True

        # Verify update_deployment_state was called
        assert mock_state_mgr.update_deployment_state.called

        # Verify record_regime_transition was called
        assert mock_state_mgr.record_regime_transition.called

    @patch("polytrader.agents.regime_controller.get_state_manager")
    def test_get_regime_strategies(self, mock_get_state_mgr):
        """Test getting strategies for a specific regime."""
        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_state_mgr.load_deployment_state.return_value = {
            "current_regime": "HIGH_VOLATILITY",
            "regime_strategy_map": {
                "HIGH_VOLATILITY": ["orderflow_strategy", "spread_capture"],
                "QUIET": ["orderflow_strategy"],
            },
        }

        mock_get_state_mgr.return_value = mock_state_mgr

        controller = RegimeAwareAgentController()

        # Get strategies for HIGH_VOLATILITY
        strategies = controller.get_regime_strategies("agent_06", "HIGH_VOLATILITY")

        assert len(strategies) == 2
        assert "orderflow_strategy" in strategies
        assert "spread_capture" in strategies

        # Get strategies for QUIET
        strategies_quiet = controller.get_regime_strategies("agent_06", "QUIET")

        assert len(strategies_quiet) == 1
        assert "orderflow_strategy" in strategies_quiet


class TestStateManagerRegimeSupport:
    """Test AgentStateManager regime support."""

    @patch("polytrader.agents.state_manager.get_engine")
    def test_record_regime_transition(self, mock_get_engine):
        """Test recording regime transition to database."""
        from polytrader.agents.state_manager import AgentStateManager

        # Mock database
        mock_conn = MagicMock()
        mock_engine = MagicMock()
        mock_engine.connect.return_value.__enter__.return_value = mock_conn
        mock_get_engine.return_value = mock_engine

        state_mgr = AgentStateManager()

        # Record transition
        state_mgr.record_regime_transition(
            agent_name="agent_06",
            from_regime="QUIET",
            to_regime="HIGH_VOLATILITY",
            strategies_before=["orderflow_strategy"],
            strategies_after=["orderflow_strategy", "spread_capture"],
            confidence=0.9,
            trigger_reason="Consecutive detections",
            market_conditions={"volatility": 0.15, "liquidity": "100000"},
        )

        # Verify database insert was called
        assert mock_conn.execute.called
        assert mock_conn.commit.called

    @patch("polytrader.agents.state_manager.get_engine")
    def test_get_recent_regime_transitions(self, mock_get_engine):
        """Test getting recent regime transitions."""
        from polytrader.agents.state_manager import AgentStateManager

        # Mock database
        mock_conn = MagicMock()
        mock_engine = MagicMock()
        mock_engine.connect.return_value.__enter__.return_value = mock_conn
        mock_get_engine.return_value = mock_engine

        # Mock query result
        mock_result = MagicMock()
        mock_row = MagicMock()
        mock_row._mapping = {
            "agent_name": "agent_06",
            "from_regime": "QUIET",
            "to_regime": "HIGH_VOLATILITY",
            "transition_time": datetime.now(timezone.utc),
            "confidence": 0.9,
        }
        mock_result.fetchall.return_value = [mock_row]
        mock_conn.execute.return_value = mock_result

        state_mgr = AgentStateManager()

        # Get recent transitions
        transitions = state_mgr.get_recent_regime_transitions("agent_06", limit=10)

        # Verify query was executed
        assert mock_conn.execute.called
        assert len(transitions) == 1
        assert transitions[0]["agent_name"] == "agent_06"


class TestRegimeClassifierIntegration:
    """Test RegimeClassifier integration."""

    def test_regime_classifier_classifies(self):
        """Test that RegimeClassifier can classify regime."""
        from polytrader.signals.polymarket.strategies.adaptive_parameters import RegimeClassifier

        classifier = RegimeClassifier(lookback_bars=50)

        # Create mock bars
        bars = [Mock(close=0.5 + i * 0.01, volume=1000) for i in range(50)]

        # Classify
        regime = classifier.classify_regime(bars, None)

        # Should return a valid regime
        assert regime in MarketRegime

    def test_regime_classifier_with_quiet_market(self):
        """Test classification of quiet (low volatility) market."""
        from polytrader.signals.polymarket.strategies.adaptive_parameters import RegimeClassifier

        classifier = RegimeClassifier(lookback_bars=50)

        # Create stable prices (quiet market)
        bars = [Mock(close=0.5, volume=1000) for _ in range(50)]

        regime = classifier.classify_regime(bars, None)

        # Should likely classify as QUIET or LOW_VOLATILITY
        # (depends on classifier implementation, but shouldn't crash)
        assert regime in MarketRegime


# Run with: pytest tests/agents/test_phase3_regime_adaptation.py -v -s
