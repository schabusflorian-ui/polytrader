"""
Integration tests for backtesting infrastructure.

Tests end-to-end workflows combining multiple infrastructure components.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional, List, Dict

import numpy as np
import pytest

# Statistical infrastructure
from polytrader.backtest.stratified_sampler import (
    StratifiedSampler,
    StratificationReport,
)
from polytrader.backtest.bootstrap_analyzer import (
    BootstrapAnalyzer,
    BootstrapResult,
)
from polytrader.backtest.multiple_comparison import (
    MultipleComparisonCorrector,
    CorrectionResult,
)

# Analysis infrastructure
from polytrader.backtest.nested_cv import (
    NestedCrossValidator,
    NestedCVResult,
)
from polytrader.backtest.signal_decay_tracker import (
    SignalDecayTracker,
    ICTimeSeries,
)
from polytrader.backtest.tca import (
    TransactionCostAnalyzer,
    TCAReport,
)

# Risk infrastructure
from polytrader.backtest.capacity_analyzer import (
    CapacityAnalyzer,
    CapacityMetrics,
)
from polytrader.backtest.antifragility import (
    AntifragilityTester,
    AntifragilityMetrics,
)


# =============================================================================
# Test Fixtures
# =============================================================================

@dataclass
class MockMarket:
    """Mock market for integration testing."""
    id: str
    category: str
    created_at: datetime
    liquidity: float = 10000.0


@dataclass
class MockTradeRecord:
    """Mock trade record for integration testing."""
    trade_id: str
    market_id: str
    strategy_name: str
    entry_price: float
    exit_price: float
    size_usd: float
    timestamp: datetime
    outcome: bool  # True = win, False = loss


@pytest.fixture
def large_market_dataset():
    """Create a large dataset of markets for integration testing."""
    markets = []
    categories = ["politics", "crypto", "sports", "economics", "entertainment"]
    base_time = datetime(2024, 1, 1)
    
    for i in range(500):
        market = MockMarket(
            id=f"market_{i}",
            category=categories[i % len(categories)],
            created_at=base_time + timedelta(days=i % 365),
            liquidity=5000 + np.random.uniform(0, 20000),
        )
        markets.append(market)
    
    return markets


@pytest.fixture
def large_trade_dataset():
    """Create a large dataset of trades for integration testing."""
    np.random.seed(42)
    trades = []
    strategies = ["ValueStrategy", "MomentumStrategy", "ContrarianStrategy"]
    base_time = datetime(2024, 1, 1)
    
    for i in range(500):
        strategy = strategies[i % len(strategies)]
        entry = 0.45 + np.random.uniform(-0.10, 0.10)
        # Win rate depends on strategy
        if strategy == "ValueStrategy":
            win_prob = 0.55
        elif strategy == "MomentumStrategy":
            win_prob = 0.52
        else:
            win_prob = 0.48
        
        win = np.random.random() < win_prob
        exit_price = entry + (np.random.uniform(0.05, 0.15) if win else np.random.uniform(-0.15, -0.05))
        
        trade = MockTradeRecord(
            trade_id=f"trade_{i}",
            market_id=f"market_{i % 100}",
            strategy_name=strategy,
            entry_price=entry,
            exit_price=exit_price,
            size_usd=500 + np.random.uniform(0, 2000),
            timestamp=base_time + timedelta(hours=i * 4),
            outcome=win,
        )
        trades.append(trade)
    
    return trades


@pytest.fixture
def market_liquidity_map():
    """Create market liquidity mapping."""
    return {f"market_{i}": 5000 + i * 100 for i in range(100)}


# =============================================================================
# Integration Tests: Stratified Sample to Backtest
# =============================================================================

class TestStratifiedSampleToBacktest:
    """Test workflow: Stratified sampling -> analysis."""
    
    def test_stratified_sample_to_bootstrap(self, large_market_dataset):
        """Test stratified sampling followed by bootstrap analysis of sampled data."""
        # Step 1: Stratified sample
        sampler = StratifiedSampler(random_seed=42)
        sampled, report = sampler.sample_by_category(
            markets=large_market_dataset,
            sample_size=100,
            category_field="category",
            method="proportional",
        )
        
        assert len(sampled) > 0
        assert report.is_well_stratified or report.chi_square_p_value > 0.01
        
        # Step 2: Generate mock returns for sampled markets
        np.random.seed(42)
        returns = {m.id: np.random.normal(0.001, 0.02) for m in sampled}
        
        # Step 3: Bootstrap analysis of mean return
        analyzer = BootstrapAnalyzer(n_bootstrap=500, random_seed=42)
        return_values = list(returns.values())
        
        result = analyzer.bootstrap_metric(return_values, np.mean)
        
        # Verify CI is valid
        assert result.lower_bound < result.upper_bound
        assert result.std_error > 0
    
    def test_stratified_sample_with_temporal(self, large_market_dataset):
        """Test combining category and temporal stratification."""
        sampler = StratifiedSampler(random_seed=42)
        
        # First: category stratification
        category_sampled, cat_report = sampler.sample_by_category(
            markets=large_market_dataset,
            sample_size=200,
            category_field="category",
        )
        
        # Then: temporal stratification on the category sample
        temporal_sampled, temp_report = sampler.sample_by_time_period(
            markets=category_sampled,
            sample_size=100,
            time_field="created_at",
            n_periods=4,
        )
        
        assert len(temporal_sampled) > 0
        assert len(temporal_sampled) <= 100


# =============================================================================
# Integration Tests: Backtest with Bootstrap CI
# =============================================================================

class TestBacktestWithBootstrapCI:
    """Test workflow: Backtest results -> Bootstrap CI estimation."""
    
    def test_strategy_performance_with_ci(self, large_trade_dataset):
        """Test calculating strategy performance with bootstrap CIs."""
        analyzer = BootstrapAnalyzer(n_bootstrap=500, random_seed=42)
        
        # Group trades by strategy
        strategies = {}
        for trade in large_trade_dataset:
            if trade.strategy_name not in strategies:
                strategies[trade.strategy_name] = []
            strategies[trade.strategy_name].append(trade)
        
        # Calculate performance with CIs for each strategy
        results = {}
        for strategy_name, trades in strategies.items():
            # Calculate returns
            returns = [
                (t.exit_price - t.entry_price) / t.entry_price
                for t in trades
            ]
            
            # Bootstrap Sharpe ratio
            sharpe_result = analyzer.bootstrap_sharpe(
                returns=returns,
                use_block_bootstrap=True,
                block_size=10,
            )
            
            # Bootstrap win rate
            outcomes = [t.outcome for t in trades]
            win_rate_result = analyzer.bootstrap_win_rate(outcomes)
            
            results[strategy_name] = {
                "sharpe": sharpe_result,
                "win_rate": win_rate_result,
            }
        
        # Verify all strategies have CIs
        assert len(results) == 3  # Three strategies
        for strategy, metrics in results.items():
            assert metrics["sharpe"].lower_bound < metrics["sharpe"].upper_bound
            assert metrics["win_rate"].lower_bound < metrics["win_rate"].upper_bound


# =============================================================================
# Integration Tests: Parameter Optimization with Nested CV
# =============================================================================

class TestParameterOptimizationNestedCV:
    """Test workflow: Parameter optimization with nested cross-validation."""
    
    def test_nested_cv_optimization_workflow(self):
        """Test full nested CV optimization workflow."""
        validator = NestedCrossValidator(
            outer_folds=3,
            inner_folds=2,
            purge_days=7,
            random_seed=42,
        )
        
        start_date = datetime(2024, 1, 1)
        end_date = datetime(2024, 12, 31)
        
        # Parameter space
        param_space = {
            "threshold": [0.01, 0.02, 0.03, 0.05],
            "lookback": [10, 20, 30],
        }
        
        # Mock backtest function
        np.random.seed(42)
        def mock_backtest(train_start, train_end, params):
            # Higher threshold -> slightly worse performance (simulated)
            base_perf = 1.0 - params["threshold"] * 5
            # Lookback effect
            lookback_effect = params["lookback"] / 50
            # Add noise
            noise = np.random.normal(0, 0.2)
            return base_perf + lookback_effect + noise
        
        # Run nested CV
        result = validator.run_nested_cv(
            start_date=start_date,
            end_date=end_date,
            param_space=param_space,
            backtest_func=mock_backtest,
            objective="maximize",
        )
        
        # Verify results
        assert isinstance(result, NestedCVResult)
        assert len(result.best_params_per_fold) > 0
        assert result.selected_params is not None
        assert "threshold" in result.selected_params
        assert "lookback" in result.selected_params
        
        # Check overfitting score
        assert np.isfinite(result.overfitting_score)
        
        # Parameter stability should be calculated
        assert 0 <= result.param_stability_score <= 1


# =============================================================================
# Integration Tests: Multiple Strategy Comparison with FDR
# =============================================================================

class TestMultipleStrategyComparisonFDR:
    """Test workflow: Multiple strategy comparison with FDR correction."""
    
    def test_strategy_comparison_with_fdr(self, large_trade_dataset):
        """Test comparing multiple strategies with FDR correction."""
        corrector = MultipleComparisonCorrector(alpha=0.05, random_seed=42)
        analyzer = BootstrapAnalyzer(n_bootstrap=200, random_seed=42)
        
        # Group trades by strategy
        strategies = {}
        for trade in large_trade_dataset:
            if trade.strategy_name not in strategies:
                strategies[trade.strategy_name] = []
            strategies[trade.strategy_name].append(trade)
        
        # Calculate p-values for each strategy vs null (mean return = 0)
        p_values = []
        strategy_names = []
        
        for strategy_name, trades in strategies.items():
            returns = np.array([
                (t.exit_price - t.entry_price) / t.entry_price
                for t in trades
            ])
            
            # Bootstrap test: is mean significantly > 0?
            result = analyzer.bootstrap_metric(returns, np.mean)
            
            # P-value: proportion of bootstrap samples <= 0
            p_value = np.mean(result.bootstrap_distribution <= 0)
            p_value = min(p_value * 2, 1.0)  # Two-tailed
            
            p_values.append(p_value)
            strategy_names.append(strategy_name)
        
        # Apply FDR correction
        correction_result = corrector.benjamini_hochberg(p_values)
        
        # Verify correction was applied
        assert len(correction_result.adjusted_p_values) == len(p_values)
        assert correction_result.n_significant_corrected <= len(p_values)
        
        # Adjusted p-values should be >= original
        for orig, adj in zip(p_values, correction_result.adjusted_p_values):
            assert adj >= orig or abs(adj - orig) < 0.01  # Allow small floating point error
    
    def test_reality_check_bootstrap(self, large_trade_dataset):
        """Test White's Reality Check for strategy selection."""
        corrector = MultipleComparisonCorrector(alpha=0.05, random_seed=42)
        
        # Group trades by strategy
        strategies = {}
        for trade in large_trade_dataset:
            if trade.strategy_name not in strategies:
                strategies[trade.strategy_name] = []
            strategies[trade.strategy_name].append(trade)
        
        # Calculate returns for each strategy
        strategy_returns = {}
        for strategy_name, trades in strategies.items():
            returns = np.array([
                (t.exit_price - t.entry_price) / t.entry_price
                for t in trades
            ])
            strategy_returns[strategy_name] = returns
        
        # Benchmark: simple hold (zero return)
        benchmark_returns = np.zeros(min(len(r) for r in strategy_returns.values()))
        
        # Reality check
        result = corrector.reality_check_bootstrap(
            strategy_returns=strategy_returns,
            benchmark_returns=benchmark_returns,
            n_bootstrap=200,
            statistic="mean",
        )
        
        # Verify result
        assert 0 <= result.p_value <= 1
        assert np.isfinite(result.best_strategy_statistic)


