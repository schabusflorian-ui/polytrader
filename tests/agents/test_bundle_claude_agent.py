"""
Unit tests for BundleClaudeAgent.

Tests all three core capabilities: tournament preparation, performance analysis,
and self-governance.
"""

import json
from decimal import Decimal
from unittest.mock import AsyncMock, Mock, patch

import pytest

from polytrader.agents.autonomous_agent import (
    AgentLifecycleStage,
    AgentPerformanceMetrics,
    AutonomousAgent,
)
from polytrader.agents.claude_agents.bundle_agent import BundleClaudeAgent
from polytrader.agents.state_manager import AgentStateManager


@pytest.fixture
def mock_claude_client():
    """Mock Anthropic client."""
    client = AsyncMock()
    return client


@pytest.fixture
def mock_state_manager():
    """Mock AgentStateManager."""
    manager = Mock(spec=AgentStateManager)
    manager.log_claude_decision = AsyncMock()
    return manager


@pytest.fixture
def mock_autonomous_agent():
    """Mock AutonomousAgent."""
    agent = Mock(spec=AutonomousAgent)
    agent.name = "test_agent"
    agent.lifecycle_stage = AgentLifecycleStage.TRAINING
    agent.metrics = Mock(spec=AgentPerformanceMetrics)
    agent.metrics.total_trades = 25
    agent.metrics.sharpe_ratio_7d = Decimal("0.8")
    agent.metrics.current_drawdown_pct = Decimal("0.05")
    agent.metrics.consecutive_losses = 2
    # Mock datetime for stage_entry_time
    from datetime import datetime, timedelta, timezone

    agent.stage_entry_time = datetime.now(timezone.utc) - timedelta(days=10)
    return agent


@pytest.fixture
def bundle_agent(mock_claude_client, mock_state_manager, mock_autonomous_agent):
    """Create BundleClaudeAgent instance for testing."""
    return BundleClaudeAgent(
        bundle_name="agent_01",
        strategy_names=["strategy_1", "strategy_2", "strategy_3"],
        specialization="value-based",
        autonomous_agent=mock_autonomous_agent,
        state_manager=mock_state_manager,
        claude_client=mock_claude_client,
    )


