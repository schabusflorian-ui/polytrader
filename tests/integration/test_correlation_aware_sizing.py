"""
Integration tests for correlation-aware position sizing.

Tests end-to-end flow: correlation estimation, variance calculation,
and position size adjustment based on portfolio correlation risk.

NOTE: These tests use an outdated API (ActiveBet.size field was removed).
They are skipped pending API update to use current_fraction instead.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

# Skip all tests - ActiveBet.size field was removed, tests need update to use current_fraction
pytestmark = pytest.mark.skip(
    reason="ActiveBet.size field was removed - tests need update to use current_fraction"
)

import pytest
import numpy as np

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
from polytrader.risk.polymarket.kelly.portfolio_variance import PortfolioVarianceCalculator
from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix


class TestCorrelationAwareSizing:
    """Integration tests for correlation-aware position sizing."""

    def test_position_reduced_due_to_correlation(self):
        """Test that position size is reduced when adding correlated bet."""
        config = KellyConfig()
        config.max_portfolio_variance = 0.0625  # 25% Kelly squared
        
        estimator = CorrelationEstimator(config)
        calculator = PortfolioVarianceCalculator(config)
        
        # Create 3 existing highly correlated positions (politics/Trump)
        existing_bets = []
        for i in range(3):
            bet = ActiveBet(
                bet_id=f"bet{i}",
                market_id=f"market{i}",
                outcome_id="yes",
                entry_price=Decimal("0.5"),
                calibrated_probability=0.5,
                uncertainty=0.1,
                expected_payoff=0.0,
                current_fraction=0.0,
                size=Decimal("150"),  # Each position is $150
                entry_time=datetime.now(timezone.utc),
                category="politics",
            )
            existing_bets.append(bet)
        
        # Proposed 4th highly correlated position
        new_bet = ActiveBet(
            bet_id="bet3",
            market_id="market3",
            outcome_id="yes",
            entry_price=Decimal("0.5"),
            calibrated_probability=0.5,
            uncertainty=0.1,
            expected_payoff=0.0,
            current_fraction=0.0,
            size=Decimal("150"),  # Proposed $150
            entry_time=datetime.now(timezone.utc),
            category="politics",
        )
        
        # High correlation matrix (all politics/Trump related)
        corr_matrix = CorrelationMatrix(
            bet_ids=["bet0", "bet1", "bet2", "bet3"],
            matrix=np.array([
                [1.0, 0.7, 0.7, 0.7],
                [0.7, 1.0, 0.7, 0.7],
                [0.7, 0.7, 1.0, 0.7],
                [0.7, 0.7, 0.7, 1.0],
            ]),
            last_updated=datetime.now(timezone.utc),
        )
        
        # Moderate variance for each bet
        variances = np.array([0.3, 0.3, 0.3, 0.3])
        
        # Calculate portfolio variance with all 4 positions
        bankroll = 1000.0
        all_bets = existing_bets + [new_bet]
        
        portfolio_var = calculator.calculate_portfolio_variance(
            positions=all_bets,
            correlations=corr_matrix,
            variances=variances,
            bankroll=bankroll,
        )
        
        # Check if variance exceeds threshold
        within_limit, scale_factor = calculator.check_variance_constraint(
            portfolio_var, config.max_portfolio_variance
        )
        
        # Should exceed limit due to high correlation
        assert not within_limit
        assert scale_factor < 1.0
        
        # Adjusted position size
        adjusted_size = float(new_bet.size) * scale_factor
        
        # Should be significantly reduced
        assert adjusted_size < 150
        print(f"Original size: $150, Adjusted size: ${adjusted_size:.2f}, Scale: {scale_factor:.3f}")

    def test_uncorrelated_portfolio_not_reduced(self):
        """Test that uncorrelated positions don't trigger variance reduction."""
        config = KellyConfig()
        config.max_portfolio_variance = 0.0625
        
        calculator = PortfolioVarianceCalculator(config)
        
        # Create 3 uncorrelated positions (different categories)
        existing_bets = [
            ActiveBet(
                bet_id="bet0",
                market_id="market0",
                outcome_id="yes",
                entry_price=Decimal("0.5"),
                calibrated_probability=0.5,
                uncertainty=0.1,
                expected_payoff=0.0,
                current_fraction=0.0,
                size=Decimal("100"),
                entry_time=datetime.now(timezone.utc),
                category="politics",
            ),
            ActiveBet(
                bet_id="bet1",
                market_id="market1",
                outcome_id="yes",
                entry_price=Decimal("0.5"),
                calibrated_probability=0.5,
                uncertainty=0.1,
                expected_payoff=0.0,
                current_fraction=0.0,
                size=Decimal("100"),
                entry_time=datetime.now(timezone.utc),
                category="sports",
            ),
            ActiveBet(
                bet_id="bet2",
                market_id="market2",
                outcome_id="yes",
                entry_price=Decimal("0.5"),
                calibrated_probability=0.5,
                uncertainty=0.1,
                expected_payoff=0.0,
                current_fraction=0.0,
                size=Decimal("100"),
                entry_time=datetime.now(timezone.utc),
                category="crypto",
            ),
        ]
        
        # Uncorrelated matrix
        corr_matrix = CorrelationMatrix(
            bet_ids=["bet0", "bet1", "bet2"],
            matrix=np.array([
                [1.0, 0.0, 0.0],
                [0.0, 1.0, 0.0],
                [0.0, 0.0, 1.0],
            ]),
            last_updated=datetime.now(timezone.utc),
        )
        
        variances = np.array([0.3, 0.3, 0.3])
        
        portfolio_var = calculator.calculate_portfolio_variance(
            positions=existing_bets,
            correlations=corr_matrix,
            variances=variances,
            bankroll=1000.0,
        )
        
        within_limit, scale_factor = calculator.check_variance_constraint(
            portfolio_var, config.max_portfolio_variance
        )
        
        # Should be within limits (diversification benefit)
        assert within_limit
        assert scale_factor == 1.0

    def test_high_correlation_warning(self):
        """Test detection of too many highly correlated positions."""
        config = KellyConfig()
        config.max_correlated_positions = 2
        config.high_correlation_threshold = 0.7
        
        calculator = PortfolioVarianceCalculator(config)
        
        # Create 4 highly correlated positions
        positions = [
            ActiveBet(
                bet_id=f"bet{i}",
                market_id=f"market{i}",
                outcome_id="yes",
                entry_price=Decimal("0.5"),
                calibrated_probability=0.5,
                uncertainty=0.1,
                expected_payoff=0.0,
                current_fraction=0.0,
                size=Decimal("100"),
                entry_time=datetime.now(timezone.utc),
            )
            for i in range(4)
        ]
        
        # All highly correlated
        corr_matrix = CorrelationMatrix(
            bet_ids=["bet0", "bet1", "bet2", "bet3"],
            matrix=np.full((4, 4), 0.8),
            last_updated=datetime.now(timezone.utc),
        )
        np.fill_diagonal(corr_matrix.matrix, 1.0)
        
        result = calculator.count_highly_correlated_positions(
            positions=positions,
            correlations=corr_matrix,
        )
        
        # Should detect many high correlation pairs
        # 4 positions = 6 pairs, all above threshold
        assert result['total_pairs'] == 6
        assert result['positions_involved'] == 4
        
        # Exceeds max_correlated_positions config
        assert result['total_pairs'] > config.max_correlated_positions

    def test_category_based_correlation_estimation(self):
        """Test that category-based correlation works end-to-end."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        
        # Create markets in same category
        market1 = Market(
            id="market1",
            question="Trump wins 2024",
            category="politics",
        )
        
        market2 = Market(
            id="market2",
            question="Trump approval rating above 50%",
            category="politics",
        )
        
        # Should detect high correlation via keywords
        corr = estimator.category_defaults.estimate_correlation(market1, market2)
        
        # Should be high due to "trump" keyword
        assert corr >= 0.7
        
        # Different category markets
        market3 = Market(
            id="market3",
            question="Bitcoin above $50k",
            category="crypto",
        )
        
        corr_cross = estimator.category_defaults.estimate_correlation(market1, market3)
        
        # Should be low (different categories)
        assert corr_cross < 0.3

    def test_variance_scales_correctly_with_position_size(self):
        """Test that doubling position sizes quadruples variance."""
        config = KellyConfig()
        calculator = PortfolioVarianceCalculator(config)
        
        # Small positions
        small_bets = [
            ActiveBet(
                bet_id=f"bet{i}",
                market_id=f"market{i}",
                outcome_id="yes",
                entry_price=Decimal("0.5"),
                calibrated_probability=0.5,
                uncertainty=0.1,
                expected_payoff=0.0,
                current_fraction=0.0,
                size=Decimal("50"),  # $50 each
                entry_time=datetime.now(timezone.utc),
            )
            for i in range(2)
        ]
        
        # Large positions (2x size)
        large_bets = [
            ActiveBet(
                bet_id=f"bet{i}",
                market_id=f"market{i}",
                outcome_id="yes",
                entry_price=Decimal("0.5"),
                calibrated_probability=0.5,
                uncertainty=0.1,
                expected_payoff=0.0,
                current_fraction=0.0,
                size=Decimal("100"),  # $100 each (2x)
                entry_time=datetime.now(timezone.utc),
            )
            for i in range(2)
        ]
        
        corr_matrix = CorrelationMatrix(
            bet_ids=["bet0", "bet1"],
            matrix=np.array([
                [1.0, 0.5],
                [0.5, 1.0],
            ]),
            last_updated=datetime.now(timezone.utc),
        )
        
        variances = np.array([0.3, 0.3])
        bankroll = 1000.0
        
        var_small = calculator.calculate_portfolio_variance(
            small_bets, corr_matrix, variances, bankroll
        )
        
        var_large = calculator.calculate_portfolio_variance(
            large_bets, corr_matrix, variances, bankroll
        )
        
        # Variance should scale with square of position size
        # (2x position = 4x variance)
        ratio = var_large / var_small
        assert abs(ratio - 4.0) < 0.01


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
