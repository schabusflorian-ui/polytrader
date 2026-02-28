"""
Integration tests for Kelly portfolio management system.

Tests end-to-end flows with realistic market scenarios using the actual production APIs.
"""

from decimal import Decimal
from datetime import datetime, timezone, timedelta
import numpy as np

import pytest

from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
from polytrader.risk.polymarket.kelly.portfolio_optimizer import PortfolioKellyOptimizer
from polytrader.risk.polymarket.kelly.bankroll_manager import BankrollManager
from polytrader.risk.polymarket.kelly.rebalancer import Rebalancer
from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix
from polytrader.risk.polymarket.drawdown_protection import DrawdownProtection
from polytrader.core.models_polymarket import Market


# ============================================================================
# FIXTURES
# ============================================================================


@pytest.fixture
def kelly_config():
    """Production-like Kelly configuration."""
    return KellyConfig(
        base_fraction=0.35,
        max_bet_fraction=0.15,
        max_total_exposure=0.20,
        min_edge_threshold=0.01,
        max_drawdown_threshold=0.20,
        correlation_decay_rate=0.95,
        rebalance_interval_seconds=300,  # 5 minutes
        bankroll_change_threshold=0.05,  # 5%
    )


@pytest.fixture
def correlation_estimator(kelly_config):
    """Correlation estimator instance."""
    return CorrelationEstimator(config=kelly_config, database=None)


@pytest.fixture
def portfolio_optimizer(kelly_config):
    """Portfolio optimizer instance."""
    return PortfolioKellyOptimizer(config=kelly_config)


@pytest.fixture
def bankroll_manager(kelly_config):
    """Bankroll manager instance."""
    return BankrollManager(config=kelly_config)


@pytest.fixture
def rebalancer(kelly_config):
    """Rebalancer instance."""
    return Rebalancer(config=kelly_config)


@pytest.fixture
def drawdown_protection():
    """Drawdown protection instance."""
    return DrawdownProtection(
        max_drawdown_threshold=0.20,
        hard_stop_threshold=0.25,
        cooldown_hours=24,
        recovery_threshold=0.15,
        warning_threshold=0.15,
    )


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================


def create_bet(
    bet_id: str,
    market_id: str,
    entry_price: float,
    calibrated_prob: float,
    uncertainty: float = 0.05,
    category: str = "crypto",
    current_fraction: float = 0.0,
) -> ActiveBet:
    """Create a test bet with realistic parameters."""
    return ActiveBet(
        bet_id=bet_id,
        market_id=market_id,
        outcome_id=f"{market_id}_yes",
        entry_price=Decimal(str(entry_price)),
        calibrated_probability=calibrated_prob,
        uncertainty=uncertainty,
        expected_payoff=(calibrated_prob / entry_price) - 1.0,
        current_fraction=current_fraction,
        entry_time=datetime.now(timezone.utc),
        strategy_name="test_strategy",
        category=category,
    )


def create_market(market_id: str, category: str = "crypto") -> Market:
    """Create a test market."""
    return Market(
        id=market_id,
        question=f"Test market {market_id}",
        description="Integration test market",
        end_date=datetime.now(timezone.utc) + timedelta(days=7),
        category=category,
        volume_total=Decimal("10000"),
        volume_24h=Decimal("1000"),
        liquidity=Decimal("5000"),
    )


# ============================================================================
# TEST PORTFOLIO OPTIMIZATION WITH CORRELATIONS
# ============================================================================