class TestBundleClaudeAgent:
    """Test BundleClaudeAgent class."""

    @pytest.mark.asyncio
    async def test_prepare_for_tournament_success(self, bundle_agent, mock_claude_client):
        """Test successful tournament preparation."""

        # Mock Claude response
        mock_response = Mock()
        mock_response.content = [
            Mock(
                text=json.dumps(
                    {
                        "strategies_to_run": ["strategy_1", "strategy_2"],
                        "parameters": {
                            "strategy_1": {"param_a": 1.5},
                            "strategy_2": {"param_b": 0.8},
                        },
                        "expected_sharpe": 1.2,
                        "rationale": "Strategy 3 underperforms in mean reverting regime",
                    }
                )
            )
        ]
        mock_response.usage = Mock(input_tokens=500, output_tokens=150)
        mock_claude_client.messages.create = AsyncMock(return_value=mock_response)

        # Call method
        recent_performance = {"rank": 5, "sharpe": 0.8, "by_strategy": {}}
        decision = await bundle_agent.prepare_for_tournament(
            current_regime="MEAN_REVERTING", recent_performance=recent_performance
        )

        # Verify decision
        assert decision["strategies_to_run"] == ["strategy_1", "strategy_2"]
        assert decision["expected_sharpe"] == 1.2
        assert "rationale" in decision

        # Verify Claude was called correctly
        mock_claude_client.messages.create.assert_called_once()
        call_args = mock_claude_client.messages.create.call_args
        assert call_args.kwargs["model"] == "claude-opus-4-5"
        assert "agent_01" in call_args.kwargs["messages"][0]["content"]

        # Verify decision was logged
        bundle_agent.state_manager.log_claude_decision.assert_called_once()

    @pytest.mark.asyncio
    async def test_prepare_for_tournament_json_parse_error(
        self, bundle_agent, mock_claude_client
    ):
        """Test tournament preparation with malformed JSON response."""

        # Mock Claude response with invalid JSON
        mock_response = Mock()
        mock_response.content = [Mock(text="Invalid JSON response")]
        mock_response.usage = Mock(input_tokens=500, output_tokens=150)
        mock_claude_client.messages.create = AsyncMock(return_value=mock_response)

        # Call method
        decision = await bundle_agent.prepare_for_tournament(
            current_regime="HIGH_VOLATILITY", recent_performance={}
        )

        # Verify safe defaults returned
        assert decision["strategies_to_run"] == bundle_agent.strategy_names
        assert decision["expected_sharpe"] == 0.0
        assert "Error" in decision["rationale"]

    @pytest.mark.asyncio
    async def test_analyze_performance_success(self, bundle_agent, mock_claude_client):
        """Test successful performance analysis."""

        # Mock Claude response
        mock_response = Mock()
        mock_response.content = [
            Mock(
                text=json.dumps(
                    {
                        "diagnosis": "Agent shows moderate overfitting",
                        "root_causes": ["regime_mismatch", "parameter_instability"],
                        "recommendation": "reoptimize",
                        "confidence": 0.75,
                        "reasoning": "Backtest Sharpe 1.5 vs tournament 1.2 indicates 20% divergence",
                    }
                )
            )
        ]
        mock_response.usage = Mock(input_tokens=600, output_tokens=200)
        mock_claude_client.messages.create = AsyncMock(return_value=mock_response)

        # Call method
        backtest_results = {"sharpe": 1.5, "max_drawdown": 0.10}
        tournament_results = {"rank": 3, "sharpe": 1.2}
        diagnosis = await bundle_agent.analyze_performance(
            backtest_results=backtest_results, tournament_results=tournament_results
        )

        # Verify diagnosis
        assert diagnosis["recommendation"] == "reoptimize"
        assert diagnosis["confidence"] == 0.75
        assert len(diagnosis["root_causes"]) == 2

        # Verify Claude was called
        mock_claude_client.messages.create.assert_called_once()
        call_args = mock_claude_client.messages.create.call_args
        assert call_args.kwargs["model"] == "claude-opus-4-5"

    @pytest.mark.asyncio
    async def test_check_promotion_readiness_success(
        self, bundle_agent, mock_claude_client
    ):
        """Test successful promotion check."""

        # Mock Claude response
        mock_response = Mock()
        mock_response.content = [
            Mock(
                text=json.dumps(
                    {
                        "request_promotion": True,
                        "target_stage": "PAPER",
                        "reasoning": "Agent has 25 trades over 10 days with Sharpe 0.8",
                        "confidence": 0.85,
                    }
                )
            )
        ]
        mock_response.usage = Mock(input_tokens=400, output_tokens=100)
        mock_claude_client.messages.create = AsyncMock(return_value=mock_response)

        # Call method
        decision = await bundle_agent.check_promotion_readiness()

        # Verify decision
        assert decision["request_promotion"] is True
        assert decision["target_stage"] == "PAPER"
        assert decision["confidence"] == 0.85

        # Verify Sonnet model used (faster for governance)
        call_args = mock_claude_client.messages.create.call_args
        assert call_args.kwargs["model"] == "claude-3-5-sonnet"

    @pytest.mark.asyncio
    async def test_calculate_divergence(self, bundle_agent):
        """Test divergence calculation."""

        # Test normal divergence
        backtest = {"sharpe": 1.5}
        tournament = {"sharpe": 1.2}
        divergence = bundle_agent._calculate_divergence(backtest, tournament)
        assert divergence == Decimal("20.0")  # (1.5 - 1.2) / 1.5 * 100

        # Test zero backtest sharpe
        backtest_zero = {"sharpe": 0.0}
        divergence_zero = bundle_agent._calculate_divergence(
            backtest_zero, tournament
        )
        assert divergence_zero == Decimal("100.0")

    def test_parse_json_response_plain(self, bundle_agent):
        """Test JSON parsing from plain JSON response."""

        text = '{"key": "value", "number": 123}'
        result = bundle_agent._parse_json_response(text)
        assert result == {"key": "value", "number": 123}

    def test_parse_json_response_code_block(self, bundle_agent):
        """Test JSON parsing from ```json code block."""

        text = '''```json
{
  "key": "value",
  "number": 456
}
```'''
        result = bundle_agent._parse_json_response(text)
        assert result == {"key": "value", "number": 456}

    def test_parse_json_response_invalid(self, bundle_agent):
        """Test JSON parsing with invalid JSON."""

        text = "This is not JSON"
        result = bundle_agent._parse_json_response(text)
        assert result == {}

    @pytest.mark.asyncio
    async def test_log_decision_cost_calculation(self, bundle_agent):
        """Test API cost calculation for decisions."""

        # Test Opus pricing ($15/MTok input, $75/MTok output)
        await bundle_agent._log_decision(
            category="tournament_preparation",
            decision={"test": "data"},
            input_context={"context": "data"},
            model="claude-opus-4-5",
            raw_response="test response",
            prompt_tokens=1_000_000,  # 1M tokens
            completion_tokens=500_000,  # 500K tokens
        )

        # Verify logging called with correct cost
        call_args = bundle_agent.state_manager.log_claude_decision.call_args
        api_cost = call_args.kwargs["api_cost_usd"]
        expected_cost = (1_000_000 * 15 / 1_000_000) + (500_000 * 75 / 1_000_000)
        assert float(api_cost) == pytest.approx(expected_cost, rel=1e-6)

    @pytest.mark.asyncio
    async def test_tournament_prep_api_error(self, bundle_agent, mock_claude_client):
        """Test tournament preparation handles API errors gracefully."""

        # Mock API error
        mock_claude_client.messages.create = AsyncMock(
            side_effect=Exception("API rate limit exceeded")
        )

        # Call should not raise, return safe defaults
        decision = await bundle_agent.prepare_for_tournament(
            current_regime="HIGH_VOLATILITY", recent_performance={}
        )

        # Verify safe defaults
        assert decision["strategies_to_run"] == bundle_agent.strategy_names
        assert decision["expected_sharpe"] == 0.0
        assert "Error" in decision["rationale"]

    def test_get_tournament_prep_prompt(self, bundle_agent):
        """Test tournament preparation system prompt generation."""

        prompt = bundle_agent._get_tournament_prep_prompt()

        # Verify prompt contains key elements
        assert "agent_01" in prompt
        assert "value-based" in prompt
        assert "strategy_1" in prompt
        assert "strategy_2" in prompt
        assert "strategy_3" in prompt
        assert "JSON" in prompt

    def test_get_performance_analysis_prompt(self, bundle_agent):
        """Test performance analysis system prompt generation."""

        prompt = bundle_agent._get_performance_analysis_prompt()

        # Verify prompt contains key concerns
        assert "agent_01" in prompt
        assert "overfitting" in prompt.lower()
        assert "regime" in prompt.lower()
        assert "promote" in prompt.lower()
        assert "retire" in prompt.lower()

    def test_get_governance_prompt(self, bundle_agent):
        """Test governance system prompt generation."""

        prompt = bundle_agent._get_governance_prompt()

        # Verify prompt contains governance rules
        assert "agent_01" in prompt
        assert "governance" in prompt.lower()
        assert "conservative" in prompt.lower()


