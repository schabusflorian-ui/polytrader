"""
Integration tests for AgentStateManager.

Tests state persistence, loading, and parameter management.
"""

import pytest
from datetime import datetime
from decimal import Decimal

from polytrader.agents.state_manager import (
    AgentStateManager,
    AgentState,
    StrategyParameters,
    LifecycleStage,
)


@pytest.fixture
def state_manager():
    """Create state manager instance."""
    return AgentStateManager()


@pytest.fixture
def sample_agent_state():
    """Create sample agent state for testing."""
    return AgentState(
        agent_name="test_agent_001",
        agent_version="1.0.0",
        lifecycle_stage=LifecycleStage.PAPER,
        deployment_mode="paper",
        active_strategy_names=["orderflow_strategy", "statistical_arbitrage"],
        allocated_capital=Decimal("10000"),
        initial_capital=Decimal("10000"),
        current_regime="HIGH_VOLATILITY",
        regime_strategy_map={
            "HIGH_VOLATILITY": ["orderflow_strategy"],
            "MEAN_REVERTING": ["statistical_arbitrage"],
        },
        learned_parameters={"kelly_fraction": 0.25, "win_rate": 0.52},
        live_sharpe_ratio_7d=Decimal("1.2"),
        tournament_rank=3,
        tournament_id="tournament_2026_02_07",
        composite_score=Decimal("8.5"),
        max_drawdown_pct=Decimal("5.5"),
        max_drawdown_trigger=Decimal("20.0"),
        current_drawdown_pct=Decimal("2.1"),
    )


@pytest.fixture
def sample_strategy_parameters():
    """Create sample strategy parameters for testing."""
    return StrategyParameters(
        agent_name="test_agent_001",
        strategy_name="orderflow_strategy",
        parameters={
            "lookback_window": 100,
            "threshold_percentile": 0.90,
            "min_order_size": 1000,
        },
        regime="HIGH_VOLATILITY",
        performance_metrics={
            "sharpe": 1.5,
            "win_rate": 0.55,
            "profit_factor": 1.8,
        },
        validation_sharpe=Decimal("1.4"),
        parameter_stability_score=Decimal("0.75"),
        source="nested_cv",
        optimization_run_id="opt_run_2026_02_07_001",
        version=1,
        is_active=True,
    )


class TestAgentStateManager:
    """Test AgentStateManager functionality."""

    def test_save_and_load_agent_state(self, state_manager, sample_agent_state):
        """Test saving and loading agent state."""
        # Save state
        state_manager.save_agent_state(sample_agent_state)

        # Load state
        loaded_state = state_manager.load_agent_state("test_agent_001")

        # Verify state was loaded correctly
        assert loaded_state is not None
        assert loaded_state.agent_name == "test_agent_001"
        assert loaded_state.agent_version == "1.0.0"
        assert loaded_state.lifecycle_stage == LifecycleStage.PAPER
        assert loaded_state.deployment_mode == "paper"
        assert loaded_state.allocated_capital == Decimal("10000")
        assert loaded_state.current_regime == "HIGH_VOLATILITY"
        assert loaded_state.tournament_rank == 3

    def test_update_agent_state(self, state_manager, sample_agent_state):
        """Test updating existing agent state."""
        # Save initial state
        state_manager.save_agent_state(sample_agent_state)

        # Update state
        sample_agent_state.lifecycle_stage = LifecycleStage.LIVE
        sample_agent_state.allocated_capital = Decimal("50000")
        sample_agent_state.tournament_rank = 1
        state_manager.save_agent_state(sample_agent_state)

        # Load updated state
        loaded_state = state_manager.load_agent_state("test_agent_001")

        # Verify updates
        assert loaded_state.lifecycle_stage == LifecycleStage.LIVE
        assert loaded_state.allocated_capital == Decimal("50000")
        assert loaded_state.tournament_rank == 1

    def test_save_and_load_strategy_parameters(
        self, state_manager, sample_agent_state, sample_strategy_parameters
    ):
        """Test saving and loading strategy parameters."""
        # First save agent state (required due to foreign key)
        state_manager.save_agent_state(sample_agent_state)

        # Save strategy parameters
        state_manager.save_strategy_parameters(sample_strategy_parameters)

        # Load strategy parameters
        loaded_params = state_manager.load_strategy_parameters(
            agent_name="test_agent_001",
            strategy_name="orderflow_strategy",
            regime="HIGH_VOLATILITY",
        )

        # Verify parameters were loaded correctly
        assert loaded_params is not None
        assert loaded_params.agent_name == "test_agent_001"
        assert loaded_params.strategy_name == "orderflow_strategy"
        assert loaded_params.regime == "HIGH_VOLATILITY"
        assert loaded_params.parameters["lookback_window"] == 100
        assert loaded_params.validation_sharpe == Decimal("1.4")
        assert loaded_params.is_active is True

    def test_deactivate_old_parameters_on_save(
        self, state_manager, sample_agent_state, sample_strategy_parameters
    ):
        """Test that saving new parameters deactivates old ones."""
        # Save agent state
        state_manager.save_agent_state(sample_agent_state)

        # Save first version of parameters
        sample_strategy_parameters.version = 1
        state_manager.save_strategy_parameters(sample_strategy_parameters)

        # Save second version with different parameters
        sample_strategy_parameters.version = 2
        sample_strategy_parameters.parameters["lookback_window"] = 150
        state_manager.save_strategy_parameters(sample_strategy_parameters)

        # Load parameters (should get version 2)
        loaded_params = state_manager.load_strategy_parameters(
            agent_name="test_agent_001",
            strategy_name="orderflow_strategy",
            regime="HIGH_VOLATILITY",
        )

        # Verify we got the latest version
        assert loaded_params.version == 2
        assert loaded_params.parameters["lookback_window"] == 150
        assert loaded_params.is_active is True

    def test_list_all_agents(self, state_manager, sample_agent_state):
        """Test listing all agents."""
        # Save multiple agents
        state_manager.save_agent_state(sample_agent_state)

        sample_agent_state.agent_name = "test_agent_002"
        sample_agent_state.lifecycle_stage = LifecycleStage.LIVE
        state_manager.save_agent_state(sample_agent_state)

        sample_agent_state.agent_name = "test_agent_003"
        sample_agent_state.lifecycle_stage = LifecycleStage.RETIRED
        state_manager.save_agent_state(sample_agent_state)

        # List all agents
        all_agents = state_manager.list_all_agents()
        assert len(all_agents) >= 3
        assert "test_agent_001" in all_agents
        assert "test_agent_002" in all_agents
        assert "test_agent_003" in all_agents

        # List paper trading agents only
        paper_agents = state_manager.list_all_agents(lifecycle_stage=LifecycleStage.PAPER)
        assert "test_agent_001" in paper_agents
        assert "test_agent_002" not in paper_agents

        # List live agents only
        live_agents = state_manager.list_all_agents(lifecycle_stage=LifecycleStage.LIVE)
        assert "test_agent_002" in live_agents
        assert "test_agent_001" not in live_agents

    def test_load_nonexistent_agent(self, state_manager):
        """Test loading an agent that doesn't exist."""
        loaded_state = state_manager.load_agent_state("nonexistent_agent")
        assert loaded_state is None

    def test_load_nonexistent_parameters(self, state_manager):
        """Test loading parameters that don't exist."""
        loaded_params = state_manager.load_strategy_parameters(
            agent_name="nonexistent_agent",
            strategy_name="nonexistent_strategy",
        )
        assert loaded_params is None