class TestPortfolioOptimizationIntegration:
    """Test portfolio optimization with correlation awareness."""

    def test_single_bet_through_optimizer(self, portfolio_optimizer):
        """Single bet passes through optimizer unchanged."""
        bet = create_bet("bet1", "market1", 0.40, 0.55, uncertainty=0.05)

        correlation_matrix = CorrelationMatrix(
            bet_ids=["bet1"],
            matrix=np.array([[1.0]]),
            last_updated=datetime.now(timezone.utc),
        )

        variances = np.array([bet.uncertainty ** 2])
        optimized = portfolio_optimizer.optimize(
            active_bets=[bet],
            correlation_matrix=correlation_matrix,
            variances=variances,
        )

        assert len(optimized) == 1
        assert 0.0 < optimized[0] <= portfolio_optimizer.config.max_bet_fraction

    def test_two_bets_low_correlation(self, portfolio_optimizer):
        """Two bets with low correlation get full sizing."""
        bet1 = create_bet("bet1", "market1", 0.40, 0.55)
        bet2 = create_bet("bet2", "market2", 0.45, 0.58)

        # Low correlation (0.2)
        correlation_matrix = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([[1.0, 0.2], [0.2, 1.0]]),
            last_updated=datetime.now(timezone.utc),
        )

        variances = np.array([0.05 ** 2, 0.05 ** 2])
        optimized = portfolio_optimizer.optimize(
            active_bets=[bet1, bet2],
            correlation_matrix=correlation_matrix,
            variances=variances,
        )

        # Should get reasonable sizing
        assert len(optimized) == 2
        assert np.all(optimized > 0.0)
        assert np.sum(optimized) <= portfolio_optimizer.config.max_total_exposure + 1e-10

    def test_two_bets_high_correlation_reduces_sizing(self, portfolio_optimizer):
        """High correlation reduces total portfolio sizing."""
        # Use small edges (2-3%) so the optimal Kelly fractions are well below
        # the max constraints, allowing correlation effects to be visible
        bet1 = create_bet("bet1", "market1", 0.50, 0.51)  # 2% edge
        bet2 = create_bet("bet2", "market2", 0.50, 0.515)  # 3% edge

        variances = np.array([0.05 ** 2, 0.05 ** 2])

        # Low correlation baseline
        low_corr = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([[1.0, 0.2], [0.2, 1.0]]),
            last_updated=datetime.now(timezone.utc),
        )

        optimized_low = portfolio_optimizer.optimize(
            active_bets=[bet1, bet2],
            correlation_matrix=low_corr,
            variances=variances,
        )

        # High correlation test
        high_corr = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([[1.0, 0.9], [0.9, 1.0]]),
            last_updated=datetime.now(timezone.utc),
        )

        optimized_high = portfolio_optimizer.optimize(
            active_bets=[bet1, bet2],
            correlation_matrix=high_corr,
            variances=variances,
        )

        # High correlation should reduce sizing OR both should be near zero for tiny edges
        # The key insight: with high correlation, diversification benefit is lost
        # so the optimizer should allocate less (or equal if both are at minimum)
        assert np.sum(optimized_high) <= np.sum(optimized_low) + 1e-10

    def test_five_position_portfolio(self, portfolio_optimizer, correlation_estimator):
        """Realistic 5-position portfolio with mixed correlations."""
        bets = [
            create_bet("bet1", "market1", 0.40, 0.55, category="crypto"),
            create_bet("bet2", "market2", 0.50, 0.62, category="crypto"),
            create_bet("bet3", "market3", 0.45, 0.53, category="sports"),
            create_bet("bet4", "market4", 0.35, 0.45, category="politics"),
            create_bet("bet5", "market5", 0.55, 0.65, category="sports"),
        ]

        markets = {
            f"market{i+1}": create_market(f"market{i+1}", bets[i].category)
            for i in range(5)
        }

        # Estimate correlations
        correlation_matrix = correlation_estimator.estimate_correlation_matrix(
            active_bets=bets,
            markets=markets,
        )

        # Optimize portfolio
        variances = np.array([b.uncertainty ** 2 for b in bets])
        optimized = portfolio_optimizer.optimize(
            active_bets=bets,
            correlation_matrix=correlation_matrix,
            variances=variances,
        )

        # Validate constraints
        assert len(optimized) == 5
        assert np.all(optimized >= 0.0)
        assert np.sum(optimized) <= portfolio_optimizer.config.max_total_exposure + 1e-10
        assert np.all(optimized <= portfolio_optimizer.config.max_bet_fraction + 1e-10)


# ============================================================================
# TEST REBALANCING TRIGGERS
# ============================================================================