class TestBundleClaudeAgentIntegration:
    """Integration tests with more realistic scenarios."""

    @pytest.mark.asyncio
    async def test_full_decision_cycle(
        self, bundle_agent, mock_claude_client, mock_state_manager
    ):
        """Test complete decision cycle: tournament → analysis → promotion."""

        # Mock responses for all three decision types
        tournament_response = Mock()
        tournament_response.content = [
            Mock(
                text=json.dumps(
                    {
                        "strategies_to_run": ["strategy_1"],
                        "parameters": {"strategy_1": {"p": 1.0}},
                        "expected_sharpe": 1.5,
                        "rationale": "Focus on best performer",
                    }
                )
            )
        ]
        tournament_response.usage = Mock(input_tokens=500, output_tokens=150)

        analysis_response = Mock()
        analysis_response.content = [
            Mock(
                text=json.dumps(
                    {
                        "diagnosis": "Strong performance",
                        "root_causes": [],
                        "recommendation": "promote",
                        "confidence": 0.9,
                        "reasoning": "Exceeded all thresholds",
                    }
                )
            )
        ]
        analysis_response.usage = Mock(input_tokens=600, output_tokens=200)

        promotion_response = Mock()
        promotion_response.content = [
            Mock(
                text=json.dumps(
                    {
                        "request_promotion": True,
                        "target_stage": "PAPER",
                        "reasoning": "Ready for paper trading",
                        "confidence": 0.85,
                    }
                )
            )
        ]
        promotion_response.usage = Mock(input_tokens=400, output_tokens=100)

        # Set up mock to return different responses
        mock_claude_client.messages.create = AsyncMock(
            side_effect=[tournament_response, analysis_response, promotion_response]
        )

        # Execute full cycle
        tournament_decision = await bundle_agent.prepare_for_tournament(
            current_regime="HIGH_VOLATILITY", recent_performance={}
        )

        backtest_results = {"sharpe": 1.5, "max_drawdown": 0.08}
        tournament_results = {"rank": 2, "sharpe": 1.4}
        performance_analysis = await bundle_agent.analyze_performance(
            backtest_results, tournament_results
        )

        promotion_check = await bundle_agent.check_promotion_readiness()

        # Verify all decisions made
        assert len(tournament_decision["strategies_to_run"]) == 1
        assert performance_analysis["recommendation"] == "promote"
        assert promotion_check["request_promotion"] is True

        # Verify all logged
        assert mock_state_manager.log_claude_decision.call_count == 3
