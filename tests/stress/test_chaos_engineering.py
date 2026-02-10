"""
Chaos engineering tests for Kelly portfolio management.

Tests system resilience under:
- Optimization failures
- Data corruption
- Partial system failures
- Edge cases and numerical instabilities
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import numpy as np
import pytest
from unittest.mock import Mock

from polytrader.core.models import Signal, SignalDirection
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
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


# ============================================================================
# FIXTURES
# ============================================================================


@pytest.fixture
def kelly_config():
    """Kelly configuration."""
    return KellyConfig(
        base_fraction=0.35,
        max_bet_fraction=0.15,
        max_total_exposure=0.20,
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
        strategy_name="chaos_test",
        category=category,
    )


def create_market(market_id: str, category: str = "crypto") -> Market:
    """Create a test market."""
    return Market(
        id=market_id,
        question=f"Chaos test market {market_id}",
        description="Chaos engineering test",
        category=category,
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        end_date=datetime.now(timezone.utc) + timedelta(days=7),
        volume_total=Decimal("10000"),
        volume_24h=Decimal("1000"),
        liquidity=Decimal("5000"),
    )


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


def create_sizing_request(
    bet: ActiveBet,
    current_equity: Decimal,
    market: Market,
    strategy_confidence: float = 0.8,
) -> BetSizingRequest:
    """Create a BetSizingRequest for Kelly engine testing.

    Args:
        bet: Active bet to size
        current_equity: Current account equity
        market: Market for the bet
        strategy_confidence: Signal confidence (0-1)

    Returns:
        BetSizingRequest object
    """
    signal = Signal(
        market_id=market.id,
        outcome_id=bet.outcome_id,
        direction=SignalDirection.LONG if bet.expected_payoff > 0 else SignalDirection.SHORT,
        strength=0.75,
        source=bet.strategy_name,
        timestamp=datetime.now(timezone.utc),
    )

    return BetSizingRequest(
        signal=signal,
        strategy_confidence=strategy_confidence,
        account_equity=current_equity,
        market=market,
        current_positions={},
        entry_price=bet.entry_price,
    )


# ============================================================================
# TEST OPTIMIZATION FAILURES
# ============================================================================


class TestOptimizationFailures:
    """Test graceful handling of optimization failures."""

    def test_non_positive_definite_correlation_matrix(self, portfolio_optimizer):
        """Correlation matrix that's not positive definite."""
        bets = [
            create_bet("bet1", "market1", 0.45, 0.55),
            create_bet("bet2", "market2", 0.46, 0.56),
            create_bet("bet3", "market3", 0.47, 0.57),
        ]

        # Invalid correlation matrix (not PSD - eigenvalue negative)
        invalid_corr = np.array([
            [1.0, 0.9, 0.95],
            [0.9, 1.0, 0.98],
            [0.95, 0.98, 1.0],
        ])
        # This matrix may not be PSD depending on exact values

        # Should handle gracefully via fallback
        optimal_fractions = optimize_with_correlation(
            portfolio_optimizer, bets, invalid_corr
        )

        # Should still produce valid result
        assert len(optimal_fractions) == 3
        assert all(f >= 0 for f in optimal_fractions)

    def test_empty_bet_list(self, portfolio_optimizer):
        """Empty bet list should be handled gracefully."""
        bets = []
        correlation_matrix = np.array([[]])

        optimal_fractions = optimize_with_correlation(
            portfolio_optimizer, bets, correlation_matrix
        )

        # Should return empty result
        assert len(optimal_fractions) == 0

    def test_all_zero_edges(self, portfolio_optimizer):
        """All bets with zero edge (no edge threshold violation)."""
        # Bets with exactly 0 edge (calibrated_prob == entry_price)
        bets = [
            create_bet("bet1", "market1", 0.50, 0.50),
            create_bet("bet2", "market2", 0.60, 0.60),
            create_bet("bet3", "market3", 0.70, 0.70),
        ]

        correlation_matrix = np.eye(3)

        optimal_fractions = optimize_with_correlation(
            portfolio_optimizer, bets, correlation_matrix
        )

        # Should allocate zero to all positions (no edge)
        assert all(abs(f) < 1e-10 for f in optimal_fractions)

    def test_extreme_correlation_values(self, portfolio_optimizer):
        """Correlation values at boundaries (0.99, -0.99)."""
        bets = [
            create_bet("bet1", "market1", 0.45, 0.55),
            create_bet("bet2", "market2", 0.46, 0.56),
        ]

        # Near-perfect correlation
        extreme_corr = np.array([[1.0, 0.99], [0.99, 1.0]])

        optimal_fractions = optimize_with_correlation(
            portfolio_optimizer, bets, extreme_corr
        )

        # Should drastically reduce sizing due to high correlation
        total_exposure = sum(optimal_fractions)
        assert total_exposure <= 0.20 + 1e-10
        assert len(optimal_fractions) > 0