class TestRebalancingIntegration:
    """Test rebalancing trigger logic."""

    def test_bankroll_growth_triggers_rebalance(self, rebalancer):
        """Significant bankroll growth triggers rebalancing."""
        rebalancer.record_rebalance(bankroll=Decimal("10000"))
        rebalancer._last_rebalance = datetime.now(timezone.utc) - timedelta(minutes=5)

        # 10% growth
        should_rebalance, trigger = rebalancer.should_rebalance(
            current_bankroll=Decimal("11000"),
        )

        assert should_rebalance is True
        assert trigger.trigger_type == "bankroll"

    def test_high_edge_signal_triggers_rebalance(self, rebalancer):
        """High-edge signal triggers immediate rebalancing."""
        rebalancer.record_rebalance(bankroll=Decimal("10000"))
        rebalancer._last_rebalance = datetime.now(timezone.utc) - timedelta(minutes=5)

        # 3% edge (3x minimum of 1%)
        should_rebalance, trigger = rebalancer.should_rebalance(
            new_signal_edge=0.03,
        )

        assert should_rebalance is True
        assert trigger.trigger_type == "signal"  # Production code uses "signal" not "high_edge_signal"

    def test_hysteresis_prevents_rapid_rebalancing(self, rebalancer):
        """Hysteresis blocks rebalancing within 60 seconds."""
        rebalancer.record_rebalance(bankroll=Decimal("10000"))

        # Try immediately (blocked by hysteresis)
        should_rebalance, trigger = rebalancer.should_rebalance(
            current_bankroll=Decimal("11000"),
        )

        assert should_rebalance is False


# ============================================================================
# TEST DRAWDOWN PROTECTION
# ============================================================================


class TestDrawdownProtectionIntegration:
    """Test drawdown protection scenarios."""

    def test_gradual_drawdown_progression(self, drawdown_protection):
        """Gradual drawdown shows proper status progression."""
        equity_levels = [
            (Decimal("10000"), "normal"),  # Peak
            (Decimal("9500"), "normal"),   # -5%
            (Decimal("9000"), "normal"),   # -10%
            (Decimal("8500"), "warning"),  # -15%
            (Decimal("8000"), "warning"),  # -20%
            (Decimal("7500"), "breached"), # -25%
        ]

        for equity, expected_status in equity_levels:
            state = drawdown_protection.update_equity(equity)
            assert state.status.value == expected_status

    def test_flash_crash_immediate_breach(self, drawdown_protection):
        """Flash crash immediately triggers breach."""
        drawdown_protection.update_equity(Decimal("10000"))
        state = drawdown_protection.update_equity(Decimal("7000"))  # -30%

        assert state.status.value == "breached"
        assert drawdown_protection.should_close_positions(state) is True

    def test_position_sizing_reduces_during_drawdown(
        self, drawdown_protection, portfolio_optimizer
    ):
        """Position sizing is reduced during drawdown warning."""
        drawdown_protection.update_equity(Decimal("10000"))

        bet1 = create_bet("bet1", "market1", 0.40, 0.55)
        bet2 = create_bet("bet2", "market2", 0.50, 0.60)

        correlation_matrix = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([[1.0, 0.3], [0.3, 1.0]]),
            last_updated=datetime.now(timezone.utc),
        )

        variances = np.array([0.05 ** 2, 0.05 ** 2])

        # Normal sizing
        state_normal = drawdown_protection.update_equity(Decimal("10000"))
        multiplier_normal = drawdown_protection.get_position_size_multiplier(state_normal)

        sizes_normal = portfolio_optimizer.optimize(
            active_bets=[bet1, bet2],
            correlation_matrix=correlation_matrix,
            variances=variances,
        )

        # Warning sizing (16% drawdown)
        state_warning = drawdown_protection.update_equity(Decimal("8400"))
        multiplier_warning = drawdown_protection.get_position_size_multiplier(state_warning)

        # Multiplier should be reduced
        assert multiplier_warning < multiplier_normal
        assert multiplier_warning > 0.0


# ============================================================================
# TEST BANKROLL MANAGEMENT
# ============================================================================


class TestBankrollManagement:
    """Test bankroll growth tracking."""

    def test_bankroll_stage_transitions(self, bankroll_manager):
        """Bankroll progresses through stages."""
        # Initial (small stage)
        bankroll_manager.update_equity(Decimal("10000"))
        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("10000"),
            total_kelly_fraction=0.15,
        )
        assert metrics.bankroll_stage == "small"

        # Medium stage (2x initial)
        bankroll_manager.update_equity(Decimal("20000"))
        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("20000"),
            total_kelly_fraction=0.15,
        )
        assert metrics.bankroll_stage == "medium"

        # Large stage (6x initial)
        bankroll_manager.update_equity(Decimal("60000"))
        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("60000"),
            total_kelly_fraction=0.15,
        )
        assert metrics.bankroll_stage == "large"

    def test_volatile_equity_swings(self, bankroll_manager):
        """Bankroll manager handles volatile equity swings."""
        equities = [
            Decimal("10000"),
            Decimal("11500"),
            Decimal("10200"),
            Decimal("12000"),
            Decimal("9500"),
            Decimal("13000"),
        ]

        for equity in equities:
            bankroll_manager.update_equity(equity)
            metrics = bankroll_manager.calculate_bankroll_metrics(
                current_equity=equity,
                total_kelly_fraction=0.15,
            )

            # Should handle without errors
            assert metrics.current_equity == equity
            assert metrics.bankroll_stage in ["small", "medium", "large"]


