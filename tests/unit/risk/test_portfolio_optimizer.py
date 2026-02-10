"""
Unit tests for Portfolio Kelly Optimizer.

Tests the portfolio-level Kelly optimization that handles correlation-aware
position sizing to prevent over-allocation to correlated bets.
"""

from datetime import datetime, timezone
from decimal import Decimal

import numpy as np
import pytest

from polytrader.core.exceptions import OptimizationError
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix
from polytrader.risk.polymarket.kelly.portfolio_optimizer import PortfolioKellyOptimizer


@pytest.fixture
def kelly_config():
    """Standard Kelly configuration for testing."""
    config = KellyConfig(
        base_fraction=0.35,  # 35% Kelly
        max_bet_fraction=0.15,  # Max 15% per bet
        max_total_exposure=0.20,  # Max 20% total
        min_edge_threshold=0.01,  # Min 1% edge
        transaction_cost_rate=0.02,  # 2% transaction cost
    )
    return config


@pytest.fixture
def portfolio_optimizer(kelly_config):
    """Portfolio optimizer instance."""
    return PortfolioKellyOptimizer(config=kelly_config)


@pytest.fixture
def sample_bet_high_edge():
    """Sample bet with high edge (60% probability at 50% price = 10% edge)."""
    return ActiveBet(
        bet_id="bet1",
        market_id="market1",
        outcome_id="outcome1",
        entry_price=Decimal("0.50"),
        calibrated_probability=0.60,  # 10% edge
        uncertainty=0.05,
        expected_payoff=1.0,  # Win return: (1-0.5)/0.5 = 1.0
        current_fraction=0.0,
        entry_time=datetime.now(timezone.utc),
        strategy_name="test_strategy",
        category="crypto",
    )


@pytest.fixture
def sample_bet_medium_edge():
    """Sample bet with medium edge (55% probability at 50% price = 5% edge)."""
    return ActiveBet(
        bet_id="bet2",
        market_id="market2",
        outcome_id="outcome2",
        entry_price=Decimal("0.50"),
        calibrated_probability=0.55,  # 5% edge
        uncertainty=0.05,
        expected_payoff=1.0,
        current_fraction=0.0,
        entry_time=datetime.now(timezone.utc),
        strategy_name="test_strategy",
        category="politics",
    )


@pytest.fixture
def sample_bet_low_edge():
    """Sample bet with low edge (52% probability at 50% price = 2% edge)."""
    return ActiveBet(
        bet_id="bet3",
        market_id="market3",
        outcome_id="outcome3",
        entry_price=Decimal("0.50"),
        calibrated_probability=0.52,  # 2% edge
        uncertainty=0.05,
        expected_payoff=1.0,
        current_fraction=0.0,
        entry_time=datetime.now(timezone.utc),
        strategy_name="test_strategy",
        category="sports",
    )


@pytest.fixture
def sample_bet_zero_edge():
    """Sample bet with zero edge (50% probability at 50% price)."""
    return ActiveBet(
        bet_id="bet_zero",
        market_id="market_zero",
        outcome_id="outcome_zero",
        entry_price=Decimal("0.50"),
        calibrated_probability=0.50,  # No edge
        uncertainty=0.05,
        expected_payoff=1.0,
        current_fraction=0.0,
        entry_time=datetime.now(timezone.utc),
        strategy_name="test_strategy",
        category="misc",
    )


# =============================================================================
# Test: Basic Portfolio Optimization
# =============================================================================