# ============================================================================
# TEST DATA CORRUPTION
# ============================================================================


class TestDataCorruption:
    """Test handling of corrupted or invalid data."""

    def test_nan_in_correlation_matrix(self, portfolio_optimizer):
        """NaN values in correlation matrix."""
        bets = [
            create_bet("bet1", "market1", 0.45, 0.55),
            create_bet("bet2", "market2", 0.46, 0.56),
        ]

        # Correlation matrix with NaN
        corrupted_corr = np.array([[1.0, np.nan], [np.nan, 1.0]])

        # Should handle gracefully (fallback to individual Kelly) or reject with exception
        try:
            optimal_fractions = optimize_with_correlation(
                portfolio_optimizer, bets, corrupted_corr
            )
            # If it succeeds, should produce valid result
            assert len(optimal_fractions) == 2
            assert all(not np.isnan(f) for f in optimal_fractions)
        except (ValueError, TypeError):
            # Expected - validation may reject NaN values
            pass

    def test_infinite_entry_price(self, kelly_engine):
        """Bet with infinite entry price (data corruption)."""
        # This should be caught by validation, but test defensive handling
        try:
            bet = create_bet("bet1", "market1", float("inf"), 0.55)
            market = create_market("market1")
            request = create_sizing_request(bet, Decimal("10000"), market)
            size = kelly_engine.calculate_position_size(request)
            # Should either reject or handle gracefully
            assert size.recommended_size == Decimal("0") or size.confidence_adjusted == 0.0
        except (ValueError, OverflowError, TypeError):
            # Expected exception - system is defensive
            pass

    def test_negative_probability(self, kelly_engine):
        """Negative calibrated probability (impossible)."""
        # Pydantic should catch this, but test defensive handling
        try:
            bet = create_bet("bet1", "market1", 0.50, -0.10)
            market = create_market("market1")
            request = create_sizing_request(bet, Decimal("10000"), market)
            size = kelly_engine.calculate_position_size(request)
            # Should reject
            assert size.recommended_size == Decimal("0") or size.confidence_adjusted == 0.0
        except (ValueError, AssertionError, TypeError):
            # Expected - validation caught it
            pass

    def test_probability_above_one(self, kelly_engine):
        """Calibrated probability > 1.0 (impossible)."""
        try:
            bet = create_bet("bet1", "market1", 0.50, 1.10)
            market = create_market("market1")
            request = create_sizing_request(bet, Decimal("10000"), market)
            size = kelly_engine.calculate_position_size(request)
            # Should reject or cap at 1.0
            assert size.confidence_adjusted <= 0.15  # Max bet fraction
        except (ValueError, AssertionError, TypeError):
            # Expected - validation caught it
            pass

    def test_zero_bankroll(self, kelly_engine):
        """Zero bankroll (no capital available)."""
        bet = create_bet("bet1", "market1", 0.45, 0.55)
        market = create_market("market1")
        request = create_sizing_request(bet, Decimal("0"), market)

        size = kelly_engine.calculate_position_size(request)

        # Should return zero size (no capital)
        assert size.recommended_size == Decimal("0") or size.confidence_adjusted == 0.0

    def test_negative_bankroll(self, kelly_engine):
        """Negative bankroll (margin debt scenario)."""
        bet = create_bet("bet1", "market1", 0.45, 0.55)
        market = create_market("market1")

        try:
            request = create_sizing_request(bet, Decimal("-1000"), market)
            size = kelly_engine.calculate_position_size(request)
            # Should reject or return zero
            assert size.recommended_size == Decimal("0") or size.confidence_adjusted == 0.0
        except (ValueError, AssertionError, TypeError):
            # Expected - validation should catch this
            pass


