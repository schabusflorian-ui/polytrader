"""
Integration tests for AutonomousAgent.

Tests agent lifecycle, governance, and circuit breakers.
"""

import pytest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock

from polytrader.agents.autonomous_agent import (
    AutonomousAgent,
    AgentLifecycleStage,
    AgentPerformanceMetrics,
    AgentConfig,
)
from polytrader.agents.governance import (
    AgentGovernance,
    GovernanceAction,
)
from polytrader.agents.circuit_breaker import (
    AgentCircuitBreaker,
    CircuitBreakerTrigger,
)
from polytrader.core.models import Signal, SignalDirection


@pytest.fixture
def mock_strategy():
    """Create a mock strategy for testing."""
    strategy = Mock()
    strategy.__class__.__name__ = "MockStrategy"
    strategy.generate_signals = Mock(return_value=[])
    return strategy


@pytest.fixture
def sample_agent(mock_strategy):
    """Create a sample agent for testing."""
    return AutonomousAgent(
        name="test_agent_lifecycle",
        version="1.0.0",
        strategies=[mock_strategy],
        initial_capital=Decimal("10000"),
        lifecycle_stage=AgentLifecycleStage.PAPER,
    )


@pytest.fixture
def governance():
    """Create governance instance."""
    return AgentGovernance(total_capital=Decimal("100000"))


@pytest.fixture
def circuit_breaker():
    """Create circuit breaker instance."""
    return AgentCircuitBreaker()


class TestAutonomousAgentLifecycle:
    """Test AutonomousAgent lifecycle management."""

    def test_agent_initialization(self, sample_agent):
        """Test agent initialization with correct defaults."""
        assert sample_agent.name == "test_agent_lifecycle"
        assert sample_agent.version == "1.0.0"
        assert sample_agent.lifecycle_stage == AgentLifecycleStage.PAPER
        assert sample_agent.initial_capital == Decimal("10000")
        assert sample_agent.allocated_capital == Decimal("10000")
        assert sample_agent.is_paused is False
        assert len(sample_agent.strategies) == 1

    def test_agent_metrics_tracking(self, sample_agent):
        """Test that agent tracks metrics correctly."""
        # Simulate some trades
        sample_agent.metrics.total_trades = 35
        sample_agent.metrics.winning_trades = 20
        sample_agent.metrics.losing_trades = 15
        sample_agent.metrics.consecutive_losses = 2

        # Check calculated metrics
        assert sample_agent.metrics.win_rate == pytest.approx(0.571, rel=0.01)

    def test_check_promotion_eligibility_insufficient_time(self, sample_agent):
        """Test promotion check fails with insufficient time."""
        # Set stage entry time to yesterday
        sample_agent.stage_entry_time = datetime.now(timezone.utc) - timedelta(days=1)
        sample_agent.metrics.total_trades = 50
        sample_agent.metrics.sharpe_ratio_7d = Decimal("1.0")

        is_eligible, reason = sample_agent.check_promotion_eligibility()

        assert is_eligible is False
        assert "days" in reason.lower()

    def test_check_promotion_eligibility_insufficient_trades(self, sample_agent):
        """Test promotion check fails with insufficient trades."""
        # Set stage entry time to 8 days ago
        sample_agent.stage_entry_time = datetime.now(timezone.utc) - timedelta(days=8)
        sample_agent.metrics.total_trades = 20  # Less than 30
        sample_agent.metrics.sharpe_ratio_7d = Decimal("1.0")

        is_eligible, reason = sample_agent.check_promotion_eligibility()

        assert is_eligible is False
        assert "trades" in reason.lower()

    def test_check_promotion_eligibility_low_sharpe(self, sample_agent):
        """Test promotion check fails with low Sharpe ratio."""
        # Set valid time and trades
        sample_agent.stage_entry_time = datetime.now(timezone.utc) - timedelta(days=8)
        sample_agent.metrics.total_trades = 50
        sample_agent.metrics.sharpe_ratio_7d = Decimal("0.5")  # Less than 0.8

        is_eligible, reason = sample_agent.check_promotion_eligibility()

        assert is_eligible is False
        assert "sharpe" in reason.lower()

    def test_check_promotion_eligibility_success(self, sample_agent):
        """Test promotion check passes with good metrics."""
        # Set all requirements met
        sample_agent.stage_entry_time = datetime.now(timezone.utc) - timedelta(days=8)
        sample_agent.metrics.total_trades = 50
        sample_agent.metrics.sharpe_ratio_7d = Decimal("1.0")

        is_eligible, reason = sample_agent.check_promotion_eligibility()

        assert is_eligible is True

    def test_check_retirement_max_drawdown(self, sample_agent):
        """Test retirement check triggers on max drawdown."""
        sample_agent.lifecycle_stage = AgentLifecycleStage.LIVE
        sample_agent.metrics.current_drawdown_pct = Decimal("25.0")  # > 20%

        should_retire, reason = sample_agent.check_retirement_conditions()

        assert should_retire is True
        assert "drawdown" in reason.lower()

    def test_check_retirement_consecutive_losses(self, sample_agent):
        """Test retirement check triggers on consecutive losses."""
        sample_agent.lifecycle_stage = AgentLifecycleStage.LIVE
        sample_agent.metrics.consecutive_losses = 12  # > 10

        should_retire, reason = sample_agent.check_retirement_conditions()

        assert should_retire is True
        assert "consecutive losses" in reason.lower()

    def test_check_retirement_low_sharpe(self, sample_agent):
        """Test retirement check triggers on low Sharpe."""
        sample_agent.lifecycle_stage = AgentLifecycleStage.LIVE
        sample_agent.metrics.sharpe_ratio_7d = Decimal("0.2")  # < 0.3

        should_retire, reason = sample_agent.check_retirement_conditions()

        assert should_retire is True
        assert "sharpe" in reason.lower()

    def test_pause_and_unpause_agent(self, sample_agent):
        """Test pausing and unpausing agent."""
        # Initially not paused
        assert sample_agent.is_paused is False

        # Pause agent
        sample_agent.pause("Testing pause")
        assert sample_agent.is_paused is True

        # Unpause agent
        sample_agent.unpause()
        assert sample_agent.is_paused is False


