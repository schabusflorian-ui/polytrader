"""
Integration tests for DeploymentGatekeeper.

Tests safety checks and deployment decisions.
"""

import pytest
from decimal import Decimal

from polytrader.agents.deployment_gatekeeper import (
    DeploymentGatekeeper,
    DeploymentCandidate,
    DeploymentConfig,
    SafetyCheckResult,
)
from polytrader.backtest.results import BacktestResult
from polytrader.backtest.walk_forward import WalkForwardResult


@pytest.fixture
def gatekeeper():
    """Create deployment gatekeeper instance."""
    return DeploymentGatekeeper()


@pytest.fixture
def good_backtest_result():
    """Create a good backtest result that should pass safety checks."""
    return BacktestResult(
        sharpe_ratio=1.2,
        total_trades=50,
        win_rate=0.52,
        max_drawdown=15.0,
        profit_factor=1.8,
        total_return=0.25,
        avg_trade_duration_hours=12.0,
        winning_trades=26,
        losing_trades=24,
    )


@pytest.fixture
def poor_backtest_result():
    """Create a poor backtest result that should fail safety checks."""
    return BacktestResult(
        sharpe_ratio=0.3,
        total_trades=15,
        win_rate=0.35,
        max_drawdown=35.0,
        profit_factor=0.9,
        total_return=-0.10,
        avg_trade_duration_hours=8.0,
        winning_trades=5,
        losing_trades=10,
    )


@pytest.fixture
def good_walk_forward_result():
    """Create a good walk-forward result."""
    return WalkForwardResult(
        in_sample_sharpe=1.3,
        out_sample_sharpe=1.1,
        overfitting_score=Decimal("1.18"),
        parameter_stability=Decimal("0.75"),
        num_windows=5,
    )


@pytest.fixture
def overfitted_walk_forward_result():
    """Create an overfitted walk-forward result."""
    return WalkForwardResult(
        in_sample_sharpe=2.5,
        out_sample_sharpe=0.8,
        overfitting_score=Decimal("3.12"),
        parameter_stability=Decimal("0.25"),
        num_windows=5,
    )


