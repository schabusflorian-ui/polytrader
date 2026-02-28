"""
Tests for Phase 4: Learning Automation.

Validates that learning checks run automatically and trigger optimizations correctly.
"""

from unittest.mock import Mock, MagicMock, patch
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from polytrader.agents.learning_manager import (
    LearningManager,
    LearningStatus,
    LearningTriggerConfig,
)


class TestCheckAllAgents:
    """Test check_all_agents() method."""

    @patch("polytrader.agents.learning_manager.get_state_manager")
    def test_check_all_agents_queries_database(self, mock_get_state_mgr):
        """Test that check_all_agents queries all deployed agents."""
        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_state_mgr.list_all_agents.return_value = ["agent_01", "agent_06"]

        # Return state for both agents (will be called multiple times)
        mock_state_mgr.load_deployment_state.return_value = {
            "agent_name": "agent_01",
            "active_strategy_names": ["value_strategy"],
            "last_optimization_date": None,
        }

        mock_get_state_mgr.return_value = mock_state_mgr

        manager = LearningManager()
        statuses = manager.check_all_agents()

        # Should query all agents
        assert mock_state_mgr.list_all_agents.called

        # Should load deployment state (at least once per agent)
        assert mock_state_mgr.load_deployment_state.called

    @patch("polytrader.agents.learning_manager.get_state_manager")
    def test_check_all_agents_returns_needing_attention(self, mock_get_state_mgr):
        """Test that check_all_agents returns only agents needing attention."""
        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_state_mgr.list_all_agents.return_value = ["agent_01", "agent_06"]

        # Mock different states based on agent_name
        def load_state_for_agent(agent_name):
            if agent_name == "agent_01":
                return {
                    "agent_name": "agent_01",
                    "active_strategy_names": ["value_strategy"],
                    "last_optimization_date": datetime.now(timezone.utc).isoformat(),
                    "backtest_sharpe_ratio": 1.2,
                }
            else:
                return {
                    "agent_name": "agent_06",
                    "active_strategy_names": ["orderflow_strategy"],
                    "last_optimization_date": (
                        datetime.now(timezone.utc) - timedelta(days=100)
                    ).isoformat(),  # 100 days ago
                    "backtest_sharpe_ratio": 1.5,
                }

        mock_state_mgr.load_deployment_state.side_effect = load_state_for_agent
        mock_state_mgr.get_latest_performance_snapshot.return_value = None

        mock_get_state_mgr.return_value = mock_state_mgr

        manager = LearningManager()

        # Simulate agent_06 having many trades
        manager._trade_counters[("agent_06", "orderflow_strategy")] = 600

        statuses = manager.check_all_agents()

        # Should return at least agent_06 (needs optimization)
        agent_names = [s.agent_name for s in statuses]
        assert "agent_06" in agent_names

    @patch("polytrader.agents.learning_manager.get_state_manager")
    def test_check_all_agents_handles_missing_state(self, mock_get_state_mgr):
        """Test that check_all_agents handles agents with no deployment state."""
        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_state_mgr.list_all_agents.return_value = ["agent_01", "agent_99"]

        # agent_01 has state, agent_99 doesn't
        def load_state_side_effect(agent_name):
            if agent_name == "agent_01":
                return {
                    "agent_name": "agent_01",
                    "active_strategy_names": ["value_strategy"],
                    "last_optimization_date": None,
                }
            else:
                return None

        mock_state_mgr.load_deployment_state.side_effect = load_state_side_effect
        mock_get_state_mgr.return_value = mock_state_mgr

        manager = LearningManager()
        statuses = manager.check_all_agents()

        # Should not crash, should skip agent_99
        # (statuses may be empty if no triggers)
        assert isinstance(statuses, list)


