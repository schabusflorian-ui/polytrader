"""
Unit tests for BankrollManager.
"""

from decimal import Decimal

import pytest

from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.bankroll_manager import BankrollManager


class TestBankrollManager:
    """Test BankrollManager."""

    @pytest.fixture
    def config(self):
        """Create test config."""
        return KellyConfig()

    @pytest.fixture
    def manager(self, config):
        """Create manager."""
        manager = BankrollManager(config)
        # Initialize with initial bankroll
        manager.update_equity(Decimal("1000"))
        return manager

    def test_initial_bankroll(self, manager):
        """Test initial bankroll."""
        metrics = manager.calculate_bankroll_metrics(
            current_equity=Decimal("1000"),
            total_kelly_fraction=0.1,
        )

        assert metrics.current_equity == Decimal("1000")
        assert metrics.peak_equity == Decimal("1000")
        assert metrics.bankroll_stage in ["small", "medium", "large"]

    def test_calculate_bankroll_metrics(self, manager):
        """Test calculating bankroll metrics."""
        metrics = manager.calculate_bankroll_metrics(
            current_equity=Decimal("1200"),
            total_kelly_fraction=0.15,
        )

        assert metrics.current_equity == Decimal("1200")
        assert metrics.peak_equity >= Decimal("1000")
        assert 0 <= metrics.kelly_number <= 1.0
        assert metrics.growth_efficiency >= 0
        assert metrics.bankroll_stage in ["small", "medium", "large"]

    def test_bankroll_growth(self, manager):
        """Test bankroll growth tracking."""
        # Simulate growth
        manager.calculate_bankroll_metrics(
            current_equity=Decimal("1100"),
            total_kelly_fraction=0.1,
        )
        metrics = manager.calculate_bankroll_metrics(
            current_equity=Decimal("1200"),
            total_kelly_fraction=0.1,
        )

        assert metrics.actual_growth_rate > 0
        assert metrics.current_equity > Decimal("1000")

    def test_bankroll_drawdown(self, manager):
        """Test bankroll drawdown."""
        # First grow
        manager.calculate_bankroll_metrics(
            current_equity=Decimal("1200"),
            total_kelly_fraction=0.1,
        )
        # Then drawdown
        metrics = manager.calculate_bankroll_metrics(
            current_equity=Decimal("1000"),
            total_kelly_fraction=0.1,
        )

        assert metrics.current_equity < metrics.peak_equity
        assert metrics.peak_equity == Decimal("1200")

    def test_get_stage_adjustment(self, manager):
        """Test getting stage-based adjustment."""
        # Small bankroll
        metrics = manager.calculate_bankroll_metrics(
            current_equity=Decimal("500"),
            total_kelly_fraction=0.1,
        )
        adjustment = manager.get_stage_adjustment(metrics.bankroll_stage)

        # Small stage can be > 1.0 (more aggressive), large stage < 1.0 (conservative)
        assert 0 < adjustment

        # Large bankroll
        metrics = manager.calculate_bankroll_metrics(
            current_equity=Decimal("10000"),
            total_kelly_fraction=0.1,
        )
        adjustment = manager.get_stage_adjustment(metrics.bankroll_stage)

        # Large stage should be <= 1.0 (conservative)
        assert 0 < adjustment <= 1.0

    def test_kelly_number_calculation(self, manager):
        """Test Kelly number calculation."""
        metrics = manager.calculate_bankroll_metrics(
            current_equity=Decimal("1000"),
            total_kelly_fraction=0.15,
        )

        # Kelly number should be related to total Kelly fraction
        assert metrics.kelly_number >= 0
        assert metrics.kelly_number <= 1.0

    def test_growth_efficiency(self, manager):
        """Test growth efficiency calculation."""
        metrics = manager.calculate_bankroll_metrics(
            current_equity=Decimal("1100"),
            total_kelly_fraction=0.1,
        )

        assert 0 <= metrics.growth_efficiency <= 1.0

    def test_bankroll_stages(self, manager):
        """Test different bankroll stages."""
        # Small
        metrics_small = manager.calculate_bankroll_metrics(
            current_equity=Decimal("500"),
            total_kelly_fraction=0.1,
        )

        # Medium
        metrics_medium = manager.calculate_bankroll_metrics(
            current_equity=Decimal("5000"),
            total_kelly_fraction=0.1,
        )

        # Large
        metrics_large = manager.calculate_bankroll_metrics(
            current_equity=Decimal("50000"),
            total_kelly_fraction=0.1,
        )

        assert metrics_small.bankroll_stage in ["small", "medium", "large"]
        assert metrics_medium.bankroll_stage in ["small", "medium", "large"]
        assert metrics_large.bankroll_stage in ["small", "medium", "large"]