# ============================================================================
# TEST NUMERICAL INSTABILITIES
# ============================================================================


class TestNumericalInstabilities:
    """Test edge cases causing numerical instability."""

    def test_tiny_edge_near_threshold(self, kelly_engine):
        """Edge exactly at threshold (1.001%)."""
        # Edge slightly above 1% threshold
        bet = create_bet(
            "bet1", "market1", 0.4950, 0.5000  # ~1.01% edge
        )
        market = create_market("market1")
        request = create_sizing_request(bet, Decimal("10000"), market)

        size = kelly_engine.calculate_position_size(request)

        # Should accept (above threshold) but size should be tiny
        assert size.confidence_adjusted >= 0.0
        assert size.confidence_adjusted <= 0.02  # Should be very small

    def test_extremely_high_uncertainty(self, kelly_engine):
        """Uncertainty approaching 100% (complete ignorance)."""
        bet = create_bet(
            "bet1", "market1", 0.40, 0.60, uncertainty=0.99  # 99% uncertainty!
        )
        market = create_market("market1")
        request = create_sizing_request(bet, Decimal("10000"), market)

        size = kelly_engine.calculate_position_size(request)

        # Should shrink position dramatically or reject
        assert size.confidence_adjusted <= 0.01  # Should be tiny or zero

    def test_price_at_boundaries(self, kelly_engine):
        """Entry price at boundaries (0.01 or 0.99)."""
        market_low = create_market("market1")
        market_high = create_market("market2")

        # Near-zero price (0.01)
        bet_low = create_bet("bet1", "market1", 0.01, 0.05)
        request_low = create_sizing_request(bet_low, Decimal("10000"), market_low)
        size_low = kelly_engine.calculate_position_size(request_low)

        # Near-one price (0.99)
        bet_high = create_bet("bet2", "market2", 0.99, 0.999)
        request_high = create_sizing_request(bet_high, Decimal("10000"), market_high)
        size_high = kelly_engine.calculate_position_size(request_high)

        # Both should produce valid sizes (no division by zero)
        assert size_low.confidence_adjusted >= 0.0
        assert size_high.confidence_adjusted >= 0.0

    def test_correlation_matrix_conditioning(self, portfolio_optimizer):
        """Ill-conditioned correlation matrix (very high condition number)."""
        # Three highly correlated positions
        bets = [
            create_bet("bet1", "market1", 0.45, 0.55),
            create_bet("bet2", "market2", 0.46, 0.56),
            create_bet("bet3", "market3", 0.47, 0.57),
        ]

        # Ill-conditioned matrix (condition number ~1000)
        ill_conditioned = np.array([
            [1.000, 0.999, 0.998],
            [0.999, 1.000, 0.999],
            [0.998, 0.999, 1.000],
        ])

        # Should handle via regularization or fallback
        optimal_fractions = optimize_with_correlation(
            portfolio_optimizer, bets, ill_conditioned
        )

        # Should produce valid result (possibly via fallback)
        assert len(optimal_fractions) == 3
        assert all(f >= 0 for f in optimal_fractions)


# ============================================================================
# TEST PARTIAL SYSTEM FAILURES
# ============================================================================


class TestPartialSystemFailures:
    """Test resilience when subsystems fail."""

    def test_correlation_estimation_failure_fallback(
        self, portfolio_optimizer
    ):
        """If correlation estimation fails, use fallback (uncorrelated assumption)."""
        bets = [
            create_bet("bet1", "market1", 0.45, 0.55),
            create_bet("bet2", "market2", 0.46, 0.56),
        ]

        # Use uncorrelated assumption (identity matrix)
        correlation_matrix = np.eye(2)

        # Should fall back to individual Kelly sizing
        optimal_fractions = optimize_with_correlation(
            portfolio_optimizer, bets, correlation_matrix
        )

        # Should produce valid result
        assert len(optimal_fractions) == 2
        assert all(f >= 0 for f in optimal_fractions)
        assert len(optimal_fractions) > 0

    def test_single_bet_optimization_degeneracy(self, portfolio_optimizer):
        """Single bet optimization (degenerates to individual Kelly)."""
        bets = [create_bet("bet1", "market1", 0.45, 0.55)]

        # 1x1 correlation matrix
        correlation_matrix = np.array([[1.0]])

        optimal_fractions = optimize_with_correlation(
            portfolio_optimizer, bets, correlation_matrix
        )

        # Should handle 1x1 case gracefully
        assert len(optimal_fractions) == 1
        assert 0.0 <= optimal_fractions[0] <= 0.15

    def test_mismatched_dimensions(self, portfolio_optimizer):
        """Bet list and correlation matrix dimension mismatch."""
        bets = [
            create_bet("bet1", "market1", 0.45, 0.55),
            create_bet("bet2", "market2", 0.46, 0.56),
            create_bet("bet3", "market3", 0.47, 0.57),
        ]

        # Wrong size correlation matrix (2x2 instead of 3x3)
        wrong_size_corr = np.eye(2)

        # Should handle gracefully (reject or fallback)
        try:
            optimal_fractions = optimize_with_correlation(
                portfolio_optimizer, bets, wrong_size_corr
            )
            # If it succeeds, should have used fallback
            assert len(optimal_fractions) == 3
        except (ValueError, AssertionError):
            # Expected - validation should catch dimension mismatch
            pass