class TestDeploymentGatekeeper:
    """Test DeploymentGatekeeper functionality."""

    def test_good_candidate_passes_all_checks(
        self, gatekeeper, good_backtest_result, good_walk_forward_result
    ):
        """Test that a good candidate passes all safety checks."""
        candidate = DeploymentCandidate(
            agent_name="test_agent_001",
            agent_version="1.0.0",
            strategy_names=["orderflow_strategy"],
            tournament_rank=2,
            tournament_id="tournament_2026_02_07",
            backtest_result=good_backtest_result,
            walk_forward_result=good_walk_forward_result,
            composite_score=Decimal("8.5"),
        )

        decision = gatekeeper.evaluate_deployment(
            candidate=candidate, total_capital=Decimal("100000")
        )

        # Should be approved
        assert decision.approved is True
        assert decision.reason.startswith("All safety checks passed")

        # Check safety checks
        failed_checks = [
            c for c in decision.safety_checks if c.result == SafetyCheckResult.FAIL
        ]
        assert len(failed_checks) == 0

        # Check capital allocation (rank 2 should get 10%)
        assert decision.allocated_capital == Decimal("10000")
        assert decision.deployment_mode == "canary"

    def test_poor_candidate_fails_safety_checks(
        self, gatekeeper, poor_backtest_result
    ):
        """Test that a poor candidate fails safety checks."""
        candidate = DeploymentCandidate(
            agent_name="test_agent_002",
            agent_version="1.0.0",
            strategy_names=["statistical_arbitrage"],
            tournament_rank=5,
            tournament_id="tournament_2026_02_07",
            backtest_result=poor_backtest_result,
            composite_score=Decimal("3.5"),
        )

        decision = gatekeeper.evaluate_deployment(
            candidate=candidate, total_capital=Decimal("100000")
        )

        # Should NOT be approved
        assert decision.approved is False

        # Check that multiple checks failed
        failed_checks = [
            c for c in decision.safety_checks if c.result == SafetyCheckResult.FAIL
        ]
        assert len(failed_checks) > 0

        # Should have zero capital allocation
        assert decision.allocated_capital == Decimal("0")
        assert decision.deployment_mode == "rejected"

    def test_overfitted_candidate_rejected(
        self, gatekeeper, good_backtest_result, overfitted_walk_forward_result
    ):
        """Test that an overfitted candidate is rejected."""
        candidate = DeploymentCandidate(
            agent_name="test_agent_003",
            agent_version="1.0.0",
            strategy_names=["momentum_strategy"],
            tournament_rank=1,
            tournament_id="tournament_2026_02_07",
            backtest_result=good_backtest_result,
            walk_forward_result=overfitted_walk_forward_result,
            composite_score=Decimal("9.0"),
        )

        decision = gatekeeper.evaluate_deployment(
            candidate=candidate, total_capital=Decimal("100000")
        )

        # Should be rejected due to overfitting
        assert decision.approved is False

        # Check that overfitting check failed
        overfitting_checks = [
            c
            for c in decision.safety_checks
            if c.name == "overfitting" and c.result == SafetyCheckResult.FAIL
        ]
        assert len(overfitting_checks) == 1

    def test_capital_allocation_by_rank(self, gatekeeper, good_backtest_result):
        """Test capital allocation based on tournament rank."""
        # Rank 1-3: Should get 10% each (canary)
        for rank in [1, 2, 3]:
            candidate = DeploymentCandidate(
                agent_name=f"test_agent_rank_{rank}",
                agent_version="1.0.0",
                strategy_names=["strategy"],
                tournament_rank=rank,
                tournament_id="tournament_2026_02_07",
                backtest_result=good_backtest_result,
                composite_score=Decimal("8.5"),
            )

            decision = gatekeeper.evaluate_deployment(
                candidate=candidate, total_capital=Decimal("100000")
            )

            assert decision.approved is True
            assert decision.allocated_capital == Decimal("10000")  # 10%
            assert decision.deployment_mode == "canary"

        # Rank 4-6: Should get paper trading
        for rank in [4, 5, 6]:
            candidate = DeploymentCandidate(
                agent_name=f"test_agent_rank_{rank}",
                agent_version="1.0.0",
                strategy_names=["strategy"],
                tournament_rank=rank,
                tournament_id="tournament_2026_02_07",
                backtest_result=good_backtest_result,
                composite_score=Decimal("7.5"),
            )

            decision = gatekeeper.evaluate_deployment(
                candidate=candidate, total_capital=Decimal("100000")
            )

            assert decision.approved is True
            assert decision.allocated_capital == Decimal("10000")  # Paper trading
            assert decision.deployment_mode == "paper"

    def test_custom_deployment_config(self, good_backtest_result):
        """Test using custom deployment configuration."""
        # Create stricter config
        strict_config = DeploymentConfig(
            min_sharpe=Decimal("1.5"),
            min_trades=100,
            max_drawdown=Decimal("10.0"),
        )

        gatekeeper = DeploymentGatekeeper(config=strict_config)

        candidate = DeploymentCandidate(
            agent_name="test_agent_strict",
            agent_version="1.0.0",
            strategy_names=["strategy"],
            tournament_rank=1,
            tournament_id="tournament_2026_02_07",
            backtest_result=good_backtest_result,
            composite_score=Decimal("8.5"),
        )

        decision = gatekeeper.evaluate_deployment(
            candidate=candidate, total_capital=Decimal("100000")
        )

        # Should fail strict checks (Sharpe 1.2 < 1.5, trades 50 < 100, drawdown 15 > 10)
        assert decision.approved is False

    def test_safety_check_details(self, gatekeeper, good_backtest_result):
        """Test that safety checks include proper details."""
        candidate = DeploymentCandidate(
            agent_name="test_agent_details",
            agent_version="1.0.0",
            strategy_names=["strategy"],
            tournament_rank=1,
            tournament_id="tournament_2026_02_07",
            backtest_result=good_backtest_result,
            composite_score=Decimal("8.5"),
        )

        decision = gatekeeper.evaluate_deployment(
            candidate=candidate, total_capital=Decimal("100000")
        )

        # Check that safety checks have proper structure
        for check in decision.safety_checks:
            assert check.name is not None
            assert check.result in [
                SafetyCheckResult.PASS,
                SafetyCheckResult.FAIL,
                SafetyCheckResult.WARNING,
            ]
            assert check.message is not None

        # Check specific checks exist
        check_names = [c.name for c in decision.safety_checks]
        assert "sharpe_ratio" in check_names
        assert "min_trades" in check_names
        assert "win_rate" in check_names
        assert "max_drawdown" in check_names
        assert "profit_factor" in check_names