class TestAgentGovernance:
    """Test AgentGovernance rules."""

    def test_evaluate_promotion_training_to_paper(self, governance, sample_agent):
        """Test promotion from TRAINING to PAPER is always approved."""
        sample_agent.lifecycle_stage = AgentLifecycleStage.TRAINING

        decision = governance.evaluate_promotion(sample_agent)

        assert decision.action == GovernanceAction.PROMOTE
        assert decision.to_stage == AgentLifecycleStage.PAPER
        assert decision.approved is True

    def test_evaluate_promotion_paper_to_canary_insufficient_time(
        self, governance, sample_agent
    ):
        """Test promotion from PAPER to CANARY fails with insufficient time."""
        sample_agent.lifecycle_stage = AgentLifecycleStage.PAPER
        sample_agent.stage_entry_time = datetime.now(timezone.utc) - timedelta(days=3)
        sample_agent.metrics.total_trades = 50

        decision = governance.evaluate_promotion(sample_agent)

        assert decision.approved is False
        assert "days" in decision.reason.lower()

    def test_evaluate_promotion_paper_to_canary_success(
        self, governance, sample_agent
    ):
        """Test successful promotion from PAPER to CANARY."""
        sample_agent.lifecycle_stage = AgentLifecycleStage.PAPER
        sample_agent.stage_entry_time = datetime.now(timezone.utc) - timedelta(days=8)
        sample_agent.metrics.total_trades = 50
        sample_agent.metrics.sharpe_ratio_7d = Decimal("1.0")

        decision = governance.evaluate_promotion(sample_agent)

        assert decision.action == GovernanceAction.PROMOTE
        assert decision.to_stage == AgentLifecycleStage.CANARY
        assert decision.approved is True
        # Should allocate 10% of total capital
        assert decision.capital_allocation == Decimal("10000")

    def test_execute_decision_promotion(self, governance, sample_agent):
        """Test executing a promotion decision."""
        sample_agent.lifecycle_stage = AgentLifecycleStage.TRAINING

        decision = governance.evaluate_promotion(sample_agent)
        success = governance.execute_decision(sample_agent, decision)

        assert success is True
        assert sample_agent.lifecycle_stage == AgentLifecycleStage.PAPER

    def test_evaluate_retirement_triggered(self, governance, sample_agent):
        """Test retirement evaluation when conditions are met."""
        sample_agent.lifecycle_stage = AgentLifecycleStage.LIVE
        sample_agent.metrics.current_drawdown_pct = Decimal("25.0")

        decision = governance.evaluate_retirement(sample_agent)

        assert decision.action == GovernanceAction.RETIRE
        assert decision.approved is True
        assert decision.capital_allocation == Decimal("0")


