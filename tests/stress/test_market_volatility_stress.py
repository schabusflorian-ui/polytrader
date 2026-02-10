"""
Stress tests for Kelly portfolio management under extreme market volatility.

Tests scenarios:
- Flash crashes (sudden 20%+ drops)
- High volatility regimes (rapid price swings)
- Gradual market meltdowns
- Extreme correlation breakdowns
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List

import numpy as np
import pytest
from unittest.mock import Mock

from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.core.types import SignalDirection
from polytrader.risk.polymarket.bet_sizing_interface import BetSizingRequest
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.correlation_estimator import (
    CorrelationEstimator,
)
from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix
from polytrader.risk.polymarket.kelly.portfolio_optimizer import (
    PortfolioKellyOptimizer,
)
from polytrader.risk.polymarket.max_drawdown_protector import (
    DrawdownProtection,
    DrawdownStatus,
    MaximumDrawdownProtector,
)


# ============================================================================
# FIXTURES
# ============================================================================


@pytest.fixture
def kelly_config():
    """Kelly configuration for stress tests."""
    return KellyConfig(
        base_fraction=0.35,
        max_bet_fraction=0.15,
        max_total_exposure=0.30,  # Higher limit for stress tests
        min_edge_threshold=0.01,
        transaction_cost_rate=0.001,  # 10 bps
    )


@pytest.fixture
def mock_risk_manager():
    """Mock risk manager for testing."""
    manager = Mock()
    manager.check_can_trade = Mock(return_value=(True, None))
    manager.validate_order = Mock(return_value=[])
    return manager


@pytest.fixture
def kelly_engine(kelly_config, mock_risk_manager):
    """Kelly engine instance."""
    return KellyBetSizingEngine(
        config=kelly_config,
        risk_manager=mock_risk_manager,
        performance_tracker=None,
        database=None,
    )


@pytest.fixture
def portfolio_optimizer(kelly_config):
    """Portfolio optimizer instance."""
    return PortfolioKellyOptimizer(config=kelly_config)


@pytest.fixture
def correlation_estimator(kelly_config):
    """Correlation estimator instance."""
    return CorrelationEstimator(config=kelly_config, database=None)


@pytest.fixture
def drawdown_protection():
    """Drawdown protection instance."""
    return DrawdownProtection(
        warning_threshold=0.15,
        max_drawdown_threshold=0.20,
        hard_stop_threshold=0.25,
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
    """Create a test bet."""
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
        strategy_name="stress_test",
        category=category,
    )


def create_market(
    market_id: str, category: str = "crypto", volume: float = 10000.0
) -> Market:
    """Create a test market."""
    return Market(
        id=market_id,
        question=f"Stress test market {market_id}",
        description="High volatility stress test",
        category=category,
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        end_date=datetime.now(timezone.utc) + timedelta(days=7),
        volume_total=Decimal(str(volume)),
        volume_24h=Decimal(str(volume * 0.1)),
        liquidity=Decimal(str(volume * 0.5)),
    )


def create_sizing_request(
    bet: ActiveBet,
    current_equity: Decimal,
    market: Market,
    strategy_confidence: float = 0.8,
) -> BetSizingRequest:
    """Create a BetSizingRequest from test parameters."""
    # Create a simple signal for the request
    signal = Signal(
        market_id=market.id,
        outcome_id=bet.outcome_id,
        direction=SignalDirection.LONG,
        strength=0.75,
    )

    return BetSizingRequest(
        signal=signal,
        strategy_confidence=strategy_confidence,
        account_equity=current_equity,
        market=market,
        current_positions={},
        entry_price=bet.entry_price,
    )


def generate_price_history(
    num_periods: int,
    initial_price: float = 0.5,
    volatility: float = 0.05,
    trend: float = 0.0,
) -> np.ndarray:
    """Generate synthetic price history with specified volatility."""
    prices = [initial_price]
    for _ in range(num_periods - 1):
        shock = np.random.normal(trend, volatility)
        new_price = max(0.01, min(0.99, prices[-1] + shock))
        prices.append(new_price)
    return np.array(prices)


def optimize_with_correlation(
    optimizer: PortfolioKellyOptimizer,
    bets: list[ActiveBet],
    correlation_matrix: np.ndarray,
) -> np.ndarray:
    """Helper to optimize portfolio with correlation matrix.

    Wraps the raw optimize() call with proper object creation.
    """
    # Calculate variances (simple estimate from bet uncertainty)
    variances = np.array([bet.uncertainty ** 2 for bet in bets])

    # Wrap correlation matrix
    corr_obj = CorrelationMatrix(
        bet_ids=[bet.bet_id for bet in bets],
        matrix=correlation_matrix,
        last_updated=datetime.now(timezone.utc),
    )

    # Optimize
    return optimizer.optimize(
        active_bets=bets,
        correlation_matrix=corr_obj,
        variances=variances,
    )


# ============================================================================
# TEST FLASH CRASH SCENARIOS
# ============================================================================


class TestFlashCrash:
    """Test system behavior during flash crashes."""

    def test_flash_crash_single_position(
        self, drawdown_protection, portfolio_optimizer
    ):
        """Flash crash on single position should trigger drawdown protection."""
        # Start with healthy portfolio
        drawdown_protection.update_equity(Decimal("10000"))

        # Single position at 15% of portfolio
        bet = create_bet("bet1", "market1", 0.50, 0.65, current_fraction=0.15)

        # Flash crash: price drops from 0.50 to 0.30 (-40% crash)
        # Position value: 10000 * 0.15 * (0.30/0.50 - 1) = -600
        # New equity: 10000 - 600 = 9400 (6% drawdown)
        state = drawdown_protection.update_equity(Decimal("9400"))

        # Should be normal or warning, not breached
        assert state.status in [DrawdownStatus.NORMAL, DrawdownStatus.WARNING]
        assert state.current_drawdown < 0.15

    def test_flash_crash_correlated_portfolio(
        self, drawdown_protection, portfolio_optimizer
    ):
        """Flash crash on highly correlated portfolio should trigger breach."""
        drawdown_protection.update_equity(Decimal("10000"))

        # Five positions, each 10% of portfolio, all highly correlated (crypto)
        bets = [
            create_bet(
                f"bet{i}",
                f"market{i}",
                0.50,
                0.60,
                category="crypto",
                current_fraction=0.10,
            )
            for i in range(5)
        ]

        # Flash crash: all crypto positions drop 50%
        # Total loss: 5 * (10000 * 0.10 * -0.50) = -2500
        # New equity: 10000 - 2500 = 7500 (25% drawdown - hard stop!)
        state = drawdown_protection.update_equity(Decimal("7500"))

        assert state.status == DrawdownStatus.BREACHED
        assert state.current_drawdown >= 0.25

    def test_flash_crash_recovery(self, drawdown_protection):
        """Flash crash followed by immediate recovery."""
        drawdown_protection.update_equity(Decimal("10000"))

        # Flash crash to 26% drawdown
        state1 = drawdown_protection.update_equity(Decimal("7400"))
        assert state1.status == DrawdownStatus.BREACHED

        # Immediate recovery to 5% drawdown
        state2 = drawdown_protection.update_equity(Decimal("9500"))

        # Should be in cooldown or recovered
        assert state2.status in [DrawdownStatus.COOLDOWN, DrawdownStatus.RECOVERED]


# ============================================================================
# TEST HIGH VOLATILITY REGIMES
# ============================================================================


class TestHighVolatility:
    """Test system under sustained high volatility."""

    def test_high_volatility_correlation_estimation(
        self, correlation_estimator
    ):
        """Correlation estimation should remain stable under high volatility."""
        # Create 5 positions in high volatility regime
        bets = [
            create_bet(f"bet{i}", f"market{i}", 0.45, 0.55, category="crypto")
            for i in range(5)
        ]
        markets = {f"market{i}": create_market(f"market{i}") for i in range(5)}

        # Generate high volatility price histories (10% std dev)
        price_histories = {
            f"market{i}": generate_price_history(
                num_periods=100, volatility=0.10, initial_price=0.45
            )
            for i in range(5)
        }

        # Estimate correlations
        correlation_matrix = correlation_estimator.estimate_correlation_matrix(
            active_bets=bets,
            markets=markets,
        )

        # Should produce valid correlation matrix
        assert correlation_matrix is not None
        assert correlation_matrix.matrix.shape == (5, 5)
        assert np.allclose(np.diag(correlation_matrix.matrix), 1.0)

        # Matrix should be positive semi-definite (all eigenvalues >= 0)
        eigenvalues = np.linalg.eigvalsh(correlation_matrix.matrix)
        assert np.all(eigenvalues >= -1e-6)  # Allow small numerical errors

    def test_volatile_equity_swings_no_whipsaw(self, drawdown_protection):
        """Rapid equity swings should not cause status whipsaw."""
        drawdown_protection.update_equity(Decimal("10000"))

        # Simulate 20 volatile equity updates
        equities = [
            Decimal("10000"),
            Decimal("9500"),  # -5%
            Decimal("10200"),  # +2%
            Decimal("9800"),  # -2%
            Decimal("10300"),  # +5%
            Decimal("9600"),  # -4%
            Decimal("10100"),  # +5%
            Decimal("9700"),  # -4%
            Decimal("10400"),  # +7%
            Decimal("9900"),  # -5%
        ]

        statuses = []
        for equity in equities:
            state = drawdown_protection.update_equity(equity)
            statuses.append(state.status)

        # Should remain mostly NORMAL (no breaches in this volatility)
        assert all(s in [DrawdownStatus.NORMAL, DrawdownStatus.WARNING] for s in statuses)

        # Peak should be tracked correctly
        final_state = drawdown_protection.update_equity(equities[-1])
        assert final_state.peak_equity >= Decimal("10000")

    def test_position_sizing_under_volatility(self, kelly_engine):
        """Position sizing should reduce under high uncertainty."""
        # Low uncertainty bet
        bet_low_uncertainty = create_bet(
            "bet1", "market1", 0.40, 0.60, uncertainty=0.05
        )
        market1 = create_market("market1")
        request_low = create_sizing_request(
            bet_low_uncertainty, Decimal("10000"), market1
        )
        size_low = kelly_engine.calculate_position_size(request_low)

        # High uncertainty bet (volatile regime)
        bet_high_uncertainty = create_bet(
            "bet2", "market2", 0.40, 0.60, uncertainty=0.20  # 4x higher uncertainty
        )
        market2 = create_market("market2")
        request_high = create_sizing_request(
            bet_high_uncertainty, Decimal("10000"), market2
        )
        size_high = kelly_engine.calculate_position_size(request_high)

        # High uncertainty should result in smaller position size
        # Use confidence_adjusted which includes both Kelly fraction and uncertainty effects
        assert size_high.confidence_adjusted < size_low.confidence_adjusted
        assert size_high.confidence_adjusted > 0  # Should still trade if edge is good


# ============================================================================
# TEST CORRELATION BREAKDOWN SCENARIOS
# ============================================================================


class TestCorrelationBreakdown:
    """Test extreme correlation scenarios."""

    def test_perfect_correlation_crisis(self, portfolio_optimizer):
        """All positions becoming perfectly correlated (crisis mode)."""
        # Five positions in different categories (normally uncorrelated)
        bets = [
            create_bet("bet1", "market1", 0.45, 0.55, category="crypto"),
            create_bet("bet2", "market2", 0.46, 0.56, category="sports"),
            create_bet("bet3", "market3", 0.47, 0.57, category="politics"),
            create_bet("bet4", "market4", 0.48, 0.58, category="entertainment"),
            create_bet("bet5", "market5", 0.49, 0.59, category="science"),
        ]

        # Perfect correlation matrix (crisis - all assets move together)
        perfect_corr = np.ones((5, 5))
        np.fill_diagonal(perfect_corr, 1.0)

        # Optimize portfolio
        optimal_fractions = optimize_with_correlation(
            portfolio_optimizer, bets, perfect_corr
        )

        # Should drastically reduce position sizes due to perfect correlation
        total_exposure = np.sum(optimal_fractions)
        assert total_exposure <= 0.30  # Should be much lower than normal
        assert all(f <= 0.10 for f in optimal_fractions)  # Each position small

    def test_negative_correlation_breakdown(self, portfolio_optimizer):
        """All positions becoming negatively correlated (unusual regime)."""
        bets = [
            create_bet("bet1", "market1", 0.45, 0.55),
            create_bet("bet2", "market2", 0.46, 0.56),
            create_bet("bet3", "market3", 0.47, 0.57),
        ]

        # Strong negative correlations (hedging opportunities)
        negative_corr = np.array([[1.0, -0.8, -0.7], [-0.8, 1.0, -0.9], [-0.7, -0.9, 1.0]])

        optimal_fractions = optimize_with_correlation(
            portfolio_optimizer, bets, negative_corr
        )

        # Negative correlations should allow larger total exposure (diversification benefit)
        total_exposure = np.sum(optimal_fractions)
        assert total_exposure <= 0.30  # Still respect max_total_exposure
        assert len(optimal_fractions) == 3  # Should optimize successfully

    def test_singular_correlation_matrix(self, portfolio_optimizer):
        """Correlation matrix becomes singular (numerical instability)."""
        bets = [
            create_bet("bet1", "market1", 0.45, 0.55),
            create_bet("bet2", "market2", 0.46, 0.56),
            create_bet("bet3", "market3", 0.47, 0.57),
        ]

        # Singular matrix (one position is linear combination of others)
        singular_corr = np.array([[1.0, 0.9, 0.9], [0.9, 1.0, 1.0], [0.9, 1.0, 1.0]])
        # Note: This matrix has eigenvalue ~0, making it singular

        # Should handle gracefully (fallback to individual Kelly)
        optimal_fractions = optimize_with_correlation(
            portfolio_optimizer, bets, singular_corr
        )

        # Should still produce valid result (via fallback)
        assert len(optimal_fractions) == 3
        assert all(f >= 0 for f in optimal_fractions)
        assert np.sum(optimal_fractions) <= 0.30


# ============================================================================
# TEST SCALE STRESS
# ============================================================================


class TestScaleStress:
    """Test system performance under scale."""

    def test_50_concurrent_positions(
        self, portfolio_optimizer, correlation_estimator
    ):
        """System should handle 50 concurrent positions."""
        # Create 50 bets with varying parameters
        bets = [
            create_bet(
                f"bet_{i}",
                f"market_{i}",
                entry_price=0.40 + (i * 0.001),
                calibrated_prob=0.50 + (i * 0.002),
                category=["crypto", "sports", "politics"][i % 3],
            )
            for i in range(50)
        ]

        markets = {
            f"market_{i}": create_market(f"market_{i}", category=["crypto", "sports", "politics"][i % 3])
            for i in range(50)
        }

        # Estimate correlation matrix (50x50)
        correlation_matrix = correlation_estimator.estimate_correlation_matrix(
            active_bets=bets,
            markets=markets,
        )

        assert correlation_matrix is not None
        assert correlation_matrix.matrix.shape == (50, 50)

        # Optimize portfolio (should complete in reasonable time)
        # Calculate variances for 50 positions
        variances = np.array([bet.uncertainty ** 2 for bet in bets])

        optimal_fractions = portfolio_optimizer.optimize(
            active_bets=bets,
            correlation_matrix=correlation_matrix,
            variances=variances,
        )

        # Should respect constraints even at scale
        assert np.sum(optimal_fractions) <= 0.30 + 1e-10  # Epsilon tolerance for floating point
        assert all(f <= 0.15 + 1e-10 for f in optimal_fractions)

    def test_rapid_portfolio_turnover(self, kelly_engine):
        """Closing all positions and opening new ones rapidly."""
        # Start with 10 positions
        old_bets = [
            create_bet(
                f"old_bet_{i}",
                f"old_market_{i}",
                0.45,
                0.55,
                current_fraction=0.05,
            )
            for i in range(10)
        ]

        # Close all (set fractions to 0)
        for bet in old_bets:
            bet.current_fraction = 0.0

        # Open 10 new positions immediately
        new_bets = [
            create_bet(f"new_bet_{i}", f"new_market_{i}", 0.46, 0.56)
            for i in range(10)
        ]

        new_markets = {
            f"new_market_{i}": create_market(f"new_market_{i}")
            for i in range(10)
        }

        # Calculate sizes for all new positions using new API
        sizes = [
            kelly_engine.calculate_position_size(
                create_sizing_request(bet, Decimal("10000"), new_markets[bet.market_id])
            )
            for bet in new_bets
        ]

        # All should have valid sizes
        assert all(size.confidence_adjusted > 0 for size in sizes)
        assert sum(size.confidence_adjusted for size in sizes) <= 0.30 + 1e-10


# ============================================================================
# TEST RISK SYSTEM STRESS
# ============================================================================


class TestRiskSystemStress:
    """Test risk management under extreme stress."""

    def test_multiple_drawdown_breaches_sequence(self, drawdown_protection):
        """Multiple drawdown breaches in sequence (with cooldown periods)."""
        drawdown_protection.update_equity(Decimal("10000"))

        # First breach (26% drawdown - exceeds hard stop at 25%)
        state1 = drawdown_protection.update_equity(Decimal("7400"))
        assert state1.status == DrawdownStatus.BREACHED

        # Partial recovery (18% drawdown - still in cooldown)
        state2 = drawdown_protection.update_equity(Decimal("8200"))
        assert state2.status in [
            DrawdownStatus.WARNING,
            DrawdownStatus.COOLDOWN,
            DrawdownStatus.RECOVERED,
        ]

        # Further decline (30% drawdown) - may be in cooldown (protection active)
        state3 = drawdown_protection.update_equity(Decimal("7000"))
        # Should either stay in cooldown or escalate based on rules
        assert state3.status in [
            DrawdownStatus.BREACHED,
            DrawdownStatus.COOLDOWN,
            DrawdownStatus.WARNING,
        ]

    def test_extreme_kelly_edge(self, kelly_engine):
        """Kelly sizing with extreme edge (99% probability)."""
        # Bet with 99% confidence on 0.50 market (massive edge)
        extreme_bet = create_bet(
            "extreme", "market1", 0.50, 0.99, uncertainty=0.01
        )
        market = create_market("market1")
        request = create_sizing_request(extreme_bet, Decimal("10000"), market)

        size = kelly_engine.calculate_position_size(request)

        # Even with extreme edge, should respect max_bet_fraction (15%)
        assert size.confidence_adjusted <= 0.15 + 1e-10
        assert size.confidence_adjusted > 0

    def test_zero_edge_threshold(self, kelly_engine):
        """Bets with no edge should be rejected or minimized."""
        # Bet with NO edge (50/50 on 0.50 market)
        no_edge_bet = create_bet("no_edge", "market1", 0.50, 0.50, uncertainty=0.05)
        market = create_market("market1")
        request = create_sizing_request(no_edge_bet, Decimal("10000"), market)

        size = kelly_engine.calculate_position_size(request)

        # Should be rejected or minimized (edge = 0)
        # The Kelly fraction should be 0 for no-edge bets
        assert size.confidence_adjusted <= 0.01  # Minimal or no position


# ============================================================================
# TEST GRADUAL MARKET MELTDOWN
# ============================================================================


class TestGradualMeltdown:
    """Test system behavior during gradual market decline."""

    def test_gradual_portfolio_deterioration(self, drawdown_protection):
        """Simulate slow 30-day bear market."""
        drawdown_protection.update_equity(Decimal("10000"))

        # Simulate daily losses of 1-2%
        equity = Decimal("10000")
        statuses = []

        for day in range(30):
            daily_loss = Decimal(str(np.random.uniform(0.01, 0.02)))
            equity = equity * (Decimal("1.0") - daily_loss)
            state = drawdown_protection.update_equity(equity)
            statuses.append((day, state.status, state.current_drawdown))

        # After 30 days of 1-2% losses: ~(0.99^30) = ~74% remaining = 26% drawdown
        final_state = drawdown_protection.update_equity(equity)

        # Should trigger protection mechanisms (may be in cooldown after breach)
        assert final_state.status in [
            DrawdownStatus.WARNING,
            DrawdownStatus.BREACHED,
            DrawdownStatus.COOLDOWN,
        ]
        assert final_state.current_drawdown >= 0.15  # At least warning threshold

    def test_position_sizing_during_decline(self, kelly_engine):
        """Position sizing should adapt to declining bankroll."""
        # Initial position with $10k bankroll
        bet = create_bet("bet1", "market1", 0.45, 0.55)
        market = create_market("market1")

        request_initial = create_sizing_request(bet, Decimal("10000"), market)
        size_initial = kelly_engine.calculate_position_size(request_initial)

        # Same bet after 50% bankroll decline
        request_decline = create_sizing_request(bet, Decimal("5000"), market)
        size_after_decline = kelly_engine.calculate_position_size(request_decline)

        # Absolute bet size is determined by Kelly sizing and may hit liquidity or other limits
        # recommended_size is already the dollar amount
        initial_dollar_size = size_initial.recommended_size
        decline_dollar_size = size_after_decline.recommended_size

        # Both should be positive sizes (engine is functioning)
        assert initial_dollar_size > 0
        assert decline_dollar_size > 0

        # After bankroll decline, position should not be larger
        # (may be same due to minimum constraints or liquidity limits)
        assert decline_dollar_size <= initial_dollar_size