# =============================================================================
# Integration Tests: Signal Decay Tracking Pipeline
# =============================================================================

class TestSignalDecayTrackingPipeline:
    """Test workflow: Signal decay tracking pipeline."""
    
    def test_full_decay_analysis_pipeline(self):
        """Test full signal decay analysis pipeline."""
        tracker = SignalDecayTracker(min_samples_for_ic=10)
        
        # Generate synthetic IC time series with decay
        np.random.seed(42)
        n_points = 180
        base_time = datetime(2024, 1, 1)
        
        # IC decays exponentially
        t = np.arange(n_points)
        true_ic = 0.15 * np.exp(-np.log(2) / 60 * t)  # Half-life 60 days
        noise = np.random.normal(0, 0.02, n_points)
        observed_ic = true_ic + noise
        
        timestamps = [base_time + timedelta(days=i * 2) for i in range(n_points)]
        
        ic_ts = ICTimeSeries(
            timestamps=timestamps,
            ic_values=list(observed_ic),
            sample_sizes=[100] * n_points,
            p_values=[0.01] * n_points,
        )
        
        # Calculate decay metrics
        decay_metrics = tracker.calculate_decay_half_life(ic_ts, min_points=20)
        
        # Generate health report
        health_report = tracker.generate_health_report("TestStrategy", ic_ts)
        
        # Verify decay detection
        if decay_metrics.half_life_days < float("inf"):
            # Should detect decay in the ballpark of 60 days
            assert 20 < decay_metrics.half_life_days < 150
        
        # Health report should have warnings about decay
        assert health_report.health_score < 1.0  # Not perfect health
        assert len(health_report.recommendations) > 0