class TestCircuitBreaker:
    """Test AgentCircuitBreaker functionality."""

    def test_check_agent_no_trigger(self, circuit_breaker, sample_agent):
        """Test circuit breaker doesn't trigger on healthy agent."""
        sample_agent.metrics.consecutive_losses = 3
        sample_agent.metrics.current_drawdown_pct = Decimal("5.0")

        event = circuit_breaker.check_agent(sample_agent)

        assert event is None

    def test_check_agent_consecutive_losses_trigger(
        self, circuit_breaker, sample_agent
    ):
        """Test circuit breaker triggers on consecutive losses."""
        sample_agent.metrics.consecutive_losses = 6  # > 5

        event = circuit_breaker.check_agent(sample_agent)

        assert event is not None
        assert event.trigger_type == CircuitBreakerTrigger.CONSECUTIVE_LOSSES
        assert event.breaker_opened is True
        assert sample_agent.is_paused is True

    def test_check_agent_max_drawdown_trigger(self, circuit_breaker, sample_agent):
        """Test circuit breaker triggers on max drawdown."""
        sample_agent.metrics.current_drawdown_pct = Decimal("21.0")  # > 20%

        event = circuit_breaker.check_agent(sample_agent)

        assert event is not None
        assert event.trigger_type == CircuitBreakerTrigger.MAX_DRAWDOWN
        assert event.breaker_opened is True

    def test_close_breaker(self, circuit_breaker, sample_agent):
        """Test closing a circuit breaker."""
        # First trigger breaker
        sample_agent.metrics.consecutive_losses = 6
        circuit_breaker.check_agent(sample_agent)

        # Verify breaker is open
        assert circuit_breaker.is_breaker_open(sample_agent.name) is True

        # Close breaker
        success = circuit_breaker.close_breaker(
            agent_name=sample_agent.name,
            resolution_action="manual_fix",
            resolved_by="operator",
            resolution_notes="Fixed issue",
        )

        assert success is True
        assert circuit_breaker.is_breaker_open(sample_agent.name) is False

    def test_list_open_breakers(self, circuit_breaker, sample_agent):
        """Test listing open circuit breakers."""
        # Trigger breaker
        sample_agent.metrics.consecutive_losses = 6
        circuit_breaker.check_agent(sample_agent)

        # List open breakers
        open_breakers = circuit_breaker.list_open_breakers()

        assert len(open_breakers) > 0
        assert any(b.agent_name == sample_agent.name for b in open_breakers)


class TestAgentIntegration:
    """Test integration of agent components."""

    def test_full_lifecycle_flow(
        self, governance, circuit_breaker, sample_agent, mock_strategy
    ):
        """Test complete agent lifecycle from training to retirement."""
        # 1. Start in TRAINING
        assert sample_agent.lifecycle_stage == AgentLifecycleStage.TRAINING

        # 2. Promote to PAPER (always approved)
        decision = governance.evaluate_promotion(sample_agent)
        assert decision.approved is True
        governance.execute_decision(sample_agent, decision)
        assert sample_agent.lifecycle_stage == AgentLifecycleStage.PAPER

        # 3. Simulate paper trading with good performance
        sample_agent.stage_entry_time = datetime.now(timezone.utc) - timedelta(days=8)
        sample_agent.metrics.total_trades = 50
        sample_agent.metrics.sharpe_ratio_7d = Decimal("1.0")

        # 4. Promote to CANARY
        decision = governance.evaluate_promotion(sample_agent)
        assert decision.approved is True
        governance.execute_decision(sample_agent, decision)
        assert sample_agent.lifecycle_stage == AgentLifecycleStage.CANARY

        # 5. Simulate poor performance triggering circuit breaker
        sample_agent.metrics.consecutive_losses = 6
        event = circuit_breaker.check_agent(sample_agent)
        assert event is not None
        assert sample_agent.is_paused is True

        # 6. Evaluate retirement after circuit breaker
        sample_agent.metrics.current_drawdown_pct = Decimal("25.0")
        decision = governance.evaluate_retirement(sample_agent)
        assert decision.approved is True

        # 7. Execute retirement
        governance.execute_decision(sample_agent, decision)
        assert sample_agent.lifecycle_stage == AgentLifecycleStage.RETIRED
        assert sample_agent.allocated_capital == Decimal("0")
