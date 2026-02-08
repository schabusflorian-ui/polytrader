"""
Unit tests for agent attribution system.

Tests the simplified agent attribution flow from signals to orders.
"""

import pytest

from polytrader.agents.strategy_agent_map import (
    get_agent_for_strategy,
    get_all_agents,
    get_strategies_for_agent,
)


class TestStrategyAgentMap:
    """Test strategy-to-agent mapping."""

    def test_get_agent_for_value_strategy(self):
        """Test that value strategies map to agent_01."""
        assert get_agent_for_strategy("value_based_market_selection") == "agent_01"
        assert get_agent_for_strategy("clear_win_detection") == "agent_01"

    def test_get_agent_for_orderflow_strategy(self):
        """Test that orderflow maps to agent_06."""
        assert get_agent_for_strategy("orderflow_strategy") == "agent_06"

    def test_get_agent_for_unknown_strategy(self):
        """Test that unknown strategies return 'unknown'."""
        assert get_agent_for_strategy("nonexistent_strategy") == "unknown"

    def test_get_all_agents(self):
        """Test that all agents are listed."""
        agents = get_all_agents()
        assert "agent_01" in agents
        assert "agent_02" in agents
        assert "agent_06" in agents
        assert "agent_08" in agents
        assert "agent_15" in agents
        assert len(agents) == 5

    def test_get_strategies_for_agent_01(self):
        """Test that agent_01 has value-based strategies."""
        strategies = get_strategies_for_agent("agent_01")
        assert "value_based_market_selection" in strategies
        assert "clear_win_detection" in strategies
        assert len(strategies) == 5  # agent_01 has 5 strategies

    def test_get_strategies_for_unknown_agent(self):
        """Test that unknown agent returns empty list."""
        strategies = get_strategies_for_agent("agent_99")
        assert strategies == []


class TestAgentAttribution:
    """Test agent attribution flow (integration)."""

    def test_signal_metadata_preserved(self):
        """Test that signal metadata flows through to orders.

        This is a placeholder for integration testing.
        Full test requires running signal engine → order pipeline.
        """
        # Test would:
        # 1. Generate signal using SignalEngine
        # 2. Verify signal.metadata["agent_name"] is set
        # 3. Pass signal through SignalToOrderPipeline
        # 4. Verify order.metadata["agent_name"] matches

        # For now, just test the mapping exists
        agent = get_agent_for_strategy("orderflow_strategy")
        assert agent == "agent_06"

        # Would be called by SignalEngine:
        # signal.metadata["agent_name"] = agent
        # signal.metadata["strategy_name"] = "orderflow_strategy"

        # Would be extracted by SignalToOrderPipeline:
        # order_metadata["agent_name"] = signal.metadata["agent_name"]

        # This flow is tested in full integration test
        pass


# Performance tracker tests would go here (requires database)
# Run with: pytest tests/agents/test_agent_attribution.py -v