class TestBasicPortfolioOptimization:
    """Test basic portfolio optimization functionality."""

    def test_empty_portfolio_returns_empty_array(self, portfolio_optimizer):
        """Empty bet list should return empty array."""
        result = portfolio_optimizer.optimize(
            active_bets=[],
            correlation_matrix=CorrelationMatrix(
                bet_ids=[],
                matrix=np.array([]),
                last_updated=datetime.now(timezone.utc),
            ),
            variances=np.array([]),
        )

        assert len(result) == 0
        assert isinstance(result, np.ndarray)

    def test_single_bet_returns_kelly_fraction(
        self, portfolio_optimizer, sample_bet_high_edge
    ):
        """Single bet should return its Kelly fraction (capped by max_bet_fraction)."""
        result = portfolio_optimizer.optimize(
            active_bets=[sample_bet_high_edge],
            correlation_matrix=CorrelationMatrix(
                bet_ids=["bet1"],
                matrix=np.array([[1.0]]),
                last_updated=datetime.now(timezone.utc),
            ),
            variances=np.array([0.25]),  # Variance for 50% price
        )

        assert len(result) == 1
        assert result[0] > 0
        # Should be capped by max_bet_fraction (15%)
        assert result[0] <= portfolio_optimizer.config.max_bet_fraction

    def test_two_uncorrelated_bets_independent_sizing(
        self, portfolio_optimizer, sample_bet_high_edge, sample_bet_medium_edge
    ):
        """Two uncorrelated bets should be sized independently."""
        bets = [sample_bet_high_edge, sample_bet_medium_edge]

        # Zero correlation
        correlation_matrix = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([
                [1.0, 0.0],
                [0.0, 1.0],
            ]),
            last_updated=datetime.now(timezone.utc),
        )

        variances = np.array([0.25, 0.25])

        result = portfolio_optimizer.optimize(
            active_bets=bets,
            correlation_matrix=correlation_matrix,
            variances=variances,
        )

        assert len(result) == 2
        # Both should have positive allocations
        assert result[0] > 0
        assert result[1] > 0
        # Total should respect max_total_exposure (use tolerance for floating point)
        assert np.sum(result) <= portfolio_optimizer.config.max_total_exposure + 1e-10

    def test_two_highly_correlated_bets_reduced_sizing(
        self, portfolio_optimizer, sample_bet_high_edge, sample_bet_medium_edge
    ):
        """Two highly correlated bets should have reduced total sizing."""
        bets = [sample_bet_high_edge, sample_bet_medium_edge]

        # High correlation (0.9)
        correlation_matrix = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([
                [1.0, 0.9],
                [0.9, 1.0],
            ]),
            last_updated=datetime.now(timezone.utc),
        )

        variances = np.array([0.25, 0.25])

        result_correlated = portfolio_optimizer.optimize(
            active_bets=bets,
            correlation_matrix=correlation_matrix,
            variances=variances,
        )

        # Compare to uncorrelated case
        correlation_matrix_uncorr = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([
                [1.0, 0.0],
                [0.0, 1.0],
            ]),
            last_updated=datetime.now(timezone.utc),
        )

        result_uncorrelated = portfolio_optimizer.optimize(
            active_bets=bets,
            correlation_matrix=correlation_matrix_uncorr,
            variances=variances,
        )

        # Correlated sizing should be less than uncorrelated
        assert np.sum(result_correlated) < np.sum(result_uncorrelated)


# =============================================================================
# Test: Expected Return Calculation
# =============================================================================


class TestExpectedReturnCalculation:
    """Test expected return calculation with transaction costs."""

    def test_expected_return_positive_edge(
        self, portfolio_optimizer, sample_bet_high_edge
    ):
        """Bet with positive edge should have positive expected return after fees."""
        expected_return = portfolio_optimizer._calculate_expected_return(
            sample_bet_high_edge
        )

        # 60% probability at 50% price
        # Win return: (1-0.5)/0.5 = 1.0
        # Loss return: -1.0
        # Expected before fees: 0.6 * 1.0 + 0.4 * (-1.0) = 0.2
        # Expected after 2% fees: 0.2 - 0.02 = 0.18
        assert expected_return > 0
        assert abs(expected_return - 0.18) < 0.01

    def test_expected_return_zero_edge(
        self, portfolio_optimizer, sample_bet_zero_edge
    ):
        """Bet with zero edge should have negative expected return after fees."""
        expected_return = portfolio_optimizer._calculate_expected_return(
            sample_bet_zero_edge
        )

        # 50% probability at 50% price = no edge
        # Expected before fees: 0.0
        # Expected after 2% fees: -0.02
        assert expected_return < 0
        assert abs(expected_return + 0.02) < 0.01

    def test_expected_return_zero_price(self, portfolio_optimizer):
        """Bet with zero price should return zero."""
        bet = ActiveBet(
            bet_id="bet_zero_price",
            market_id="market",
            outcome_id="outcome",
            entry_price=Decimal("0.0"),
            calibrated_probability=0.6,
            uncertainty=0.05,
            expected_payoff=0.0,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
            strategy_name="test",
        )

        expected_return = portfolio_optimizer._calculate_expected_return(bet)
        assert expected_return == 0.0