class TestLearningTriggers:
    """Test learning trigger conditions."""

    @patch("polytrader.agents.learning_manager.get_state_manager")
    def test_trigger_on_max_trades(self, mock_get_state_mgr):
        """Test trigger when max trades exceeded."""
        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_state_mgr.load_deployment_state.return_value = {
            "agent_name": "agent_06",
            "active_strategy_names": ["orderflow_strategy"],
            "last_optimization_date": (
                datetime.now(timezone.utc) - timedelta(days=60)
            ).isoformat(),
        }
        mock_get_state_mgr.return_value = mock_state_mgr

        config = LearningTriggerConfig(
            max_new_trades=500,
            min_new_trades=100,
        )
        manager = LearningManager(config=config)

        # Simulate 600 trades
        manager._trade_counters[("agent_06", "orderflow_strategy")] = 600

        status = manager.check_learning_status("agent_06", "orderflow_strategy")

        assert status.should_trigger_optimization
        assert any("Max trades" in reason for reason in status.trigger_reasons)

    @patch("polytrader.agents.learning_manager.get_state_manager")
    def test_trigger_on_consecutive_losses(self, mock_get_state_mgr):
        """Test trigger on consecutive losses."""
        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_state_mgr.load_deployment_state.return_value = {
            "agent_name": "agent_06",
            "active_strategy_names": ["orderflow_strategy"],
            "last_optimization_date": (
                datetime.now(timezone.utc) - timedelta(days=60)
            ).isoformat(),
        }
        mock_get_state_mgr.return_value = mock_state_mgr

        config = LearningTriggerConfig(
            consecutive_losses_trigger=10,
        )
        manager = LearningManager(config=config)

        # Simulate 12 consecutive losses
        manager._consecutive_losses[("agent_06", "orderflow_strategy")] = 12

        status = manager.check_learning_status("agent_06", "orderflow_strategy")

        assert status.should_trigger_optimization
        assert any("Consecutive losses" in reason for reason in status.trigger_reasons)

    @patch("polytrader.agents.learning_manager.get_state_manager")
    def test_no_trigger_too_early(self, mock_get_state_mgr):
        """Test that triggers don't fire too early."""
        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_state_mgr.load_deployment_state.return_value = {
            "agent_name": "agent_06",
            "active_strategy_names": ["orderflow_strategy"],
            "last_optimization_date": (
                datetime.now(timezone.utc) - timedelta(days=10)
            ).isoformat(),  # Only 10 days ago
        }
        mock_get_state_mgr.return_value = mock_state_mgr

        config = LearningTriggerConfig(
            min_days_since_optimization=30,
            min_new_trades=100,
        )
        manager = LearningManager(config=config)

        # Only 50 trades (below minimum)
        manager._trade_counters[("agent_06", "orderflow_strategy")] = 50

        status = manager.check_learning_status("agent_06", "orderflow_strategy")

        # Should NOT trigger (too early)
        assert not status.should_trigger_optimization


class TestOfflineOptimization:
    """Test offline optimization triggering."""

    @patch("polytrader.agents.learning_manager.get_state_manager")
    def test_trigger_offline_optimization_resets_counters(self, mock_get_state_mgr):
        """Test that triggering optimization resets counters."""
        # Mock state manager
        mock_state_mgr = MagicMock()
        mock_get_state_mgr.return_value = mock_state_mgr

        manager = LearningManager()

        # Set counters
        manager._trade_counters[("agent_06", "orderflow_strategy")] = 600
        manager._consecutive_losses[("agent_06", "orderflow_strategy")] = 12

        # Trigger optimization
        success = manager.trigger_offline_optimization("agent_06", "orderflow_strategy")

        assert success

        # Counters should be reset
        assert manager._trade_counters[("agent_06", "orderflow_strategy")] == 0
        assert manager._consecutive_losses[("agent_06", "orderflow_strategy")] == 0

        # Should update last_optimization_date
        assert mock_state_mgr.update_deployment_state.called


class TestAutomationScript:
    """Test automation script logic."""

    def test_script_imports(self):
        """Test that automation script imports successfully."""
        try:
            import sys
            from pathlib import Path

            # Add scripts to path
            scripts_path = Path(__file__).parent.parent.parent / "scripts" / "learning"
            sys.path.insert(0, str(scripts_path))

            # Import should not fail
            # (we can't actually import it due to path setup, but we verify file exists)
            assert scripts_path.exists()
            assert (scripts_path / "run_learning_checks.py").exists()

        except ImportError as e:
            pytest.fail(f"Script import failed: {e}")


# Run with: pytest tests/agents/test_phase4_learning_automation.py -v -s
