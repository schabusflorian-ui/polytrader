"""
Strategy Optimization Pipeline - Systematic per-strategy parameter tuning.

Orchestrates the full optimization workflow for a single strategy:
1. Baseline measurement with current parameters
2. Sensitivity analysis (which parameters matter?)
3. Optimization (grid or Bayesian)
4. Validation (walk-forward + holdout)
5. Reporting (JSON with baseline vs optimized comparison)

Composes existing tools: ParameterOptimizer, WalkForwardAnalyzer, BacktestEngine.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

from polytrader.backtest.engine import BacktestEngine, BacktestConfig
from polytrader.backtest.optimization import ParameterOptimizer, OptimizationResult
from polytrader.backtest.results import BacktestResult
from polytrader.backtest.walk_forward import WalkForwardAnalyzer, WalkForwardResult
from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

logger = get_logger(__name__)


@dataclass
class SensitivityResult:
    """Result of parameter sensitivity analysis."""
    rankings: list[dict[str, Any]]
    """Parameters ranked by impact, each with name, impact, scores."""
    baseline_score: float
    top_params: list[str]
    """Top 5 most impactful parameter names."""


@dataclass
class ValidationResult:
    """Result of walk-forward and holdout validation."""
    walk_forward: Optional[WalkForwardResult] = None
    holdout_sharpe: float = 0.0
    holdout_trades: int = 0
    overfitting_score: float = 0.0
    consistency_score: float = 0.0
    degradation_detected: bool = False
    passed: bool = False
    rejection_reasons: list[str] = field(default_factory=list)


@dataclass
class PipelineReport:
    """Complete optimization report for a single strategy."""
    strategy_name: str
    timestamp: str
    baseline: dict[str, Any]
    sensitivity: Optional[dict[str, Any]] = None
    optimization: Optional[dict[str, Any]] = None
    validation: Optional[dict[str, Any]] = None
    recommendation: str = "NOT_RUN"
    """PROMOTE, PAPER_TRADE, REJECT, or NOT_RUN."""


class StrategyOptimizationPipeline:
    """Orchestrates per-strategy parameter optimization.

    Composes existing BacktestEngine, ParameterOptimizer, and
    WalkForwardAnalyzer into a sequential workflow.
    """

    # Validation thresholds — tuned for prediction market signal frequency.
    # Prediction markets trade infrequently; equity-style thresholds (30 trades,
    # 50% consistency) reject most valid strategies.
    MIN_OOS_TRADES: int = 5
    MAX_OVERFITTING_SCORE: float = 1.5
    MIN_CONSISTENCY_SCORE: float = 0.3

    def __init__(
        self,
        config: Optional[BacktestConfig] = None,
        reports_dir: str = "reports/optimization",
        max_markets: Optional[int] = None,
    ) -> None:
        if config is not None:
            self.config = config
        else:
            # Use low min_confidence for per-strategy optimization — the default
            # 0.5 is designed for multi-strategy ensembles and filters out most
            # single-strategy signals.
            self.config = BacktestConfig(min_confidence=0.05)
        self.engine = BacktestEngine(config=self.config)
        self.optimizer = ParameterOptimizer(engine=self.engine, config=self.config)
        self.walk_forward = WalkForwardAnalyzer(engine=self.engine, config=self.config)
        self.reports_dir = Path(reports_dir)
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self.max_markets = max_markets

    def measure_baseline(
        self,
        strategy_name: str,
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal = Decimal("10000"),
    ) -> BacktestResult:
        """Run backtest with current registry defaults.

        Args:
            strategy_name: Registered strategy name.
            start_date: Backtest start.
            end_date: Backtest end.
            initial_capital: Starting capital.

        Returns:
            BacktestResult with current default parameters.
        """
        strategy = self._create_strategy_from_registry(strategy_name)

        logger.info(
            "baseline_measurement_started",
            strategy=strategy_name,
            start=start_date.isoformat(),
            end=end_date.isoformat(),
        )

        result = self.engine.run_backtest(
            strategies=[strategy],
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
            max_markets=self.max_markets,
        )

        logger.info(
            "baseline_measurement_completed",
            strategy=strategy_name,
            sharpe=result.sharpe_ratio,
            trades=result.total_trades,
            win_rate=result.win_rate,
        )

        return result

    def run_sensitivity(
        self,
        strategy_name: str,
        param_space: dict[str, Any],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal = Decimal("10000"),
        objective: str = "sharpe_ratio",
    ) -> SensitivityResult:
        """Run one-at-a-time parameter sensitivity analysis.

        Args:
            strategy_name: Registered strategy name.
            param_space: Full parameter space (grid format).
                Only default values (middle of ranges) are used as baseline.
            start_date: Backtest start.
            end_date: Backtest end.
            initial_capital: Starting capital.
            objective: Metric to measure sensitivity against.

        Returns:
            SensitivityResult with parameters ranked by impact.
        """
        strategy_class = self._get_strategy_class(strategy_name)
        default_params = self._get_default_params(strategy_name)

        logger.info(
            "sensitivity_analysis_started",
            strategy=strategy_name,
            params=list(default_params.keys()),
        )

        rankings = self.optimizer.run_sensitivity_analysis(
            strategy_class=strategy_class,
            default_params=default_params,
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
            objective=objective,
            max_markets=self.max_markets,
        )

        baseline_score = rankings[0]["scores"]["default"] if rankings else 0.0
        top_params = [r["name"] for r in rankings[:5]]

        return SensitivityResult(
            rankings=rankings,
            baseline_score=baseline_score,
            top_params=top_params,
        )

    def optimize(
        self,
        strategy_name: str,
        param_space: dict[str, Any],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal = Decimal("10000"),
        objective: str = "composite",
        method: str = "auto",
        bayesian_iterations: int = 50,
    ) -> OptimizationResult:
        """Run parameter optimization.

        Method "auto" selects grid for <=3 params, Bayesian for 4+.

        Args:
            strategy_name: Registered strategy name.
            param_space: Parameter space (grid or bayesian format depending on method).
            start_date: Optimization start (should be first 80% of data).
            end_date: Optimization end.
            initial_capital: Starting capital.
            objective: Objective function name.
            method: "grid", "bayesian", or "auto".
            bayesian_iterations: Iterations for Bayesian optimization.

        Returns:
            OptimizationResult with best parameters.
        """
        strategy_class = self._get_strategy_class(strategy_name)

        # Auto-select method
        if method == "auto":
            n_params = len(param_space)
            method = "grid_search" if n_params <= 3 else "bayesian"
            logger.info(
                "auto_selected_method",
                method=method,
                n_params=n_params,
            )
        elif method == "grid":
            method = "grid_search"

        kwargs = {}
        if method == "bayesian":
            kwargs["n_iterations"] = bayesian_iterations

        return self.optimizer.optimize_parameters(
            strategy_class=strategy_class,
            param_space=param_space,
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
            objective=objective,
            method=method,
            max_markets=self.max_markets,
            **kwargs,
        )

    def validate(
        self,
        strategy_name: str,
        best_params: dict[str, Any],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal = Decimal("10000"),
        train_days: int = 30,
        test_days: int = 7,
    ) -> ValidationResult:
        """Validate optimized parameters with walk-forward analysis.

        Args:
            strategy_name: Registered strategy name.
            best_params: Optimized parameter values.
            start_date: Validation period start.
            end_date: Validation period end.
            initial_capital: Starting capital per window.
            train_days: Training window size in days.
            test_days: Test window size in days.

        Returns:
            ValidationResult with pass/fail and metrics.
        """
        strategy_class = self._get_strategy_class(strategy_name)
        strategy = self.optimizer._create_strategy_with_params(
            strategy_class, best_params
        )

        rejection_reasons = []

        # Walk-forward validation
        logger.info(
            "walk_forward_validation_started",
            strategy=strategy_name,
            train_days=train_days,
            test_days=test_days,
        )

        wf_result = self.walk_forward.run_walk_forward(
            strategies=[strategy],
            start_date=start_date,
            end_date=end_date,
            train_period=timedelta(days=train_days),
            test_period=timedelta(days=test_days),
            initial_capital=initial_capital,
            anchored=True,
            max_markets=self.max_markets,
        )

        overfitting_score = wf_result.overfitting_score
        consistency_score = wf_result.consistency_score
        degradation_detected = wf_result.degradation_detected

        # Check validation criteria
        if overfitting_score > self.MAX_OVERFITTING_SCORE:
            rejection_reasons.append(
                f"Overfitting score {overfitting_score:.2f} > {self.MAX_OVERFITTING_SCORE}"
            )

        if consistency_score < self.MIN_CONSISTENCY_SCORE:
            rejection_reasons.append(
                f"Consistency score {consistency_score:.2f} < {self.MIN_CONSISTENCY_SCORE}"
            )

        if degradation_detected:
            rejection_reasons.append("Edge degradation detected across windows")

        # Check total OOS trades
        total_oos_trades = sum(
            r.total_trades for r in wf_result.test_results if r
        )
        if total_oos_trades < self.MIN_OOS_TRADES:
            rejection_reasons.append(
                f"Only {total_oos_trades} OOS trades (need {self.MIN_OOS_TRADES})"
            )

        # Holdout: run on last 20% of data
        holdout_start = end_date - timedelta(
            days=int((end_date - start_date).days * 0.2)
        )
        try:
            holdout_result = self.engine.run_backtest(
                strategies=[strategy],
                start_date=holdout_start,
                end_date=end_date,
                initial_capital=initial_capital,
                max_markets=self.max_markets,
            )
            holdout_sharpe = holdout_result.sharpe_ratio
            holdout_trades = holdout_result.total_trades
        except Exception as e:
            logger.warning("holdout_validation_failed", error=str(e))
            holdout_sharpe = 0.0
            holdout_trades = 0
            rejection_reasons.append(f"Holdout backtest failed: {e}")

        if holdout_sharpe <= 0:
            rejection_reasons.append(
                f"Negative holdout Sharpe: {holdout_sharpe:.2f}"
            )

        passed = len(rejection_reasons) == 0

        logger.info(
            "validation_completed",
            strategy=strategy_name,
            passed=passed,
            overfitting_score=overfitting_score,
            consistency_score=consistency_score,
            holdout_sharpe=holdout_sharpe,
            rejection_reasons=rejection_reasons,
        )

        return ValidationResult(
            walk_forward=wf_result,
            holdout_sharpe=holdout_sharpe,
            holdout_trades=holdout_trades,
            overfitting_score=overfitting_score,
            consistency_score=consistency_score,
            degradation_detected=degradation_detected,
            passed=passed,
            rejection_reasons=rejection_reasons,
        )

    def generate_report(
        self,
        strategy_name: str,
        baseline: BacktestResult,
        sensitivity: Optional[SensitivityResult] = None,
        optimization: Optional[OptimizationResult] = None,
        validation: Optional[ValidationResult] = None,
        save: bool = True,
    ) -> PipelineReport:
        """Generate JSON report comparing baseline vs optimized.

        Args:
            strategy_name: Strategy name.
            baseline: Baseline backtest result.
            sensitivity: Optional sensitivity analysis result.
            optimization: Optional optimization result.
            validation: Optional validation result.
            save: Whether to save report to disk.

        Returns:
            PipelineReport with all results.
        """
        baseline_dict = {
            "sharpe_ratio": baseline.sharpe_ratio,
            "sortino_ratio": baseline.sortino_ratio,
            "total_return_pct": baseline.total_return_pct,
            "max_drawdown_pct": baseline.max_drawdown_pct,
            "win_rate": baseline.win_rate,
            "profit_factor": baseline.profit_factor,
            "total_trades": baseline.total_trades,
            "category_performance": {
                cat: {
                    "total_trades": cp.total_trades,
                    "winning_trades": cp.winning_trades,
                    "win_rate": cp.win_rate,
                    "total_pnl": float(cp.total_pnl),
                    "avg_pnl": float(cp.avg_pnl),
                    "profit_factor": cp.profit_factor,
                }
                for cat, cp in baseline.category_performance.items()
            } if baseline.category_performance else {},
        }

        sensitivity_dict = None
        if sensitivity:
            sensitivity_dict = {
                "baseline_score": sensitivity.baseline_score,
                "top_params": sensitivity.top_params,
                "rankings": sensitivity.rankings,
            }

        optimization_dict = None
        if optimization:
            opt_result = optimization.best_result
            optimization_dict = {
                "best_params": optimization.best_params,
                "best_score": optimization.best_score,
                "metrics": {
                    "sharpe_ratio": opt_result.sharpe_ratio if opt_result else 0.0,
                    "sortino_ratio": opt_result.sortino_ratio if opt_result else 0.0,
                    "total_return_pct": opt_result.total_return_pct if opt_result else 0.0,
                    "max_drawdown_pct": opt_result.max_drawdown_pct if opt_result else 0.0,
                    "win_rate": opt_result.win_rate if opt_result else 0.0,
                    "profit_factor": opt_result.profit_factor if opt_result else 0.0,
                    "total_trades": opt_result.total_trades if opt_result else 0,
                    "category_performance": {
                        cat: {
                            "total_trades": cp.total_trades,
                            "winning_trades": cp.winning_trades,
                            "win_rate": cp.win_rate,
                            "total_pnl": float(cp.total_pnl),
                            "avg_pnl": float(cp.avg_pnl),
                            "profit_factor": cp.profit_factor,
                        }
                        for cat, cp in opt_result.category_performance.items()
                    } if opt_result and opt_result.category_performance else {},
                },
                "improvement": {
                    "sharpe_delta": (
                        (opt_result.sharpe_ratio - baseline.sharpe_ratio)
                        if opt_result else 0.0
                    ),
                    "win_rate_delta": (
                        (opt_result.win_rate - baseline.win_rate)
                        if opt_result else 0.0
                    ),
                },
                "trials_count": len(optimization.all_results) if optimization.all_results else 0,
                "all_trials": self._serialize_trials(optimization.all_results),
            }

        validation_dict = None
        if validation:
            wf = validation.walk_forward
            validation_dict = {
                "passed": validation.passed,
                "holdout_sharpe": validation.holdout_sharpe,
                "holdout_trades": validation.holdout_trades,
                "overfitting_score": validation.overfitting_score,
                "consistency_score": validation.consistency_score,
                "degradation_detected": validation.degradation_detected,
                "rejection_reasons": validation.rejection_reasons,
                "walk_forward_avg_oos_sharpe": (
                    wf.avg_test_sharpe if wf else 0.0
                ),
                # Degradation trend details
                "sharpe_trend_slope": wf.sharpe_trend_slope if wf else 0.0,
                "sharpe_trend_r2": wf.sharpe_trend_r2 if wf else 0.0,
                # Statistical significance
                "train_test_pvalue": wf.train_test_pvalue if wf else 0.0,
                "permutation_pvalue": wf.permutation_pvalue if wf else 0.0,
                "confidence_intervals": (
                    {k: list(v) for k, v in wf.confidence_intervals.items()}
                    if wf and wf.confidence_intervals else None
                ),
                # Per-window metrics
                "walk_forward_windows": (
                    self._serialize_windows(wf.windows) if wf else []
                ),
            }

        # Determine recommendation
        recommendation = "NOT_RUN"
        if validation:
            if validation.passed:
                recommendation = "PROMOTE"
            elif validation.holdout_sharpe > 0 and len(validation.rejection_reasons) <= 1:
                recommendation = "PAPER_TRADE"
            else:
                recommendation = "REJECT"

        report = PipelineReport(
            strategy_name=strategy_name,
            timestamp=datetime.now(timezone.utc).isoformat(),
            baseline=baseline_dict,
            sensitivity=sensitivity_dict,
            optimization=optimization_dict,
            validation=validation_dict,
            recommendation=recommendation,
        )

        if save:
            output_path = self.reports_dir / f"{strategy_name}.json"
            with open(output_path, "w") as f:
                json.dump(asdict(report), f, indent=2, default=str)
            logger.info("report_saved", path=str(output_path))

        return report

    @staticmethod
    def _serialize_trials(
        all_results: Optional[list[tuple[dict, BacktestResult, float]]],
    ) -> list[dict[str, Any]]:
        """Serialize all optimization trials for the report."""
        if not all_results:
            return []
        trials = []
        for params, result, score in all_results:
            trials.append({
                "params": params,
                "score": score,
                "sharpe_ratio": result.sharpe_ratio if result else 0.0,
                "total_return_pct": result.total_return_pct if result else 0.0,
                "win_rate": result.win_rate if result else 0.0,
                "profit_factor": result.profit_factor if result else 0.0,
                "total_trades": result.total_trades if result else 0,
            })
        # Sort by score descending (best first)
        trials.sort(key=lambda t: t["score"], reverse=True)
        return trials

    @staticmethod
    def _serialize_windows(
        windows: list,
    ) -> list[dict[str, Any]]:
        """Serialize walk-forward windows for the report."""
        serialized = []
        for i, window in enumerate(windows):
            entry = {
                "window": i,
                "train_start": window.train_start.isoformat(),
                "train_end": window.train_end.isoformat(),
                "test_start": window.test_start.isoformat(),
                "test_end": window.test_end.isoformat(),
            }
            if window.train_result:
                entry["train_metrics"] = {
                    "sharpe_ratio": window.train_result.sharpe_ratio,
                    "total_return_pct": window.train_result.total_return_pct,
                    "win_rate": window.train_result.win_rate,
                    "total_trades": window.train_result.total_trades,
                }
            if window.test_result:
                entry["test_metrics"] = {
                    "sharpe_ratio": window.test_result.sharpe_ratio,
                    "total_return_pct": window.test_result.total_return_pct,
                    "win_rate": window.test_result.win_rate,
                    "total_trades": window.test_result.total_trades,
                }
            serialized.append(entry)
        return serialized

    def reduce_param_space(
        self,
        param_space: dict[str, Any],
        sensitivity: SensitivityResult,
        top_k: int = 3,
    ) -> dict[str, Any]:
        """Keep only the top-K most impactful parameters in the grid.

        Args:
            param_space: Full parameter space (grid format).
            sensitivity: Sensitivity analysis result with ranked parameters.
            top_k: Number of top parameters to keep.

        Returns:
            Reduced parameter space with only top-K parameters.
        """
        top_names = set(sensitivity.top_params[:top_k])
        reduced = {k: v for k, v in param_space.items() if k in top_names}

        logger.info(
            "param_space_reduced",
            original_params=list(param_space.keys()),
            kept_params=list(reduced.keys()),
            top_k=top_k,
        )

        return reduced

    def _get_strategy_class(self, strategy_name: str) -> type[BaseStrategy]:
        """Get strategy class from registry."""
        registry = get_default_registry()
        metadata = registry.get(strategy_name)
        if not metadata:
            raise ValueError(f"Strategy '{strategy_name}' not found in registry")
        return metadata.strategy_class

    def _get_default_params(self, strategy_name: str) -> dict[str, Any]:
        """Get default parameters from registry config."""
        registry = get_default_registry()
        metadata = registry.get(strategy_name)
        if not metadata:
            raise ValueError(f"Strategy '{strategy_name}' not found in registry")
        return dict(metadata.default_config)

    def _create_strategy_from_registry(
        self, strategy_name: str
    ) -> BaseStrategy:
        """Create strategy instance with registry defaults."""
        strategy_class = self._get_strategy_class(strategy_name)
        default_config = self._get_default_params(strategy_name)
        return self.optimizer._create_strategy_with_params(
            strategy_class, default_config
        )