# =============================================================================
# Test: Constraint Enforcement
# =============================================================================


class TestConstraintEnforcement:
    """Test that optimizer respects constraints."""

    def test_max_bet_fraction_enforced(
        self,
        portfolio_optimizer,
        sample_bet_high_edge,
        sample_bet_medium_edge,
        sample_bet_low_edge,
    ):
        """No single bet should exceed max_bet_fraction."""
        bets = [sample_bet_high_edge, sample_bet_medium_edge, sample_bet_low_edge]

        correlation_matrix = CorrelationMatrix(
            bet_ids=["bet1", "bet2", "bet3"],
            matrix=np.array([
                [1.0, 0.0, 0.0],
                [0.0, 1.0, 0.0],
                [0.0, 0.0, 1.0],
            ]),
            last_updated=datetime.now(timezone.utc),
        )

        variances = np.array([0.25, 0.25, 0.25])

        result = portfolio_optimizer.optimize(
            active_bets=bets,
            correlation_matrix=correlation_matrix,
            variances=variances,
        )

        # All fractions should be <= max_bet_fraction
        assert np.all(result <= portfolio_optimizer.config.max_bet_fraction)

    def test_max_total_exposure_enforced(
        self,
        portfolio_optimizer,
        sample_bet_high_edge,
        sample_bet_medium_edge,
        sample_bet_low_edge,
    ):
        """Total exposure should not exceed max_total_exposure."""
        bets = [sample_bet_high_edge, sample_bet_medium_edge, sample_bet_low_edge]

        correlation_matrix = CorrelationMatrix(
            bet_ids=["bet1", "bet2", "bet3"],
            matrix=np.array([
                [1.0, 0.0, 0.0],
                [0.0, 1.0, 0.0],
                [0.0, 0.0, 1.0],
            ]),
            last_updated=datetime.now(timezone.utc),
        )

        variances = np.array([0.25, 0.25, 0.25])

        result = portfolio_optimizer.optimize(
            active_bets=bets,
            correlation_matrix=correlation_matrix,
            variances=variances,
        )

        # Total should be <= max_total_exposure (use tolerance for floating point)
        assert np.sum(result) <= portfolio_optimizer.config.max_total_exposure + 1e-10

    def test_negative_edge_bets_excluded(
        self, portfolio_optimizer, sample_bet_zero_edge
    ):
        """Bets with negative edge (after fees) should not be allocated."""
        result = portfolio_optimizer.optimize(
            active_bets=[sample_bet_zero_edge],
            correlation_matrix=CorrelationMatrix(
                bet_ids=["bet_zero"],
                matrix=np.array([[1.0]]),
                last_updated=datetime.now(timezone.utc),
            ),
            variances=np.array([0.25]),
        )

        # Should allocate zero (negative edge after fees)
        assert result[0] == 0.0


# =============================================================================
# Test: Edge Cases & Error Handling
# =============================================================================


class TestEdgeCases:
    """Test edge cases and error handling."""

    def test_variance_length_mismatch_raises_error(
        self, portfolio_optimizer, sample_bet_high_edge
    ):
        """Variance vector length must match number of bets."""
        with pytest.raises(OptimizationError) as exc_info:
            portfolio_optimizer.optimize(
                active_bets=[sample_bet_high_edge],
                correlation_matrix=CorrelationMatrix(
                    bet_ids=["bet1"],
                    matrix=np.array([[1.0]]),
                    last_updated=datetime.now(timezone.utc),
                ),
                variances=np.array([0.25, 0.30]),  # Wrong length!
            )

        assert "does not match" in str(exc_info.value).lower()

    def test_correlation_matrix_size_mismatch_raises_error(
        self, portfolio_optimizer, sample_bet_high_edge, sample_bet_medium_edge
    ):
        """Correlation matrix size must match number of bets."""
        with pytest.raises(OptimizationError) as exc_info:
            portfolio_optimizer.optimize(
                active_bets=[sample_bet_high_edge, sample_bet_medium_edge],
                correlation_matrix=CorrelationMatrix(
                    bet_ids=["bet1"],
                    matrix=np.array([[1.0]]),  # Wrong size!
                    last_updated=datetime.now(timezone.utc),
                ),
                variances=np.array([0.25, 0.25]),
            )

        assert "does not match" in str(exc_info.value).lower()

    def test_singular_correlation_matrix_uses_fallback(
        self, portfolio_optimizer, sample_bet_high_edge, sample_bet_medium_edge
    ):
        """Singular correlation matrix should trigger fallback optimization."""
        bets = [sample_bet_high_edge, sample_bet_medium_edge]

        # Perfect correlation (singular matrix)
        correlation_matrix = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([
                [1.0, 1.0],
                [1.0, 1.0],
            ]),
            last_updated=datetime.now(timezone.utc),
        )

        variances = np.array([0.25, 0.25])

        # Should not crash, should use fallback
        result = portfolio_optimizer.optimize(
            active_bets=bets,
            correlation_matrix=correlation_matrix,
            variances=variances,
        )

        assert len(result) == 2
        # Should apply significant reduction for perfect correlation
        assert np.sum(result) < 0.15  # Much less than max_total_exposure


