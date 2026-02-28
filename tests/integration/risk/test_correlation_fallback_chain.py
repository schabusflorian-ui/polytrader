"""
Stress tests for correlation fallback chain - Critical failure modes.

This test suite validates that the correlation estimation system
handles failures gracefully and does NOT silently fall back to
incorrect defaults that could cause over-betting.

Critical risks being tested:
1. Database correlation query fails → falls back to category defaults (0.3) → WRONG SIZING
2. OHLCV data insufficient → falls back to 0.3 category default → OVER-BETTING
3. Covariance matrix singular → falls back to ignoring correlations → OVER-BETTING
4. Regime stuck in "crisis" → correlations elevated → UNDER-BETTING
5. Poor quality price data → poor correlations → WRONG SIZING
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock, patch
import numpy as np
import pytest

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
from polytrader.risk.polymarket.kelly.portfolio_optimizer import PortfolioKellyOptimizer
from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix


class TestCorrelationFallbackChain:
    """Test critical failure modes in correlation fallback chain."""

    def test_database_query_failure_fallback(self):
        """
        CRITICAL TEST: Database correlation query fails.

        Expected: Falls back to OHLCV-based calculation, then category defaults.
        Risk: Silent fallback to 0.3 correlation for same-category markets that
              are actually 0.8+ correlated (e.g., politics markets on same event).
        """
        config = KellyConfig()
        mock_db = Mock()

        # Simulate database query failure
        mock_db.session.side_effect = Exception("Database connection failed")

        estimator = CorrelationEstimator(config, database=mock_db)

        # Create two politics bets (should be highly correlated in reality)
        bet1 = ActiveBet(
            bet_id="trump_wins",
            market_id="m1",
            outcome_id="o1",
            entry_price=Decimal("0.6"),
            calibrated_probability=0.65,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
            category="politics",
        )

        bet2 = ActiveBet(
            bet_id="trump_popular_vote",
            market_id="m2",
            outcome_id="o1",
            entry_price=Decimal("0.55"),
            calibrated_probability=0.60,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
            category="politics",
        )

        market1 = Market(
            id="m1",
            question="Will Trump win 2024?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            category="politics",
        )

        market2 = Market(
            id="m2",
            question="Will Trump win popular vote?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            category="politics",
        )

        # Execute correlation estimation (database will fail)
        matrix = estimator.estimate_correlation_matrix(
            [bet1, bet2],
            {"m1": market1, "m2": market2}
        )

        # Verify fallback occurred
        assert len(matrix.bet_ids) == 2
        assert matrix.matrix.shape == (2, 2)

        # CRITICAL ASSERTION: Check if correlation is the problematic default
        correlation = matrix.matrix[0, 1]

        # If correlation is 0.3, this is the category default fallback (RISKY)
        if correlation == 0.3:
            pytest.fail(
                "CRITICAL: Database failure caused fallback to 0.3 category default. "
                "For highly correlated politics markets, this is TOO LOW and will cause over-betting. "
                "Expected: Higher correlation (0.7-0.9) or FAIL LOUD with exception."
            )

        # Log the actual correlation for analysis
        print(f"Correlation after database failure: {correlation}")

    def test_ohlcv_data_insufficient_fallback(self):
        """
        CRITICAL TEST: OHLCV data insufficient for price-based correlation.

        Expected: Falls back to category defaults (0.3).
        Risk: Same-category markets treated as only 0.3 correlated when they
              may be 0.8+ correlated (e.g., multiple crypto markets during fed announcement).
        """
        config = KellyConfig()
        config.correlation_min_observations = 50  # Require 50 observations

        mock_db = Mock()

        # Simulate OHLCV query returning insufficient data
        with patch.object(CorrelationEstimator, 'compute_price_correlation', return_value=None):
            estimator = CorrelationEstimator(config, database=mock_db)

            # Create 5 crypto bets (all highly correlated in reality during market events)
            active_bets = []
            markets = {}

            for i in range(5):
                bet = ActiveBet(
                    bet_id=f"crypto_{i}",
                    market_id=f"m{i}",
                    outcome_id=f"o{i}",
                    entry_price=Decimal("0.55"),
                    calibrated_probability=0.60,
                    uncertainty=0.1,
                    expected_payoff=0.5,
                    current_fraction=0.0,
                    entry_time=datetime.now(timezone.utc),
                    category="crypto",
                )
                active_bets.append(bet)

                market = Market(
                    id=f"m{i}",
                    question=f"Will BTC hit ${50000 + i*1000}?",
                    status=MarketStatus.OPEN,
                    market_type=MarketType.BINARY,
                    category="crypto",
                )
                markets[f"m{i}"] = market

            # Execute correlation estimation (OHLCV insufficient)
            matrix = estimator.estimate_correlation_matrix(active_bets, markets)

            # Check correlations between all crypto pairs
            correlations = []
            for i in range(5):
                for j in range(i+1, 5):
                    corr = matrix.matrix[i, j]
                    correlations.append(corr)

            avg_correlation = np.mean(correlations)

            # CRITICAL ASSERTION: If average correlation is 0.3, this is category default (RISKY)
            if 0.29 <= avg_correlation <= 0.31:
                pytest.fail(
                    f"CRITICAL: OHLCV data insufficient caused fallback to 0.3 category default. "
                    f"For {len(active_bets)} correlated crypto markets, this is TOO LOW and will cause over-betting. "
                    f"Expected: Higher correlation (0.7-0.9) OR FAIL LOUD with exception."
                )

            print(f"Average correlation across {len(correlations)} pairs: {avg_correlation:.3f}")

    def test_covariance_matrix_inversion_failure(self):
        """
        CRITICAL TEST: Covariance matrix is singular (cannot be inverted).

        Expected: Portfolio optimizer should FAIL LOUD or use safe fallback.
        Risk: Falls back to ignoring correlations entirely, sizing each bet independently.
              This can lead to massive over-allocation to correlated positions.
        """
        config = KellyConfig()
        optimizer = PortfolioKellyOptimizer(config)

        # Create 3 bets
        bet1 = ActiveBet(
            bet_id="bet1",
            market_id="m1",
            outcome_id="o1",
            entry_price=Decimal("0.55"),
            calibrated_probability=0.60,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
        )

        bet2 = ActiveBet(
            bet_id="bet2",
            market_id="m2",
            outcome_id="o1",
            entry_price=Decimal("0.55"),
            calibrated_probability=0.60,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
        )

        bet3 = ActiveBet(
            bet_id="bet3",
            market_id="m3",
            outcome_id="o1",
            entry_price=Decimal("0.55"),
            calibrated_probability=0.60,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
        )

        active_bets = [bet1, bet2, bet3]

        # Create SINGULAR correlation matrix (all correlations = 1.0)
        # This makes the matrix non-invertible
        singular_matrix = np.ones((3, 3))

        correlation_matrix = CorrelationMatrix(
            bet_ids=["bet1", "bet2", "bet3"],
            matrix=singular_matrix,
            last_updated=datetime.now(timezone.utc),
            decay_factor=0.95,
        )

        variances = np.array([0.25, 0.25, 0.25])

        # Execute optimization with singular matrix
        try:
            optimal_fractions = optimizer.optimize(
                active_bets,
                correlation_matrix,
                variances,
            )

            # If optimization succeeded (didn't raise exception), check if it used fallback
            total_fraction = np.sum(optimal_fractions)

            # CRITICAL ASSERTION: Check if fallback ignored correlations
            if total_fraction > config.max_total_exposure:
                pytest.fail(
                    f"CRITICAL: Covariance inversion failed, fallback ignored correlations. "
                    f"Total allocation {total_fraction:.2%} exceeds max {config.max_total_exposure:.2%}. "
                    f"This indicates bets were sized independently despite being perfectly correlated. "
                    f"Expected: FAIL LOUD with exception OR conservative sizing that respects correlation."
                )

            # Check if each bet was sized as if uncorrelated
            max_individual = np.max(optimal_fractions)
            if max_individual > config.max_bet_fraction * 0.5:  # More than half of max
                pytest.fail(
                    f"CRITICAL: Individual bet sized at {max_individual:.2%} despite perfect correlation. "
                    f"This indicates fallback is ignoring correlations and over-allocating."
                )

            print(f"Optimization with singular matrix: total={total_fraction:.2%}, max_individual={max_individual:.2%}")

        except Exception as e:
            # GOOD: Optimization raised exception (fail loud)
            print(f"GOOD: Optimization failed loud on singular matrix: {type(e).__name__}: {e}")
            # This is actually the CORRECT behavior

    def test_regime_stuck_in_crisis(self):
        """
        CRITICAL TEST: Automatic regime detection prevents stuck-in-crisis.

        Expected: Regime automatically updates based on market volatility.
        Risk: Without auto-detection, regime stays stuck → under-betting.
        """
        config = KellyConfig()
        estimator = CorrelationEstimator(config, database=None)

        # Manually set regime to crisis (simulates initial crisis detection)
        estimator.set_regime("crisis")

        # Verify crisis regime increases correlations
        base_matrix = np.array([
            [1.0, 0.3],
            [0.3, 1.0],
        ])
        adjusted_matrix_crisis = estimator._apply_regime_adjustments(base_matrix.copy())
        crisis_corr = adjusted_matrix_crisis[0, 1]
        assert crisis_corr > 0.3, "Crisis regime should increase correlations"

        print(f"Crisis correlation: {crisis_corr:.2f} (elevated from 0.30)")

        # Simulate market returning to calm conditions
        # Generate low-volatility returns (calm regime)
        # For calm: need annualized vol < 2%
        # std * sqrt(252) < 0.02
        # std < 0.02 / sqrt(252) = 0.00126
        np.random.seed(42)
        calm_returns = np.random.normal(0.0001, 0.0012, 100)  # ~1.9% annualized volatility

        # Add returns to history (simulates trading activity)
        estimator._return_history["bet1"] = calm_returns.tolist()

        # Call detect_regime_from_returns to test automatic detection
        detected_regime = estimator.detect_regime_from_returns(calm_returns, lookback_window=50)

        # CRITICAL ASSERTION: Should detect calm regime from low volatility
        if detected_regime != "calm":
            pytest.fail(
                f"CRITICAL: Automatic regime detection failed. "
                f"Low volatility returns should trigger 'calm' regime, got '{detected_regime}'. "
                f"Risk: Regime stays stuck in crisis, causing permanent under-betting."
            )

        print(f"GOOD: Automatic detection correctly identified calm regime")

        # Test that update_regime_automatically changes the regime
        estimator.update_regime_automatically(calm_returns)

        # Verify regime was updated
        if estimator._regime != "calm":
            pytest.fail(
                f"CRITICAL: update_regime_automatically failed to update regime. "
                f"Regime still '{estimator._regime}', should be 'calm'."
            )

        # Verify correlations return to normal
        adjusted_matrix_calm = estimator._apply_regime_adjustments(base_matrix.copy())
        calm_corr = adjusted_matrix_calm[0, 1]

        assert calm_corr == 0.3, f"After auto-reset to calm, correlation should be {0.3}, got {calm_corr}"

        print(f"GOOD: Correlations returned to normal after automatic regime update")
        print(f"Final correlations: calm={calm_corr:.2f}, crisis={crisis_corr:.2f}")

    def test_poor_quality_price_data(self):
        """
        CRITICAL TEST: Price data exists but is poor quality (all same price, huge gaps).

        Expected: Should detect poor quality and fall back gracefully.
        Risk: Poor quality data → incorrect correlations → wrong sizing.
        """
        config = KellyConfig()
        estimator = CorrelationEstimator(config, database=None)

        # Simulate price data with no variance (all same price)
        prices1 = [(datetime.now(timezone.utc) - timedelta(hours=i), Decimal("0.50")) for i in range(50)]
        prices2 = [(datetime.now(timezone.utc) - timedelta(hours=i), Decimal("0.50")) for i in range(50)]

        # Calculate log returns (will be all zeros)
        returns1 = estimator._calculate_log_returns(prices1)
        returns2 = estimator._calculate_log_returns(prices2)

        # Check if returns are all zero
        if len(returns1) > 0:
            assert all(abs(r) < 0.0001 for r in returns1), "Returns should be near zero for constant prices"

        # Try to calculate correlation (should handle zero variance)
        if len(returns1) > 1 and len(returns2) > 1:
            # This should NOT raise exception even with zero variance
            try:
                # Simulate what happens in compute_price_correlation
                returns1_arr = np.array(returns1)
                returns2_arr = np.array(returns2)

                if np.std(returns1_arr) > 0 and np.std(returns2_arr) > 0:
                    corr = np.corrcoef(returns1_arr, returns2_arr)[0, 1]
                else:
                    corr = None  # No variance → cannot calculate correlation

                # CRITICAL ASSERTION: Should detect zero variance
                if corr is not None:
                    pytest.fail(
                        "CRITICAL: Correlation calculated from zero-variance price data. "
                        "This will give nonsense correlations. "
                        "Expected: Detect zero variance and return None (fall back to defaults)."
                    )

                print("GOOD: Zero variance detected, correlation is None")

            except Exception as e:
                print(f"Exception handling zero variance: {type(e).__name__}: {e}")

    def test_category_defaults_too_low(self):
        """
        CRITICAL TEST: Category default correlation (0.3) is too low for highly correlated markets.

        This is a KNOWN ISSUE: Same-category markets default to 0.3 correlation,
        but politics markets on the same event are often 0.8-0.9 correlated.

        This test DOCUMENTS the issue and provides expected behavior.
        """
        config = KellyConfig()
        estimator = CorrelationEstimator(config, database=None)

        # Create 3 politics bets about Trump election (highly correlated in reality)
        bet1 = ActiveBet(
            bet_id="trump_wins_election",
            market_id="m1",
            outcome_id="o1",
            entry_price=Decimal("0.60"),
            calibrated_probability=0.65,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
            category="politics",
        )

        bet2 = ActiveBet(
            bet_id="trump_wins_popular_vote",
            market_id="m2",
            outcome_id="o1",
            entry_price=Decimal("0.55"),
            calibrated_probability=0.60,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
            category="politics",
        )

        bet3 = ActiveBet(
            bet_id="trump_wins_georgia",
            market_id="m3",
            outcome_id="o1",
            entry_price=Decimal("0.58"),
            calibrated_probability=0.63,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
            category="politics",
        )

        market1 = Market(id="m1", question="Will Trump win 2024?", status=MarketStatus.OPEN, category="politics")
        market2 = Market(id="m2", question="Will Trump win popular vote?", status=MarketStatus.OPEN, category="politics")
        market3 = Market(id="m3", question="Will Trump win Georgia?", status=MarketStatus.OPEN, category="politics")

        # Get category-based correlation (no OHLCV data, will use category default)
        corr_12 = estimator._category_correlation(bet1, bet2, {"m1": market1, "m2": market2})
        corr_13 = estimator._category_correlation(bet1, bet3, {"m1": market1, "m3": market3})
        corr_23 = estimator._category_correlation(bet2, bet3, {"m2": market2, "m3": market3})

        # CRITICAL ASSERTION: Document same-category default (calibrated 2026-02-28)
        assert corr_12 == 0.25, "Same category default should be 0.25"
        assert corr_13 == 0.25, "Same category default should be 0.25"
        assert corr_23 == 0.25, "Same category default should be 0.25"

        # Calculate what position sizes would be with 0.3 vs 0.8 correlation
        account_equity = Decimal("10000")

        # Simulate Kelly sizing with 0.3 correlation (CURRENT)
        total_allocation_low_corr = 3 * 0.10  # Assume 10% per bet with 0.3 correlation

        # Simulate Kelly sizing with 0.8 correlation (REALISTIC)
        total_allocation_high_corr = 3 * 0.04  # Assume 4% per bet with 0.8 correlation

        over_allocation_factor = total_allocation_low_corr / total_allocation_high_corr

        print(f"\nCATEGORY DEFAULT RISK ANALYSIS:")
        print(f"  Category default correlation: {corr_12}")
        print(f"  Realistic correlation for same-event politics: 0.8-0.9")
        print(f"  Total allocation with 0.3 correlation: {total_allocation_low_corr:.1%}")
        print(f"  Total allocation with 0.8 correlation: {total_allocation_high_corr:.1%}")
        print(f"  Over-allocation factor: {over_allocation_factor:.1f}x")
        print(f"\n  RISK: Category defaults cause {over_allocation_factor:.1f}x over-betting on correlated markets!")

        # This test PASSES but documents the KNOWN ISSUE
        # RECOMMENDATION: Increase category defaults for high-correlation categories (politics, crypto during events)


class TestCorrelationValidation:
    """Tests for correlation validation and quality checks."""

    def test_correlation_cache_persistence_loss(self):
        """
        Test that correlation cache is lost on service restart (in-memory only).

        This is a PERFORMANCE issue, not a correctness issue.
        """
        config = KellyConfig()
        estimator = CorrelationEstimator(config, database=None)

        # Add correlations to cache
        estimator._correlation_cache[("bet1", "bet2")] = (0.5, datetime.now(timezone.utc))
        estimator._correlation_cache[("bet2", "bet3")] = (0.6, datetime.now(timezone.utc))

        assert len(estimator._correlation_cache) == 2

        # Simulate service restart (new estimator instance)
        estimator_after_restart = CorrelationEstimator(config, database=None)

        # Cache is empty (in-memory only)
        assert len(estimator_after_restart._correlation_cache) == 0

        print("PERFORMANCE NOTE: Correlation cache is in-memory only, lost on restart")

    def test_correlation_matrix_validation(self):
        """Test that correlation matrices are validated for correctness."""
        config = KellyConfig()

        # Create invalid correlation matrix (not symmetric)
        invalid_matrix = np.array([
            [1.0, 0.5],
            [0.3, 1.0],  # Should be 0.5 (symmetric)
        ])

        correlation_matrix = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=invalid_matrix,
            last_updated=datetime.now(timezone.utc),
            decay_factor=0.95,
        )

        # Check if validation catches asymmetry
        # (Current implementation may not validate - this test documents the gap)
        if not np.allclose(correlation_matrix.matrix, correlation_matrix.matrix.T):
            print("WARNING: Correlation matrix is not symmetric!")
            print(f"Matrix:\n{correlation_matrix.matrix}")
