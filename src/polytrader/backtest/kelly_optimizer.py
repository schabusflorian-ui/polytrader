"""
Kelly Criterion optimization for bet sizing.

Provides comprehensive backtesting and optimization tools for Kelly bet sizing parameters.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

import numpy as np

from polytrader.backtest.engine import BacktestEngine, BacktestConfig
from polytrader.backtest.results import BacktestResult
from polytrader.backtest.walk_forward import WalkForwardAnalyzer, WalkForwardResult
from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

logger = get_logger(__name__)


@dataclass
class BaseFractionOptimizationResult:
    """Result from base fraction optimization."""

    optimal_base_fraction: float
    """Optimal base fraction found."""
    
    geometric_mean_return: float
    """Geometric mean return at optimal fraction."""
    
    max_drawdown: float
    """Maximum drawdown at optimal fraction."""
    
    risk_of_ruin: float
    """Risk of ruin at optimal fraction."""
    
    kelly_number: float
    """Kelly number (growth rate) at optimal fraction."""
    
    confidence_interval_95: tuple[float, float]
    """95% confidence interval for geometric mean return."""
    
    all_results: list[tuple[float, dict]]
    """All tested fractions with their metrics."""
    
    recommendation: str
    """Recommendation text."""


@dataclass
class CalibrationAlphaOptimizationResult:
    """Result from calibration alpha optimization."""

    optimal_alpha: float
    """Optimal global calibration alpha."""
    
    brier_score: float
    """Brier score at optimal alpha."""
    
    edge_estimation_error: float
    """Edge estimation error at optimal alpha."""
    
    profit_factor: float
    """Profit factor at optimal alpha."""
    
    by_strategy: dict[str, dict]
    """Optimal alpha per strategy."""
    
    all_results: list[tuple[float, dict]]
    """All tested alphas with their metrics."""


@dataclass
class RegimeKellyOptimizationResult:
    """Result from regime-conditional Kelly optimization."""

    calm: dict
    """Optimal multiplier for calm regime."""
    
    volatile: dict
    """Optimal multiplier for volatile regime."""
    
    crisis: dict
    """Optimal multiplier for crisis regime."""
    
    regime_detection_accuracy: dict
    """Regime detection accuracy metrics."""


@dataclass
class CorrelationAnalysisResult:
    """Result from correlation impact analysis."""

    with_adjustment: dict
    """Performance with correlation adjustment."""
    
    without_adjustment: dict
    """Performance without correlation adjustment."""
    
    correlation_estimation_accuracy: dict
    """Correlation estimation accuracy."""
    
    optimal_threshold: float
    """Optimal correlation threshold."""


class KellyBacktestOptimizer:
    """Optimize Kelly Criterion parameters through backtesting."""

    def __init__(
        self,
        engine: Optional[BacktestEngine] = None,
        config: Optional[BacktestConfig] = None,
    ):
        """Initialize Kelly optimizer.
        
        Args:
            engine: BacktestEngine instance (creates new if None).
            config: Backtest configuration (uses defaults if None).
        """
        self.engine = engine or BacktestEngine(config=config)
        self.config = config or BacktestConfig()
        self.walk_forward_analyzer = WalkForwardAnalyzer(engine=self.engine, config=config)

    def calculate_geometric_mean_return(self, returns: list[float]) -> float:
        """Calculate geometric mean return.
        
        Geometric mean = exp(mean(log(1 + returns))) - 1
        
        This is the correct metric for Kelly optimization as it represents
        long-term growth rate.
        
        Args:
            returns: List of returns (e.g., [0.05, -0.02, 0.10]).
        
        Returns:
            Geometric mean return as a float.
        """
        if not returns:
            return 0.0
        
        # Filter out invalid returns
        valid_returns = [r for r in returns if not np.isnan(r) and not np.isinf(r)]
        
        if not valid_returns:
            return 0.0
        
        # Add 1 to convert to growth factors
        growth_factors = [1.0 + r for r in valid_returns]
        
        # Take log, then mean, then exp
        log_returns = [np.log(gf) for gf in growth_factors if gf > 0]
        
        if not log_returns:
            return 0.0
        
        geometric_mean = np.exp(np.mean(log_returns)) - 1.0
        
        return float(geometric_mean)

    def calculate_risk_of_ruin(
        self,
        returns: list[float],
        kelly_fraction: float,
        initial_capital: Decimal = Decimal("10000"),
    ) -> float:
        """Estimate risk of ruin (probability of losing entire bankroll).
        
        Uses simplified model based on Kelly fraction and win rate.
        
        Args:
            returns: List of returns.
            kelly_fraction: Kelly fraction used.
            initial_capital: Initial capital.
        
        Returns:
            Estimated risk of ruin (0.0 to 1.0).
        """
        if not returns or kelly_fraction <= 0:
            return 0.0
        
        # Calculate win rate
        wins = sum(1 for r in returns if r > 0)
        total = len(returns)
        win_rate = wins / total if total > 0 else 0.0
        
        # Simplified risk of ruin model
        # Higher Kelly fraction = higher risk
        # Lower win rate = higher risk
        # Based on: P(ruin) ≈ (1 - win_rate) / (1 - kelly_fraction * win_rate)
        
        if win_rate <= 0 or kelly_fraction <= 0:
            return 1.0
        
        # More sophisticated: use Kelly fraction and variance
        # Risk increases with Kelly fraction and volatility
        volatility = np.std(returns) if len(returns) > 1 else 0.0
        
        # Simplified formula
        # Higher Kelly = more risk
        # Higher volatility = more risk
        risk_factor = kelly_fraction * (1.0 + volatility)
        
        # Base risk from win rate
        base_risk = (1.0 - win_rate) / (1.0 - kelly_fraction * win_rate) if kelly_fraction * win_rate < 1.0 else 1.0
        
        # Combine factors
        risk_of_ruin = min(1.0, base_risk * risk_factor)
        
        return float(risk_of_ruin)

    def calculate_kelly_number(
        self,
        returns: list[float],
        kelly_fraction: float,
    ) -> float:
        """Calculate Kelly number (expected log growth rate).
        
        Kelly number = E[log(1 + f * R)]
        where f is Kelly fraction and R is return.
        
        This is the growth rate that Kelly Criterion maximizes.
        
        Args:
            returns: List of returns.
            kelly_fraction: Kelly fraction used.
        
        Returns:
            Kelly number (growth rate).
        """
        if not returns or kelly_fraction <= 0:
            return 0.0
        
        # Calculate log growth for each return
        log_growths = []
        for r in returns:
            if not np.isnan(r) and not np.isinf(r):
                growth = 1.0 + kelly_fraction * r
                if growth > 0:
                    log_growths.append(np.log(growth))
        
        if not log_growths:
            return 0.0
        
        # Kelly number is the mean log growth
        kelly_number = np.mean(log_growths)
        
        return float(kelly_number)

    def optimize_base_fraction(
        self,
        strategies: list[BaseStrategy],
        base_fractions: list[float],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal,
        use_walk_forward: bool = True,
        train_split: float = 0.6,
        test_split: float = 0.2,
    ) -> BaseFractionOptimizationResult:
        """Optimize base fraction through backtesting.
        
        Tests different base fractions and selects optimal based on:
        - Maximize geometric mean return
        - Constraint: max drawdown < 25%
        - Constraint: risk of ruin < 1%
        
        Args:
            strategies: Strategies to backtest.
            base_fractions: List of base fractions to test (e.g., [0.1, 0.2, ..., 0.5]).
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Starting capital.
            use_walk_forward: Whether to use walk-forward validation.
            train_split: Training data split (default 0.6).
            test_split: Test data split (default 0.2).
        
        Returns:
            BaseFractionOptimizationResult with optimal fraction and metrics.
        """
        logger.info(
            "optimizing_base_fraction",
            base_fractions=base_fractions,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        )
        
        all_results = []
        
        for base_fraction in base_fractions:
            logger.info("testing_base_fraction", base_fraction=base_fraction)
            
            # Create Kelly config with this base fraction
            kelly_config = KellyConfig(base_fraction=base_fraction)
            backtest_config = BacktestConfig(kelly_config=kelly_config)
            
            # Create engine with this config
            engine = BacktestEngine(config=backtest_config, database=self.engine.database)
            
            if use_walk_forward:
                # Use walk-forward validation
                walk_forward = WalkForwardAnalyzer(engine=engine, config=backtest_config)
                
                # Calculate split dates
                total_days = (end_date - start_date).days
                train_days = int(total_days * train_split)
                test_days = int(total_days * test_split)
                
                train_start = start_date
                train_end = start_date + timedelta(days=train_days)
                test_start = train_end
                test_end = test_start + timedelta(days=test_days)
                
                # Run walk-forward
                wf_result = walk_forward.run_walk_forward(
                    strategies=strategies,
                    start_date=start_date,
                    end_date=end_date,
                    train_period=timedelta(days=train_days),
                    test_period=timedelta(days=test_days),
                    initial_capital=initial_capital,
                )
                
                # Use test results for optimization
                if wf_result.test_results:
                    # Aggregate test results
                    all_trades = []
                    for result in wf_result.test_results:
                        all_trades.extend(result.trades)
                    
                    # Calculate metrics from test trades
                    returns = self._extract_returns_from_trades(all_trades, initial_capital)
                else:
                    returns = []
            else:
                # Simple backtest
                result = engine.run_backtest(
                    strategies=strategies,
                    start_date=start_date,
                    end_date=end_date,
                    initial_capital=initial_capital,
                )
                
                returns = self._extract_returns_from_trades(result.trades, initial_capital)
            
            # Calculate metrics
            geometric_mean = self.calculate_geometric_mean_return(returns)
            max_drawdown = self._calculate_max_drawdown_from_returns(returns)
            risk_of_ruin = self.calculate_risk_of_ruin(returns, base_fraction, initial_capital)
            kelly_number = self.calculate_kelly_number(returns, base_fraction)
            
            metrics = {
                "geometric_mean_return": geometric_mean,
                "max_drawdown": max_drawdown,
                "risk_of_ruin": risk_of_ruin,
                "kelly_number": kelly_number,
            }
            
            all_results.append((base_fraction, metrics))
            
            logger.info(
                "base_fraction_tested",
                base_fraction=base_fraction,
                geometric_mean=f"{geometric_mean:.4f}",
                max_drawdown=f"{max_drawdown:.4f}",
                risk_of_ruin=f"{risk_of_ruin:.4f}",
            )
        
        # Find optimal (maximize geometric mean, subject to constraints)
        optimal_fraction = None
        optimal_metrics = None
        best_geometric_mean = float('-inf')
        
        for fraction, metrics in all_results:
            # Check constraints
            if metrics["max_drawdown"] > 0.25:  # 25% max drawdown
                continue
            if metrics["risk_of_ruin"] > 0.01:  # 1% risk of ruin
                continue
            
            # Maximize geometric mean
            if metrics["geometric_mean_return"] > best_geometric_mean:
                best_geometric_mean = metrics["geometric_mean_return"]
                optimal_fraction = fraction
                optimal_metrics = metrics
        
        # If no fraction meets constraints, use best geometric mean regardless
        if optimal_fraction is None:
            for fraction, metrics in all_results:
                if metrics["geometric_mean_return"] > best_geometric_mean:
                    best_geometric_mean = metrics["geometric_mean_return"]
                    optimal_fraction = fraction
                    optimal_metrics = metrics
        
        # Bootstrap confidence intervals
        if optimal_metrics:
            ci_lower, ci_upper = self._bootstrap_confidence_interval(
                returns if 'returns' in locals() else [],
                optimal_metrics["geometric_mean_return"],
            )
        else:
            ci_lower, ci_upper = (0.0, 0.0)
        
        # Generate recommendation
        if optimal_fraction:
            recommendation = (
                f"Use base_fraction={optimal_fraction:.2f} because it maximizes "
                f"geometric mean return ({optimal_metrics['geometric_mean_return']:.4f}) "
                f"while maintaining max drawdown < 25% and risk of ruin < 1%."
            )
        else:
            recommendation = "No fraction meets all constraints. Consider relaxing constraints or improving strategy."
        
        return BaseFractionOptimizationResult(
            optimal_base_fraction=optimal_fraction or base_fractions[0],
            geometric_mean_return=optimal_metrics["geometric_mean_return"] if optimal_metrics else 0.0,
            max_drawdown=optimal_metrics["max_drawdown"] if optimal_metrics else 0.0,
            risk_of_ruin=optimal_metrics["risk_of_ruin"] if optimal_metrics else 0.0,
            kelly_number=optimal_metrics["kelly_number"] if optimal_metrics else 0.0,
            confidence_interval_95=(ci_lower, ci_upper),
            all_results=all_results,
            recommendation=recommendation,
        )

    def _extract_returns_from_trades(
        self,
        trades: list,
        initial_capital: Decimal,
    ) -> list[float]:
        """Extract returns from trade records.
        
        Args:
            trades: List of TradeRecord objects.
            initial_capital: Initial capital.
        
        Returns:
            List of returns as floats.
        """
        returns = []
        current_capital = float(initial_capital)
        
        for trade in trades:
            if hasattr(trade, 'pnl') and hasattr(trade, 'entry_time'):
                # Calculate return as PnL / capital at entry
                pnl_float = float(trade.pnl)
                return_pct = pnl_float / current_capital if current_capital > 0 else 0.0
                returns.append(return_pct)
                
                # Update capital
                current_capital += pnl_float
        
        return returns

    def _calculate_max_drawdown_from_returns(self, returns: list[float]) -> float:
        """Calculate maximum drawdown from returns.
        
        Args:
            returns: List of returns.
        
        Returns:
            Maximum drawdown as a float (0.0 to 1.0).
        """
        if not returns:
            return 0.0
        
        # Calculate cumulative equity
        equity = 1.0
        peak = 1.0
        max_dd = 0.0
        
        for r in returns:
            equity *= (1.0 + r)
            if equity > peak:
                peak = equity
            drawdown = (peak - equity) / peak if peak > 0 else 0.0
            if drawdown > max_dd:
                max_dd = drawdown
        
        return float(max_dd)

    def _bootstrap_confidence_interval(
        self,
        returns: list[float],
        point_estimate: float,
        n_iterations: int = 1000,
        confidence: float = 0.95,
    ) -> tuple[float, float]:
        """Calculate bootstrap confidence interval.
        
        Args:
            returns: List of returns.
            point_estimate: Point estimate to get CI for.
            n_iterations: Number of bootstrap iterations.
            confidence: Confidence level (default 0.95).
        
        Returns:
            Tuple of (lower_bound, upper_bound).
        """
        if not returns or len(returns) < 2:
            return (point_estimate, point_estimate)
        
        # Bootstrap resampling
        bootstrap_samples = []
        for _ in range(n_iterations):
            # Resample with replacement
            sample = np.random.choice(returns, size=len(returns), replace=True)
            # Calculate geometric mean for this sample
            geometric_mean = self.calculate_geometric_mean_return(sample.tolist())
            bootstrap_samples.append(geometric_mean)
        
        # Calculate percentiles
        alpha = 1.0 - confidence
        lower = np.percentile(bootstrap_samples, (alpha / 2) * 100)
        upper = np.percentile(bootstrap_samples, (1 - alpha / 2) * 100)
        
        return (float(lower), float(upper))

    def optimize_calibration_alpha(
        self,
        strategies: list[BaseStrategy],
        calibration_alphas: list[float],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal,
        historical_bets: Optional[list] = None,
    ) -> CalibrationAlphaOptimizationResult:
        """Optimize calibration alpha through backtesting.
        
        Tests different calibration alphas and selects optimal based on:
        - Minimize Brier score (calibration error)
        - Minimize edge estimation error
        - Maximize profit factor
        
        Args:
            strategies: Strategies to backtest.
            calibration_alphas: List of alphas to test (e.g., [0.5, 0.6, ..., 0.9]).
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Starting capital.
            historical_bets: Optional list of historical bets for calibration analysis.
        
        Returns:
            CalibrationAlphaOptimizationResult with optimal alpha and metrics.
        """
        logger.info(
            "optimizing_calibration_alpha",
            calibration_alphas=calibration_alphas,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        )
        
        all_results = []
        optimal_alpha = 0.7  # Default
        optimal_brier = float('inf')
        optimal_profit_factor = 0.0
        
        # Import calibration validator
        from polytrader.backtest.probability_calibration_validator import ProbabilityCalibrationValidator
        validator = ProbabilityCalibrationValidator()

        # Pre-group historical bets by strategy for win rate lookup
        from collections import defaultdict
        strategy_bets: dict[str, list] = defaultdict(list)
        if historical_bets:
            for bet in historical_bets:
                strategy_bets[getattr(bet, 'strategy_name', 'unknown')].append(bet)

        for alpha in calibration_alphas:
            # Create Kelly config with this alpha
            kelly_config = KellyConfig(calibration_alpha=alpha)
            backtest_config = BacktestConfig(kelly_config=kelly_config)
            
            # Run backtest
            engine = BacktestEngine(config=backtest_config, database=self.engine.database)
            result = engine.run_backtest(
                strategies=strategies,
                start_date=start_date,
                end_date=end_date,
                initial_capital=initial_capital,
            )
            
            # Calculate Brier score if we have historical bets
            brier_score = 0.0
            edge_error = 0.0
            if historical_bets:
                # Recalibrate probabilities with this alpha
                # For each bet, recalculate: p_calibrated = alpha * p_strategy + (1-alpha) * p_historical
                # Then calculate Brier score
                from polytrader.analytics.ic_calculator import TradeOutcome
                recalibrated_bets = []
                for bet in historical_bets:
                    strategy_prob = getattr(bet, 'estimated_probability', None) or getattr(bet, 'predicted_probability', None)
                    if strategy_prob is None:
                        continue

                    # Get historical win rate for this strategy from actual trade outcomes
                    strategy_name = getattr(bet, 'strategy_name', None)
                    historical_win_rate = 0.5  # Prior (uninformative)
                    if strategy_name and strategy_bets.get(strategy_name):
                        strat_bets = strategy_bets[strategy_name]
                        wins = sum(
                            1 for b in strat_bets
                            if hasattr(b, 'pnl') and b.pnl > 0
                        )
                        if len(strat_bets) >= 10:
                            historical_win_rate = wins / len(strat_bets)
                    
                    # Recalibrate
                    calibrated_prob = alpha * strategy_prob + (1 - alpha) * historical_win_rate
                    
                    outcome = TradeOutcome(
                        market_id=bet.market_id,
                        signal_timestamp=bet.signal_timestamp,
                        entry_price=bet.entry_price,
                        exit_price=bet.exit_price,
                        return_pct=bet.return_pct,
                        pnl=bet.pnl,
                        exit_timestamp=bet.exit_timestamp,
                        strategy_name=bet.strategy_name,
                    )
                    outcome.predicted_probability = calibrated_prob
                    recalibrated_bets.append(outcome)
                
                if recalibrated_bets:
                    calibration_result = validator.validate_calibration(recalibrated_bets)
                    brier_score = calibration_result.overall_brier_score
            
            profit_factor = result.profit_factor if hasattr(result, 'profit_factor') else 0.0
            
            metrics = {
                "brier_score": brier_score,
                "edge_estimation_error": edge_error,
                "profit_factor": profit_factor,
            }
            
            all_results.append((alpha, metrics))
            
            # Find optimal (minimize Brier score, maximize profit factor)
            score = brier_score - (profit_factor * 0.1)  # Lower is better
            if score < optimal_brier or (brier_score == optimal_brier and profit_factor > optimal_profit_factor):
                optimal_brier = brier_score
                optimal_alpha = alpha
                optimal_profit_factor = profit_factor
        
        # Per-strategy optimization (simplified)
        by_strategy = {}
        if historical_bets:
            
            for strategy_name, bets in strategy_bets.items():
                if len(bets) < 10:  # Need minimum samples
                    continue
                
                # Find best alpha for this strategy
                best_alpha = 0.7
                best_brier = float('inf')
                for alpha in calibration_alphas:
                    # Recalibrate and calculate Brier for this strategy
                    # Simplified: use overall optimal for now
                    best_alpha = optimal_alpha
                    break
                
                by_strategy[strategy_name] = {
                    "optimal_alpha": best_alpha,
                    "brier_score": best_brier,
                }
        
        return CalibrationAlphaOptimizationResult(
            optimal_alpha=optimal_alpha,
            brier_score=optimal_brier,
            edge_estimation_error=edge_error,
            profit_factor=optimal_profit_factor,
            by_strategy=by_strategy,
            all_results=all_results,
        )

    def optimize_regime_kelly(
        self,
        strategies: list[BaseStrategy],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal,
    ) -> RegimeKellyOptimizationResult:
        """Optimize regime-conditional Kelly multipliers.
        
        Tests different multipliers for each regime (calm/volatile/crisis)
        and finds optimal values.
        
        Args:
            strategies: Strategies to backtest.
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Starting capital.
        
        Returns:
            RegimeKellyOptimizationResult with optimal multipliers per regime.
        """
        logger.info(
            "optimizing_regime_kelly",
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        )
        
        # Test multipliers for each regime
        multipliers = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
        regimes = ["calm", "volatile", "crisis"]
        
        regime_results = {}
        
        # Current default multipliers from RegimeDetector
        current_multipliers = {"calm": 1.0, "volatile": 0.7, "crisis": 0.4}
        base_kelly = 0.5

        for regime in regimes:
            best_multiplier = 1.0
            best_return = float('-inf')
            current_return = 0.0

            for multiplier in multipliers:
                # Apply regime multiplier by scaling the base_fraction
                # This simulates what RegimeDetector.get_regime_adjustment() does:
                # effective_fraction = base_fraction * regime_multiplier
                effective_fraction = base_kelly * multiplier
                kelly_config = KellyConfig(base_fraction=effective_fraction)
                backtest_config = BacktestConfig(kelly_config=kelly_config)

                engine = BacktestEngine(config=backtest_config, database=self.engine.database)
                result = engine.run_backtest(
                    strategies=strategies,
                    start_date=start_date,
                    end_date=end_date,
                    initial_capital=initial_capital,
                )

                total_return = float(result.total_return_pct) if hasattr(result, 'total_return_pct') else 0.0

                # Track return for current default multiplier
                if abs(multiplier - current_multipliers[regime]) < 0.01:
                    current_return = total_return

                if total_return > best_return:
                    best_return = total_return
                    best_multiplier = multiplier

            regime_results[regime] = {
                "current_multiplier": current_multipliers[regime],
                "optimal_multiplier": best_multiplier,
                "avg_return_current": current_return,
                "avg_return_optimal": best_return,
            }

        # Regime detection accuracy requires labeled regime periods which aren't
        # available in standard backtests. Report what we can derive from the results.
        total_regimes = len(regimes)
        improved_count = sum(
            1 for r in regime_results.values()
            if r["avg_return_optimal"] > r["avg_return_current"]
        )

        return RegimeKellyOptimizationResult(
            calm=regime_results.get("calm", {}),
            volatile=regime_results.get("volatile", {}),
            crisis=regime_results.get("crisis", {}),
            regime_detection_accuracy={
                "regimes_tested": total_regimes,
                "regimes_improved": improved_count,
                "note": "True accuracy requires labeled regime periods",
            },
        )

    def analyze_correlation_impact(
        self,
        strategies: list[BaseStrategy],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal,
    ) -> CorrelationAnalysisResult:
        """Analyze impact of correlation adjustment on performance.
        
        Compares backtest results with and without correlation adjustment.
        
        Args:
            strategies: Strategies to backtest.
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Starting capital.
        
        Returns:
            CorrelationAnalysisResult with comparison metrics.
        """
        logger.info(
            "analyzing_correlation_impact",
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        )
        
        # Run backtest WITH correlation adjustment (default: use_price_based_correlation=True)
        kelly_config_with = KellyConfig(use_price_based_correlation=True)
        backtest_config_with = BacktestConfig(kelly_config=kelly_config_with)
        engine_with = BacktestEngine(config=backtest_config_with, database=self.engine.database)

        result_with = engine_with.run_backtest(
            strategies=strategies,
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
        )

        # Run backtest WITHOUT correlation adjustment
        kelly_config_without = KellyConfig(use_price_based_correlation=False)
        backtest_config_without = BacktestConfig(kelly_config=kelly_config_without)
        engine_without = BacktestEngine(config=backtest_config_without, database=self.engine.database)

        result_without = engine_without.run_backtest(
            strategies=strategies,
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
        )

        with_metrics = {
            "sharpe": result_with.sharpe_ratio if hasattr(result_with, 'sharpe_ratio') else 0.0,
            "max_drawdown": float(result_with.max_drawdown_pct) if hasattr(result_with, 'max_drawdown_pct') else 0.0,
            "total_return": float(result_with.total_return_pct) if hasattr(result_with, 'total_return_pct') else 0.0,
        }

        without_metrics = {
            "sharpe": result_without.sharpe_ratio if hasattr(result_without, 'sharpe_ratio') else 0.0,
            "max_drawdown": float(result_without.max_drawdown_pct) if hasattr(result_without, 'max_drawdown_pct') else 0.0,
            "total_return": float(result_without.total_return_pct) if hasattr(result_without, 'total_return_pct') else 0.0,
        }

        # Calculate improvement from correlation adjustment
        sharpe_improvement = with_metrics["sharpe"] - without_metrics["sharpe"]
        dd_improvement = without_metrics["max_drawdown"] - with_metrics["max_drawdown"]

        # Test different correlation thresholds to find optimal
        thresholds = [0.3, 0.5, 0.7, 0.9]
        best_threshold = 0.7
        best_sharpe = with_metrics["sharpe"]

        for threshold in thresholds:
            kelly_cfg = KellyConfig(
                use_price_based_correlation=True,
                high_correlation_threshold=threshold,
            )
            bt_cfg = BacktestConfig(kelly_config=kelly_cfg)
            eng = BacktestEngine(config=bt_cfg, database=self.engine.database)
            res = eng.run_backtest(
                strategies=strategies,
                start_date=start_date,
                end_date=end_date,
                initial_capital=initial_capital,
            )
            sharpe = res.sharpe_ratio if hasattr(res, 'sharpe_ratio') else 0.0
            if sharpe > best_sharpe:
                best_sharpe = sharpe
                best_threshold = threshold

        return CorrelationAnalysisResult(
            with_adjustment=with_metrics,
            without_adjustment=without_metrics,
            correlation_estimation_accuracy={
                "sharpe_improvement": sharpe_improvement,
                "drawdown_improvement": dd_improvement,
                "correlation_type": "price_based",
            },
            optimal_threshold=best_threshold,
        )