# =============================================================================
# Test: Simplified Optimization (Fallback)
# =============================================================================


class TestSimplifiedOptimization:
    """Test simplified optimization (no scipy)."""

    def test_simplified_optimization_greedy_allocation(
        self,
        portfolio_optimizer,
        sample_bet_high_edge,
        sample_bet_medium_edge,
        sample_bet_low_edge,
    ):
        """Simplified optimization should allocate greedily by edge."""
        bets = [sample_bet_high_edge, sample_bet_medium_edge, sample_bet_low_edge]

        # Calculate expected returns
        expected_returns = np.array(
            [portfolio_optimizer._calculate_expected_return(bet) for bet in bets]
        )

        # Use simplified optimization
        result = portfolio_optimizer._optimize_simplified(bets, expected_returns)

        # Should prefer high edge bet
        assert result[0] > result[1]  # High edge > medium edge
        assert result[1] > result[2]  # Medium edge > low edge

    def test_simplified_optimization_respects_constraints(
        self,
        portfolio_optimizer,
        sample_bet_high_edge,
        sample_bet_medium_edge,
        sample_bet_low_edge,
    ):
        """Simplified optimization should respect max constraints."""
        bets = [sample_bet_high_edge, sample_bet_medium_edge, sample_bet_low_edge]

        expected_returns = np.array(
            [portfolio_optimizer._calculate_expected_return(bet) for bet in bets]
        )

        result = portfolio_optimizer._optimize_simplified(bets, expected_returns)

        # Should respect constraints
        assert np.all(result <= portfolio_optimizer.config.max_bet_fraction)
        assert np.sum(result) <= portfolio_optimizer.config.max_total_exposure


# =============================================================================
# Test: Correlation-Aware Fallback
# =============================================================================


class TestCorrelationAwareFallback:
    """Test correlation-aware fallback for singular matrices."""

    def test_fallback_applies_correlation_penalty(
        self, portfolio_optimizer, sample_bet_high_edge, sample_bet_medium_edge
    ):
        """Fallback should apply correlation penalty to reduce sizing."""
        bets = [sample_bet_high_edge, sample_bet_medium_edge]

        expected_returns = np.array(
            [portfolio_optimizer._calculate_expected_return(bet) for bet in bets]
        )

        # Create singular covariance matrix (perfect correlation)
        variances = np.array([0.25, 0.25])
        covariance_matrix = np.array([
            [0.25, 0.25],  # Perfect correlation
            [0.25, 0.25],
        ])

        result = portfolio_optimizer._optimize_correlation_aware_fallback(
            active_bets=bets,
            expected_returns=expected_returns,
            covariance_matrix=covariance_matrix,
        )

        # Should apply significant reduction
        # For correlation 1.0, penalty = sqrt(1 - 1.0) = 0.0 (100% reduction)
        # For correlation 0.9, penalty = sqrt(0.1) = 0.316 (68% reduction)
        assert np.sum(result) < 0.10  # Should be heavily reduced

    def test_fallback_handles_zero_variance(self, portfolio_optimizer):
        """Fallback should handle zero variance bets gracefully."""
        bet = ActiveBet(
            bet_id="bet_zero_var",
            market_id="market",
            outcome_id="outcome",
            entry_price=Decimal("0.99"),  # Very high probability
            calibrated_probability=0.99,
            uncertainty=0.0,
            expected_payoff=0.01,  # Very small payoff
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
            strategy_name="test",
        )

        expected_returns = np.array([0.0])
        covariance_matrix = np.array([[0.0]])  # Zero variance

        result = portfolio_optimizer._optimize_correlation_aware_fallback(
            active_bets=[bet],
            expected_returns=expected_returns,
            covariance_matrix=covariance_matrix,
        )

        # Should not crash
        assert len(result) == 1