# =============================================================================
# Integration Tests: Full TCA Analysis
# =============================================================================

class TestFullTCAAnalysis:
    """Test workflow: Full transaction cost analysis."""
    
    def test_full_tca_pipeline(self, large_trade_dataset, market_liquidity_map):
        """Test full TCA analysis pipeline."""
        tca = TransactionCostAnalyzer(
            base_fee_pct=0.025,
            base_spread_pct=0.005,
            impact_coefficient=0.1,
        )
        
        # Analyze all trades
        report = tca.analyze_backtest_trades(
            trades=large_trade_dataset,
            market_liquidity=market_liquidity_map,
        )
        
        # Verify comprehensive report
        assert report.total_trades == len(large_trade_dataset)
        assert report.avg_cost_per_trade > 0
        assert len(report.cost_breakdown) > 0
        assert len(report.recommendations) > 0
        
        # Breakeven edge should be positive
        assert report.breakeven_edge > 0
        
        # Cost breakdown should include all components
        assert "fees" in report.cost_breakdown
        assert "spread" in report.cost_breakdown
    
    def test_tca_by_strategy(self, large_trade_dataset, market_liquidity_map):
        """Test TCA analysis by strategy."""
        tca = TransactionCostAnalyzer()
        
        # Group trades by strategy
        strategies = {}
        for trade in large_trade_dataset:
            if trade.strategy_name not in strategies:
                strategies[trade.strategy_name] = []
            strategies[trade.strategy_name].append(trade)
        
        # Analyze each strategy
        strategy_costs = {}
        for strategy_name, trades in strategies.items():
            report = tca.analyze_backtest_trades(
                trades=trades,
                market_liquidity=market_liquidity_map,
            )
            strategy_costs[strategy_name] = report.avg_cost_per_trade
        
        # All strategies should have cost estimates
        assert len(strategy_costs) == 3
        for strategy, cost in strategy_costs.items():
            assert cost > 0


