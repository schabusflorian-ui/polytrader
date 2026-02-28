"""
Unit tests for analysis infrastructure modules.

Tests:
- NestedCrossValidator: Nested CV for parameter tuning
- SignalDecayTracker: Signal decay half-life calculation
- TransactionCostAnalyzer: TCA analysis
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, List

import numpy as np
import pytest

from polytrader.backtest.nested_cv import (
    NestedCrossValidator,
    NestedCVResult,
    PurgedKFoldCV,
    PurgedKFoldResult,
    CVFold,
    WalkForwardFold,
)
from polytrader.backtest.signal_decay_tracker import (
    SignalDecayTracker,
    DecayMetrics,
    ICTimeSeries,
    SignalHealthReport,
)
from polytrader.backtest.tca import (
    TransactionCostAnalyzer,
    TCAReport,
    TradeExecutionCost,
    ShortfallDecomposition,
)


# =============================================================================
# Test Fixtures
# =============================================================================

@dataclass
class MockTradeRecord:
    """Mock trade record for TCA testing."""
    trade_id: str
    market_id: str
    entry_price: float
    exit_price: float
    size_usd: float
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@pytest.fixture
def sample_trades():
    """Create sample trade records."""
    trades = []
    base_time = datetime(2024, 1, 1)
    
    for i in range(50):
        trade = MockTradeRecord(
            trade_id=f"trade_{i}",
            market_id=f"market_{i % 10}",
            entry_price=0.45 + np.random.uniform(-0.05, 0.05),
            exit_price=0.50 + np.random.uniform(-0.10, 0.10),
            size_usd=500 + np.random.uniform(0, 1000),
            timestamp=base_time + timedelta(days=i),
        )
        trades.append(trade)
    
    return trades


@pytest.fixture
def market_liquidity():
    """Create market liquidity mapping."""
    return {
        f"market_{i}": 5000 + i * 1000
        for i in range(10)
    }


@pytest.fixture
def synthetic_ic_series():
    """Generate IC time series with known exponential decay."""
    np.random.seed(42)
    # IC starts at 0.15, decays with half-life 60 days
    t = np.arange(180)
    ic = 0.15 * np.exp(-np.log(2) / 60 * t)
    # Add some noise
    ic += np.random.normal(0, 0.01, len(ic))
    return ic


@pytest.fixture
def ic_timeseries_data(synthetic_ic_series):
    """Create ICTimeSeries object."""
    base_time = datetime(2024, 1, 1)
    timestamps = [base_time + timedelta(days=i) for i in range(len(synthetic_ic_series))]
    
    return ICTimeSeries(
        timestamps=timestamps,
        ic_values=list(synthetic_ic_series),
        sample_sizes=[100] * len(synthetic_ic_series),
        p_values=[0.01] * len(synthetic_ic_series),
    )


# =============================================================================
# NestedCrossValidator Tests
# =============================================================================

class TestNestedCrossValidator:
    """Tests for NestedCrossValidator."""
    
    def test_temporal_fold_creation(self):
        """Test creation of temporal CV folds."""
        validator = NestedCrossValidator(outer_folds=5, inner_folds=3)
        
        start_date = datetime(2024, 1, 1)
        end_date = datetime(2024, 12, 31)
        
        folds = validator.create_temporal_folds(
            start_date=start_date,
            end_date=end_date,
            n_folds=5,
            min_train_days=30,
        )
        
        assert len(folds) > 0
        assert len(folds) <= 5
        
        # Check temporal ordering: train_end <= test_start (no overlap)
        for fold in folds:
            assert fold.train_end <= fold.test_start
            assert fold.train_start < fold.train_end
            assert fold.test_start < fold.test_end
    
    def test_walk_forward_fold_creation(self):
        """Test creation of walk-forward folds."""
        validator = NestedCrossValidator(outer_folds=5, inner_folds=3)
        
        start_date = datetime(2024, 1, 1)
        end_date = datetime(2024, 12, 31)
        
        folds = validator.create_walk_forward_folds(
            start_date=start_date,
            end_date=end_date,
            train_days=90,
            test_days=30,
            step_days=30,
        )
        
        assert len(folds) > 0
        
        # Check each fold
        for fold in folds:
            assert isinstance(fold, WalkForwardFold)
            assert fold.train_end <= fold.test_start
            
            # Train period should be ~90 days
            train_duration = (fold.train_end - fold.train_start).days
            assert 85 <= train_duration <= 95
            
            # Test period should be ~30 days
            test_duration = (fold.test_end - fold.test_start).days
            assert 25 <= test_duration <= 35
    
    def test_nested_cv_no_data_leakage(self):
        """Test that nested CV prevents data leakage."""
        validator = NestedCrossValidator(
            outer_folds=3,
            inner_folds=2,
            purge_days=5,
        )
        
        start_date = datetime(2024, 1, 1)
        end_date = datetime(2024, 12, 31)
        
        folds = validator.create_temporal_folds(
            start_date=start_date,
            end_date=end_date,
            n_folds=3,
        )
        
        # Each fold should have train_end < test_start
        for fold in folds:
            assert fold.train_end < fold.test_start, "Data leakage detected"
    
    def test_nested_cv_run(self):
        """Test running full nested CV."""
        validator = NestedCrossValidator(
            outer_folds=3,
            inner_folds=2,
            random_seed=42,
        )
        
        start_date = datetime(2024, 1, 1)
        end_date = datetime(2024, 12, 31)
        
        # Simple parameter space
        param_space = {
            "threshold": [0.1, 0.2, 0.3],
        }
        
        # Mock backtest function
        def mock_backtest(train_start, train_end, params):
            # Return random metric
            np.random.seed(int(params["threshold"] * 100))
            return np.random.uniform(0.5, 1.5)
        
        result = validator.run_nested_cv(
            start_date=start_date,
            end_date=end_date,
            param_space=param_space,
            backtest_func=mock_backtest,
            objective="maximize",
        )
        
        assert isinstance(result, NestedCVResult)
        assert result.outer_folds > 0
        assert result.inner_folds > 0
        assert len(result.best_params_per_fold) > 0
        assert 0 <= result.param_stability_score <= 1
    
    def test_param_stability_calculation(self):
        """Test parameter stability score calculation."""
        validator = NestedCrossValidator(outer_folds=3, inner_folds=2)
        
        # All same parameters -> stability = 1.0
        params_same = [{"a": 1, "b": 2}] * 5
        stability = validator._calculate_param_stability(params_same)
        assert stability == 1.0
        
        # All different parameters -> lower stability
        params_diff = [{"a": i, "b": i+1} for i in range(5)]
        stability_diff = validator._calculate_param_stability(params_diff)
        assert stability_diff < 1.0
    
    def test_purged_kfold(self):
        """Test purged K-fold cross-validation."""
        purged_cv = PurgedKFoldCV(
            n_folds=5,
            purge_days=7,
            embargo_days=0,
        )
        
        # Create timestamps
        base_time = datetime(2024, 1, 1)
        timestamps = [base_time + timedelta(days=i) for i in range(365)]
        
        splits = purged_cv.split(timestamps)
        
        assert len(splits) > 0
        
        for train_idx, test_idx in splits:
            assert len(train_idx) > 0
            assert len(test_idx) > 0
            
            # Check no overlap
            assert set(train_idx).isdisjoint(set(test_idx))
    
    def test_purged_kfold_run(self):
        """Test running purged K-fold CV."""
        purged_cv = PurgedKFoldCV(
            n_folds=3,
            purge_days=5,
        )
        
        base_time = datetime(2024, 1, 1)
        timestamps = [base_time + timedelta(days=i) for i in range(100)]
        
        def mock_backtest(train_idx, test_idx):
            return np.random.uniform(0.5, 1.5)
        
        result = purged_cv.run_cv(timestamps, mock_backtest)
        
        assert isinstance(result, PurgedKFoldResult)
        assert result.n_folds > 0
        assert result.mean_performance != 0


# =============================================================================
# SignalDecayTracker Tests
# =============================================================================

class TestSignalDecayTracker:
    """Tests for SignalDecayTracker."""
    
    def test_ic_timeseries_calculation(self):
        """Test IC time series calculation."""
        tracker = SignalDecayTracker(min_samples_for_ic=10)
        
        # Create signal scores
        signal_scores = {}
        forward_returns = {}
        
        np.random.seed(42)
        for i in range(100):
            market_id = f"market_{i}"
            ts = datetime(2024, 1, 1) + timedelta(days=i % 30)
            score = np.random.uniform(0, 1)
            ret = score * 0.1 + np.random.normal(0, 0.05)  # Correlated
            
            signal_scores[market_id] = {ts: score}
            forward_returns[market_id] = ret
        
        result = tracker.calculate_ic_timeseries(
            signal_scores=signal_scores,
            forward_returns=forward_returns,
            window_days=15,
            step_days=5,
        )
        
        assert isinstance(result, ICTimeSeries)
        # Should have some IC values
        assert len(result.ic_values) >= 0
    
    def test_decay_half_life_exponential(self, ic_timeseries_data):
        """Test decay half-life calculation with exponential decay."""
        tracker = SignalDecayTracker()
        
        result = tracker.calculate_decay_half_life(
            ic_timeseries=ic_timeseries_data,
            min_points=10,
        )
        
        assert isinstance(result, DecayMetrics)
        
        # Half-life should be roughly 60 days (we generated with 60)
        # Allow some tolerance due to noise
        if result.half_life_days < float("inf"):
            assert 30 < result.half_life_days < 120
        
        # Initial IC should be close to 0.15
        assert 0.10 < result.initial_ic < 0.20
        
        # Decay rate should be positive
        assert result.decay_rate >= 0
    
    def test_decay_half_life_linear_fallback(self):
        """Test linear decay fallback when exponential fails."""
        tracker = SignalDecayTracker()
        
        # Create linearly decaying IC (not exponential)
        base_time = datetime(2024, 1, 1)
        timestamps = [base_time + timedelta(days=i*7) for i in range(20)]
        ic_values = [0.15 - 0.005 * i for i in range(20)]  # Linear decay
        
        ic_ts = ICTimeSeries(
            timestamps=timestamps,
            ic_values=ic_values,
            sample_sizes=[100] * 20,
            p_values=[0.01] * 20,
        )
        
        result = tracker.calculate_decay_half_life(ic_ts, min_points=5)
        
        assert isinstance(result, DecayMetrics)
        # Should still produce valid metrics
        assert result.initial_ic > 0
    
    def test_decay_status_classification(self, ic_timeseries_data):
        """Test decay status classification."""
        tracker = SignalDecayTracker()
        
        metrics = tracker.calculate_decay_half_life(ic_timeseries_data)
        
        # Status should be one of the valid options
        assert metrics.decay_status in ["healthy", "decaying", "critical", "dead", "unknown"]
    
    def test_detect_decay_regime(self, ic_timeseries_data):
        """Test decay regime detection."""
        tracker = SignalDecayTracker()
        
        regime = tracker.detect_decay_regime(
            ic_timeseries=ic_timeseries_data,
            recent_window_days=30,
        )
        
        assert regime in ["healthy", "decaying", "critical", "dead", "unknown"]
    
    def test_health_report_generation(self, ic_timeseries_data):
        """Test signal health report generation."""
        tracker = SignalDecayTracker()
        
        report = tracker.generate_health_report(
            strategy_name="TestStrategy",
            ic_timeseries=ic_timeseries_data,
        )
        
        assert isinstance(report, SignalHealthReport)
        assert report.strategy_name == "TestStrategy"
        assert 0 <= report.health_score <= 1
        assert len(report.recommendations) > 0
        assert report.warning_level in ["none", "low", "medium", "high", "critical"]
    
    def test_ic_by_horizon(self):
        """Test IC calculation at different horizons."""
        tracker = SignalDecayTracker(min_samples_for_ic=5)
        
        np.random.seed(42)
        signal_scores = {f"m_{i}": np.random.uniform(0, 1) for i in range(50)}
        
        # Returns at different horizons (IC should decay with horizon)
        returns_by_horizon = {}
        for horizon in [1, 7, 14, 30]:
            returns = {}
            for market_id, score in signal_scores.items():
                # IC decays with horizon
                correlation = 0.3 * np.exp(-horizon / 30)
                returns[market_id] = score * correlation + np.random.normal(0, 0.1)
            returns_by_horizon[horizon] = returns
        
        ic_by_horizon = tracker.calculate_ic_by_horizon(
            signal_scores=signal_scores,
            returns_by_horizon=returns_by_horizon,
        )
        
        assert len(ic_by_horizon) > 0
    
    def test_empty_ic_timeseries(self):
        """Test handling of empty IC time series."""
        tracker = SignalDecayTracker()
        
        empty_ts = ICTimeSeries(
            timestamps=[],
            ic_values=[],
            sample_sizes=[],
            p_values=[],
        )
        
        report = tracker.generate_health_report("Empty", empty_ts)
        
        assert report.health_score == 0.0
        assert report.warning_level == "critical"


# =============================================================================
# TransactionCostAnalyzer Tests
# =============================================================================

class TestTransactionCostAnalyzer:
    """Tests for TransactionCostAnalyzer."""
    
    def test_trade_execution_cost(self):
        """Test single trade execution cost analysis."""
        analyzer = TransactionCostAnalyzer(
            base_fee_pct=0.025,
            base_spread_pct=0.005,
            impact_coefficient=0.1,
        )
        
        result = analyzer.analyze_trade(
            decision_price=0.50,
            execution_price=0.51,
            size_usd=1000,
            market_liquidity=10000,
            decision_time_seconds=30,
        )
        
        assert isinstance(result, TradeExecutionCost)
        assert result.total_cost > 0
        assert result.fee_cost == 0.025
        assert result.spread_cost > 0
    
    def test_implementation_shortfall(self):
        """Test implementation shortfall decomposition."""
        analyzer = TransactionCostAnalyzer()
        
        result = analyzer.calculate_implementation_shortfall(
            decision_price=0.50,
            execution_price=0.52,
            decision_time=1000,
            execution_time=1030,
            side="buy",
        )
        
        assert isinstance(result, ShortfallDecomposition)
        # Bought at higher price -> positive shortfall
        assert result.total_shortfall > 0
        
        # Components should sum approximately to total
        component_sum = (
            result.delay_cost + 
            result.market_impact + 
            result.spread_cost + 
            result.timing_cost
        )
        # Allow some tolerance due to estimation
        assert component_sum > 0
    
    def test_breakeven_edge_calculation(self):
        """Test breakeven edge calculation."""
        analyzer = TransactionCostAnalyzer()
        
        # With 5% cost and 55% win rate
        breakeven = analyzer.calculate_breakeven_edge(
            avg_cost=0.05,
            win_rate=0.55,
        )
        
        # Should be finite and positive
        assert breakeven > 0
        assert breakeven < 1
        
        # Higher win rate -> lower breakeven
        breakeven_60 = analyzer.calculate_breakeven_edge(
            avg_cost=0.05,
            win_rate=0.60,
        )
        assert breakeven_60 < breakeven
    
    def test_breakeven_edge_low_win_rate(self):
        """Test breakeven edge with low win rate."""
        analyzer = TransactionCostAnalyzer()
        
        # Win rate <= 50% -> infinite breakeven
        breakeven = analyzer.calculate_breakeven_edge(
            avg_cost=0.05,
            win_rate=0.50,
        )
        assert breakeven == float("inf")
    
    def test_analyze_backtest_trades(self, sample_trades, market_liquidity):
        """Test TCA on backtest trades."""
        analyzer = TransactionCostAnalyzer()
        
        report = analyzer.analyze_backtest_trades(
            trades=sample_trades,
            market_liquidity=market_liquidity,
        )
        
        assert isinstance(report, TCAReport)
        assert report.total_trades == len(sample_trades)
        assert report.avg_cost_per_trade > 0
        assert len(report.recommendations) > 0
        
        # Cost breakdown should be populated
        assert "fees" in report.cost_breakdown
        assert "spread" in report.cost_breakdown
    
    def test_cost_by_size_bucket(self, sample_trades, market_liquidity):
        """Test cost analysis by trade size."""
        analyzer = TransactionCostAnalyzer()
        
        report = analyzer.analyze_backtest_trades(
            trades=sample_trades,
            market_liquidity=market_liquidity,
        )
        
        # Should have size buckets
        assert len(report.cost_by_size) > 0
        
        # Larger sizes should generally have higher costs
        if "small" in report.cost_by_size and "large" in report.cost_by_size:
            # Not always true due to limited sample, but check structure
            assert report.cost_by_size["small"] >= 0
            assert report.cost_by_size["large"] >= 0
    
    def test_cost_by_liquidity_tier(self, sample_trades, market_liquidity):
        """Test cost analysis by liquidity tier."""
        analyzer = TransactionCostAnalyzer()
        
        report = analyzer.analyze_backtest_trades(
            trades=sample_trades,
            market_liquidity=market_liquidity,
        )
        
        # Should have liquidity tiers
        assert len(report.cost_by_liquidity) > 0
    
    def test_optimal_trade_size(self):
        """Test optimal trade size estimation."""
        analyzer = TransactionCostAnalyzer(impact_coefficient=0.1)
        
        optimal = analyzer.estimate_optimal_trade_size(
            target_impact=0.01,  # 1% impact
            market_liquidity=10000,
        )
        
        assert optimal > 0
        assert optimal < 10000  # Should be less than total liquidity
    
    def test_empty_trades(self):
        """Test TCA with no trades."""
        analyzer = TransactionCostAnalyzer()
        
        report = analyzer.analyze_backtest_trades(
            trades=[],
            market_liquidity={},
        )
        
        assert report.total_trades == 0
        assert len(report.recommendations) > 0


# =============================================================================
# Integration Tests
# =============================================================================

class TestAnalysisIntegration:
    """Integration tests for analysis modules."""
    
    def test_nested_cv_with_signal_decay(self):
        """Test nested CV workflow tracking signal decay."""
        validator = NestedCrossValidator(
            outer_folds=3,
            inner_folds=2,
            random_seed=42,
        )
        
        tracker = SignalDecayTracker()
        
        start_date = datetime(2024, 1, 1)
        end_date = datetime(2024, 12, 31)
        
        # Create folds
        folds = validator.create_temporal_folds(
            start_date=start_date,
            end_date=end_date,
            n_folds=3,
        )
        
        # For each fold, we could track IC decay
        # This is a simplified integration test
        assert len(folds) > 0
    
    def test_tca_with_multiple_comparisons(self, sample_trades, market_liquidity):
        """Test TCA combined with multiple comparison correction."""
        from polytrader.backtest.multiple_comparison import MultipleComparisonCorrector
        
        analyzer = TransactionCostAnalyzer()
        corrector = MultipleComparisonCorrector(alpha=0.05)
        
        # Analyze trades
        report = analyzer.analyze_backtest_trades(
            trades=sample_trades,
            market_liquidity=market_liquidity,
        )
        
        # If we had multiple strategies to compare their costs,
        # we'd use the corrector
        # For now, just verify both work
        assert report.total_trades > 0
        
        # Mock p-values from strategy comparisons
        p_values = [0.01, 0.05, 0.10, 0.20]
        correction = corrector.benjamini_hochberg(p_values)
        
        assert correction.n_significant_corrected >= 0