# =============================================================================
# Test: Arbitrage Portfolio Optimization
# =============================================================================


class TestArbitragePortfolioOptimization:
    """Test arbitrage-specific portfolio optimization."""

    def test_empty_arbitrage_opportunities(self, portfolio_optimizer):
        """Empty arbitrage list should return empty dict."""
        result = portfolio_optimizer.optimize_arbitrage_portfolio(
            arbitrage_opportunities=[],
            account_equity=Decimal("10000"),
        )

        assert result == {}

    def test_single_arbitrage_opportunity(self, portfolio_optimizer):
        """Single arbitrage opportunity should be sized normally."""
        opportunities = [
            {
                "market_id": "market1",
                "edge": 0.02,  # 2% edge
                "volatility": 0.05,  # 5% vol
                "arbitrage_type": "statistical",
            }
        ]

        result = portfolio_optimizer.optimize_arbitrage_portfolio(
            arbitrage_opportunities=opportunities,
            account_equity=Decimal("10000"),
        )

        assert "market1" in result
        assert result["market1"] > Decimal("0")

    def test_correlated_arbitrage_reduces_sizing(self, portfolio_optimizer):
        """Correlated arbitrage opportunities should have reduced sizing."""
        # Create 3 crypto arbitrage opportunities (highly correlated)
        opportunities = [
            {
                "market_id": f"crypto_market_{i}",
                "edge": 0.02,
                "volatility": 0.05,
                "arbitrage_type": "statistical",
                "category": "crypto",
            }
            for i in range(3)
        ]

        result = portfolio_optimizer.optimize_arbitrage_portfolio(
            arbitrage_opportunities=opportunities,
            account_equity=Decimal("10000"),
        )

        # Total allocation should be less than 3x individual Kelly
        # (due to correlation reduction)
        total_allocation = sum(result.values())
        assert total_allocation < Decimal("6000")  # Less than 60%

    def test_arbitrage_respects_max_constraints(self, portfolio_optimizer):
        """Arbitrage optimization should respect max bet and total exposure."""
        opportunities = [
            {
                "market_id": f"market_{i}",
                "edge": 0.05,  # Large edge
                "volatility": 0.05,
                "arbitrage_type": "statistical",
            }
            for i in range(5)
        ]

        account_equity = Decimal("10000")
        result = portfolio_optimizer.optimize_arbitrage_portfolio(
            arbitrage_opportunities=opportunities,
            account_equity=account_equity,
        )

        # Each position should be <= max_bet_fraction
        for position_size in result.values():
            assert position_size <= account_equity * Decimal(
                str(portfolio_optimizer.config.max_bet_fraction)
            )

        # Total should be <= max_total_exposure
        total = sum(result.values())
        assert total <= account_equity * Decimal(
            str(portfolio_optimizer.config.max_total_exposure)
        )


# =============================================================================
# Test: Performance
# =============================================================================