# =============================================================================
# Integration Tests: Complete Backtesting Pipeline
# =============================================================================

class TestCompleteBacktestingPipeline:
    """Test complete backtesting pipeline combining all components."""
    
    def test_full_pipeline(self, large_market_dataset, large_trade_dataset, market_liquidity_map):
        """Test complete backtesting pipeline."""
        np.random.seed(42)
        
        # Step 1: Stratified sampling
        sampler = StratifiedSampler(random_seed=42)
        sampled_markets, strat_report = sampler.sample_by_category(
            markets=large_market_dataset,
            sample_size=100,
            category_field="category",
        )
        assert len(sampled_markets) > 0
        
        # Step 2: Filter trades for sampled markets
        sampled_market_ids = {m.id for m in sampled_markets}
        filtered_trades = [
            t for t in large_trade_dataset
            if t.market_id in sampled_market_ids
        ]
        
        # Step 3: Group by strategy and calculate metrics
        strategies = {}
        for trade in filtered_trades:
            if trade.strategy_name not in strategies:
                strategies[trade.strategy_name] = []
            strategies[trade.strategy_name].append(trade)
        
        # Step 4: Bootstrap analysis
        analyzer = BootstrapAnalyzer(n_bootstrap=200, random_seed=42)
        strategy_results = {}
        
        for strategy_name, trades in strategies.items():
            if len(trades) < 10:
                continue
                
            returns = np.array([
                (t.exit_price - t.entry_price) / t.entry_price
                for t in trades
            ])
            
            sharpe_ci = analyzer.bootstrap_sharpe(returns)
            strategy_results[strategy_name] = {
                "sharpe": sharpe_ci.point_estimate,
                "sharpe_ci": (sharpe_ci.lower_bound, sharpe_ci.upper_bound),
                "n_trades": len(trades),
            }
        
        # Step 5: TCA analysis
        tca = TransactionCostAnalyzer()
        tca_report = tca.analyze_backtest_trades(
            trades=filtered_trades,
            market_liquidity=market_liquidity_map,
        )
        
        # Step 6: Capacity analysis
        capacity_analyzer = CapacityAnalyzer()
        capacity_metrics = capacity_analyzer.estimate_capacity(
            trades=filtered_trades,
            market_liquidity=market_liquidity_map,
        )
        
        # Step 7: Anti-fragility analysis
        antifragility_tester = AntifragilityTester()
        all_returns = np.array([
            (t.exit_price - t.entry_price) / t.entry_price
            for t in filtered_trades
        ])
        volatilities = np.abs(all_returns) + 0.01  # Simple proxy
        
        antifragility_metrics = antifragility_tester.calculate_antifragility(
            returns=all_returns,
            volatilities=volatilities,
        )
        
        # Verify complete pipeline results
        assert len(strategy_results) > 0
        assert tca_report.total_trades > 0
        assert capacity_metrics.max_capital_usd > 0
        assert -1 <= antifragility_metrics.antifragility_score <= 1
        
        # Final pipeline output
        pipeline_result = {
            "stratification": {
                "sampled": len(sampled_markets),
                "well_stratified": strat_report.is_well_stratified,
            },
            "strategy_performance": strategy_results,
            "transaction_costs": {
                "avg_cost": tca_report.avg_cost_per_trade,
                "breakeven_edge": tca_report.breakeven_edge,
            },
            "capacity": {
                "optimal_capital": capacity_metrics.optimal_capital_usd,
                "max_capital": capacity_metrics.max_capital_usd,
            },
            "risk": {
                "antifragility_score": antifragility_metrics.antifragility_score,
                "classification": antifragility_metrics.classification,
            },
        }
        
        # All pipeline components should have results
        assert pipeline_result["stratification"]["sampled"] > 0
        assert pipeline_result["transaction_costs"]["avg_cost"] > 0
        assert pipeline_result["capacity"]["max_capital"] > 0