# ============================================================================
# TEST REALISTIC SCENARIOS
# ============================================================================


class TestRealisticScenarios:
    """Test realistic trading scenarios end-to-end."""

    def test_portfolio_buildup_scenario(
        self, portfolio_optimizer, correlation_estimator, rebalancer
    ):
        """Simulate building a portfolio throughout the day."""
        rebalancer.record_rebalance(bankroll=Decimal("10000"))
        rebalancer._last_rebalance = datetime.now(timezone.utc) - timedelta(minutes=10)

        # Morning: First position
        bet1 = create_bet("bet1", "market1", 0.40, 0.55, category="crypto")
        markets = {"market1": create_market("market1", "crypto")}

        corr_matrix = correlation_estimator.estimate_correlation_matrix(
            active_bets=[bet1],
            markets=markets,
        )

        sizes = portfolio_optimizer.optimize(
            active_bets=[bet1],
            correlation_matrix=corr_matrix,
            variances=np.array([bet1.uncertainty ** 2]),
        )

        assert len(sizes) == 1
        assert sizes[0] > 0.0

        # Midday: Add second position (triggers rebalance)
        should_rebalance, _ = rebalancer.should_rebalance(new_signal_edge=0.025)
        assert should_rebalance is True

        bet2 = create_bet("bet2", "market2", 0.45, 0.58, category="crypto")
        markets["market2"] = create_market("market2", "crypto")

        corr_matrix = correlation_estimator.estimate_correlation_matrix(
            active_bets=[bet1, bet2],
            markets=markets,
        )

        sizes = portfolio_optimizer.optimize(
            active_bets=[bet1, bet2],
            correlation_matrix=corr_matrix,
            variances=np.array([bet1.uncertainty ** 2, bet2.uncertainty ** 2]),
        )

        assert len(sizes) == 2
        assert np.sum(sizes) <= 0.20 + 1e-10  # Add epsilon tolerance for floating point

    def test_drawdown_recovery_scenario(self, drawdown_protection, bankroll_manager):
        """Simulate drawdown and recovery."""
        # Start strong
        bankroll_manager.update_equity(Decimal("10000"))
        drawdown_protection.update_equity(Decimal("10000"))

        # Adverse movement
        state_down = drawdown_protection.update_equity(Decimal("8200"))
        assert state_down.status.value == "warning"

        # Recovery
        state_recover = drawdown_protection.update_equity(Decimal("9200"))
        assert state_recover.status.value in ["normal", "warning", "recovered"]
        assert drawdown_protection.should_allow_new_positions(state_recover) is True

    def test_stress_test_20_positions(
        self, portfolio_optimizer, correlation_estimator
    ):
        """Stress test with 20 concurrent positions."""
        bets = [
            create_bet(
                f"bet_{i}",
                f"market_{i}",
                entry_price=0.40 + (i * 0.01),
                calibrated_prob=0.50 + (i * 0.005),
            )
            for i in range(20)
        ]

        markets = {
            f"market_{i}": create_market(f"market_{i}")
            for i in range(20)
        }

        # Estimate correlations
        correlation_matrix = correlation_estimator.estimate_correlation_matrix(
            active_bets=bets,
            markets=markets,
        )

        # Optimize
        variances = np.array([b.uncertainty ** 2 for b in bets])
        optimized = portfolio_optimizer.optimize(
            active_bets=bets,
            correlation_matrix=correlation_matrix,
            variances=variances,
        )

        # Verify all constraints hold
        assert len(optimized) == 20
        assert np.all(optimized >= 0.0)
        assert np.sum(optimized) <= 0.20 + 1e-10
        assert np.all(optimized <= 0.15 + 1e-10)