class TestPerformance:
    """Test optimizer performance."""

    def test_optimization_speed_10_bets(self, portfolio_optimizer):
        """Optimization of 10 bets should complete in reasonable time."""
        import time

        # Create 10 bets with varying edges
        bets = []
        for i in range(10):
            bet = ActiveBet(
                bet_id=f"bet_{i}",
                market_id=f"market_{i}",
                outcome_id=f"outcome_{i}",
                entry_price=Decimal("0.50"),
                calibrated_probability=0.52 + i * 0.01,  # Varying edges
                uncertainty=0.05,
                expected_payoff=1.0,
                current_fraction=0.0,
                entry_time=datetime.now(timezone.utc),
                strategy_name="test_strategy",
            )
            bets.append(bet)

        # Create correlation matrix (moderate correlations)
        corr_matrix = np.eye(10)
        for i in range(10):
            for j in range(i + 1, 10):
                corr_matrix[i, j] = 0.3
                corr_matrix[j, i] = 0.3

        correlation_matrix = CorrelationMatrix(
            bet_ids=[f"bet_{i}" for i in range(10)],
            matrix=corr_matrix,
            last_updated=datetime.now(timezone.utc),
        )

        variances = np.array([0.25] * 10)

        # Time optimization
        start = time.time()
        result = portfolio_optimizer.optimize(
            active_bets=bets,
            correlation_matrix=correlation_matrix,
            variances=variances,
        )
        elapsed = time.time() - start

        # Should complete quickly (<1 second for 10 bets)
        assert elapsed < 1.0
        assert len(result) == 10

    def test_optimization_speed_50_bets(self, portfolio_optimizer):
        """Optimization of 50 bets should complete in reasonable time."""
        import time

        # Create 50 bets
        bets = []
        for i in range(50):
            bet = ActiveBet(
                bet_id=f"bet_{i}",
                market_id=f"market_{i}",
                outcome_id=f"outcome_{i}",
                entry_price=Decimal("0.50"),
                calibrated_probability=0.52 + (i % 10) * 0.01,
                uncertainty=0.05,
                expected_payoff=1.0,
                current_fraction=0.0,
                entry_time=datetime.now(timezone.utc),
                strategy_name="test_strategy",
            )
            bets.append(bet)

        # Create correlation matrix
        corr_matrix = np.eye(50)
        for i in range(50):
            for j in range(i + 1, 50):
                corr_matrix[i, j] = 0.2
                corr_matrix[j, i] = 0.2

        correlation_matrix = CorrelationMatrix(
            bet_ids=[f"bet_{i}" for i in range(50)],
            matrix=corr_matrix,
            last_updated=datetime.now(timezone.utc),
        )

        variances = np.array([0.25] * 50)

        # Time optimization
        start = time.time()
        result = portfolio_optimizer.optimize(
            active_bets=bets,
            correlation_matrix=correlation_matrix,
            variances=variances,
        )
        elapsed = time.time() - start

        # Should complete in <5 seconds for 50 bets
        assert elapsed < 5.0
        assert len(result) == 50


# =============================================================================
# Test: Configuration Variations
# =============================================================================


class TestConfigurationVariations:
    """Test optimizer behavior with different configurations."""

    def test_conservative_config_reduces_sizing(
        self, sample_bet_high_edge, sample_bet_medium_edge
    ):
        """Conservative config should result in smaller positions."""
        # Conservative config
        conservative_config = KellyConfig(
            base_fraction=0.25,  # 25% Kelly
            max_bet_fraction=0.05,  # Max 5% per bet
            max_total_exposure=0.10,  # Max 10% total
            min_edge_threshold=0.02,  # Higher threshold
            transaction_cost_rate=0.02,
        )

        conservative_optimizer = PortfolioKellyOptimizer(config=conservative_config)

        bets = [sample_bet_high_edge, sample_bet_medium_edge]

        correlation_matrix = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([
                [1.0, 0.0],
                [0.0, 1.0],
            ]),
            last_updated=datetime.now(timezone.utc),
        )

        variances = np.array([0.25, 0.25])

        result = conservative_optimizer.optimize(
            active_bets=bets,
            correlation_matrix=correlation_matrix,
            variances=variances,
        )

        # Should have smaller total allocation
        assert np.sum(result) <= 0.10  # Conservative max_total_exposure

    def test_aggressive_config_increases_sizing(
        self, sample_bet_high_edge, sample_bet_medium_edge
    ):
        """Aggressive config should result in larger positions."""
        # Aggressive config
        aggressive_config = KellyConfig(
            base_fraction=0.50,  # 50% Kelly
            max_bet_fraction=0.20,  # Max 20% per bet
            max_total_exposure=0.40,  # Max 40% total
            min_edge_threshold=0.005,  # Lower threshold
            transaction_cost_rate=0.02,
        )

        aggressive_optimizer = PortfolioKellyOptimizer(config=aggressive_config)

        bets = [sample_bet_high_edge, sample_bet_medium_edge]

        correlation_matrix = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([
                [1.0, 0.0],
                [0.0, 1.0],
            ]),
            last_updated=datetime.now(timezone.utc),
        )

        variances = np.array([0.25, 0.25])

        result = aggressive_optimizer.optimize(
            active_bets=bets,
            correlation_matrix=correlation_matrix,
            variances=variances,
        )

        # Should have larger total allocation
        assert np.sum(result) > 0.20  # More aggressive sizing