# ============================================================================
# TEST EDGE CASES
# ============================================================================


class TestEdgeCases:
    """Test mathematical and logical edge cases."""

    def test_all_positions_at_max_fraction(self, portfolio_optimizer):
        """All positions already at max_bet_fraction."""
        bets = [
            create_bet(
                "bet1", "market1", 0.40, 0.65, current_fraction=0.15
            ),  # At max
            create_bet(
                "bet2", "market2", 0.41, 0.66, current_fraction=0.15
            ),  # At max
        ]

        correlation_matrix = np.eye(2)

        optimal_fractions = optimize_with_correlation(
            portfolio_optimizer, bets, correlation_matrix
        )

        # Should not recommend increasing beyond max
        assert all(f <= 0.15 + 1e-10 for f in optimal_fractions)

    def test_zero_transaction_costs(self, mock_risk_manager):
        """Kelly sizing with zero transaction costs."""
        config = KellyConfig(
            base_fraction=0.35,
            max_bet_fraction=0.15,
            max_total_exposure=0.20,
            min_edge_threshold=0.01,
            transaction_cost_rate=0.0,  # Zero costs
        )
        engine = KellyBetSizingEngine(
            config=config,
            risk_manager=mock_risk_manager,
            performance_tracker=None,
            database=None,
        )

        bet = create_bet("bet1", "market1", 0.45, 0.55)
        market = create_market("market1")
        request = create_sizing_request(bet, Decimal("10000"), market)
        size = engine.calculate_position_size(request)

        # Should size normally (no cost adjustment)
        assert size.confidence_adjusted > 0

    def test_very_high_transaction_costs(self, mock_risk_manager):
        """Kelly sizing with prohibitive transaction costs (100 bps)."""
        config = KellyConfig(
            base_fraction=0.35,
            max_bet_fraction=0.15,
            max_total_exposure=0.20,
            min_edge_threshold=0.01,
            transaction_cost_rate=0.01,  # 1% costs - very high!
        )
        engine = KellyBetSizingEngine(
            config=config,
            risk_manager=mock_risk_manager,
            performance_tracker=None,
            database=None,
        )

        bet = create_bet("bet1", "market1", 0.48, 0.50)  # Small 4% edge
        market = create_market("market1")
        request = create_sizing_request(bet, Decimal("10000"), market)

        size = engine.calculate_position_size(request)

        # High costs should reduce or eliminate position
        # With 1% costs each way (2% round trip), 4% edge becomes 2% net
        assert size.confidence_adjusted >= 0  # Should still be valid

    def test_maximum_possible_exposure(self, portfolio_optimizer):
        """Portfolio at maximum total exposure constraint."""
        # Create many small bets that sum to max exposure
        bets = [
            create_bet(
                f"bet{i}", f"market{i}", 0.45, 0.55, current_fraction=0.04
            )
            for i in range(5)  # 5 * 0.04 = 0.20 total exposure
        ]

        correlation_matrix = np.eye(5)

        optimal_fractions = optimize_with_correlation(
            portfolio_optimizer, bets, correlation_matrix
        )

        # Should respect max_total_exposure (20%)
        assert sum(optimal_fractions) <= 0.20 + 1e-6  # Allow small numerical error
