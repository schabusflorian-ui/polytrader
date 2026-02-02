"""
Report generator for Kelly optimization results.

Generates YAML reports with optimization findings, recommendations, and metrics.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Optional

import yaml

from polytrader.backtest.edge_estimation_accuracy import EdgeAccuracyReport
from polytrader.backtest.kelly_optimizer import (
    BaseFractionOptimizationResult,
    CalibrationAlphaOptimizationResult,
    CorrelationAnalysisResult,
    RegimeKellyOptimizationResult,
)
from polytrader.backtest.probability_calibration_validator import CalibrationReport
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class KellyReportGenerator:
    """Generate YAML reports for Kelly optimization results."""

    def __init__(self, output_dir: Optional[str] = None):
        """Initialize report generator.
        
        Args:
            output_dir: Output directory for reports (default: current directory).
        """
        self.output_dir = Path(output_dir) if output_dir else Path.cwd()
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def generate_report(
        self,
        report_date: datetime,
        data_range: dict,
        task_1_base_fraction: Optional[BaseFractionOptimizationResult] = None,
        task_2_calibration_alpha: Optional[CalibrationAlphaOptimizationResult] = None,
        task_3_calibration: Optional[CalibrationReport] = None,
        task_4_edge_accuracy: Optional[EdgeAccuracyReport] = None,
        task_5_regime_kelly: Optional[RegimeKellyOptimizationResult] = None,
        task_6_correlation: Optional[CorrelationAnalysisResult] = None,
    ) -> str:
        """Generate complete Kelly optimization report.
        
        Args:
            report_date: Report generation date.
            data_range: Data range dictionary with start, end, resolved_markets, total_trades.
            task_1_base_fraction: Base fraction optimization results.
            task_2_calibration_alpha: Calibration alpha optimization results.
            task_3_calibration: Calibration validation results.
            task_4_edge_accuracy: Edge accuracy analysis results.
            task_5_regime_kelly: Regime Kelly optimization results.
            task_6_correlation: Correlation analysis results.
        
        Returns:
            Path to generated report file.
        """
        logger.info("generating_kelly_optimization_report", report_date=report_date.isoformat())
        
        # Build report structure
        report = {
            "report_date": report_date.isoformat(),
            "data_range": data_range,
        }
        
        # Task 1: Base Fraction
        if task_1_base_fraction:
            report["task_1_base_fraction"] = {
                "status": "complete",
                "optimal_base_fraction": task_1_base_fraction.optimal_base_fraction,
                "geometric_mean_return": task_1_base_fraction.geometric_mean_return,
                "max_drawdown": task_1_base_fraction.max_drawdown,
                "risk_of_ruin": task_1_base_fraction.risk_of_ruin,
                "kelly_number": task_1_base_fraction.kelly_number,
                "confidence_interval_95": list(task_1_base_fraction.confidence_interval_95),
                "recommendation": task_1_base_fraction.recommendation,
                "all_results": [
                    {
                        "base_fraction": fraction,
                        "geometric_mean_return": metrics["geometric_mean_return"],
                        "max_drawdown": metrics["max_drawdown"],
                        "risk_of_ruin": metrics["risk_of_ruin"],
                        "kelly_number": metrics["kelly_number"],
                    }
                    for fraction, metrics in task_1_base_fraction.all_results
                ],
            }
        else:
            report["task_1_base_fraction"] = {"status": "pending"}
        
        # Task 2: Calibration Alpha
        if task_2_calibration_alpha:
            report["task_2_calibration_alpha"] = {
                "status": "complete",
                "optimal_alpha": task_2_calibration_alpha.optimal_alpha,
                "brier_score": task_2_calibration_alpha.brier_score,
                "edge_estimation_error": task_2_calibration_alpha.edge_estimation_error,
                "profit_factor": task_2_calibration_alpha.profit_factor,
                "by_strategy": task_2_calibration_alpha.by_strategy,
                "recommendation": f"Use calibration_alpha={task_2_calibration_alpha.optimal_alpha:.2f}",
            }
        else:
            report["task_2_calibration_alpha"] = {"status": "pending"}
        
        # Task 3: Calibration Validation
        if task_3_calibration:
            report["task_3_calibration_validation"] = {
                "status": "complete",
                "overall_brier_score": task_3_calibration.overall_brier_score,
                "calibration_error": task_3_calibration.calibration_error,
                "by_confidence_bin": {
                    bin_key: {
                        "predicted_avg": bin_result.predicted_avg,
                        "actual_win_rate": bin_result.actual_win_rate,
                        "sample_size": bin_result.sample_size,
                        "calibration_error": bin_result.calibration_error,
                    }
                    for bin_key, bin_result in task_3_calibration.by_confidence_bin.items()
                },
                "by_strategy": task_3_calibration.by_strategy,
                "recommendations": task_3_calibration.recommendations,
            }
        else:
            report["task_3_calibration_validation"] = {"status": "pending"}
        
        # Task 4: Edge Accuracy
        if task_4_edge_accuracy:
            report["task_4_edge_estimation_accuracy"] = {
                "status": "complete",
                "overall": {
                    "mean_error": task_4_edge_accuracy.overall.mean_error,
                    "std_error": task_4_edge_accuracy.overall.std_error,
                    "mean_absolute_error": task_4_edge_accuracy.overall.mean_absolute_error,
                    "bias": task_4_edge_accuracy.overall.bias,
                },
                "by_strategy": {
                    strategy: {
                        "mean_error": analysis.mean_error,
                        "bias": analysis.bias,
                    }
                    for strategy, analysis in task_4_edge_accuracy.by_strategy.items()
                },
                "by_category": {
                    category: {
                        "mean_error": analysis.mean_error,
                        "bias": analysis.bias,
                    }
                    for category, analysis in task_4_edge_accuracy.by_category.items()
                },
                "by_liquidity_tier": {
                    tier: {
                        "mean_error": analysis.mean_error,
                        "bias": analysis.bias,
                    }
                    for tier, analysis in task_4_edge_accuracy.by_liquidity_tier.items()
                },
                "recommendations": task_4_edge_accuracy.recommendations,
            }
        else:
            report["task_4_edge_estimation_accuracy"] = {"status": "pending"}
        
        # Task 5: Regime Kelly
        if task_5_regime_kelly:
            report["task_5_regime_conditional_kelly"] = {
                "status": "complete",
                "calm": task_5_regime_kelly.calm,
                "volatile": task_5_regime_kelly.volatile,
                "crisis": task_5_regime_kelly.crisis,
                "regime_detection_accuracy": task_5_regime_kelly.regime_detection_accuracy,
            }
        else:
            report["task_5_regime_conditional_kelly"] = {"status": "pending"}
        
        # Task 6: Correlation
        if task_6_correlation:
            report["task_6_correlation_analysis"] = {
                "status": "complete",
                "correlation_adjustment_impact": {
                    "with_adjustment": task_6_correlation.with_adjustment,
                    "without_adjustment": task_6_correlation.without_adjustment,
                },
                "correlation_estimation_accuracy": task_6_correlation.correlation_estimation_accuracy,
                "optimal_threshold": {
                    "current": 0.7,
                    "recommended": task_6_correlation.optimal_threshold,
                },
            }
        else:
            report["task_6_correlation_analysis"] = {"status": "pending"}
        
        # Generate summary
        report["summary"] = self._generate_summary(
            task_1_base_fraction,
            task_2_calibration_alpha,
            task_3_calibration,
            task_4_edge_accuracy,
            task_5_regime_kelly,
            task_6_correlation,
        )
        
        # Flag critical issues
        report["critical_issues"] = self._flag_critical_issues(
            task_3_calibration,
            task_4_edge_accuracy,
            task_1_base_fraction,
        )
        
        # Write to file
        filename = f"KELLY_OPTIMIZATION_REPORT_{report_date.strftime('%Y%m%d_%H%M%S')}.yaml"
        filepath = self.output_dir / filename
        
        with open(filepath, 'w') as f:
            yaml.dump(report, f, default_flow_style=False, sort_keys=False)
        
        logger.info("kelly_optimization_report_generated", filepath=str(filepath))
        
        return str(filepath)

    def _generate_summary(
        self,
        task_1: Optional[BaseFractionOptimizationResult],
        task_2: Optional[CalibrationAlphaOptimizationResult],
        task_3: Optional[CalibrationReport],
        task_4: Optional[EdgeAccuracyReport],
        task_5: Optional[RegimeKellyOptimizationResult],
        task_6: Optional[CorrelationAnalysisResult],
    ) -> dict:
        """Generate summary section.
        
        Args:
            task_1: Base fraction results.
            task_2: Calibration alpha results.
            task_3: Calibration validation results.
            task_4: Edge accuracy results.
            task_5: Regime Kelly results.
            task_6: Correlation results.
        
        Returns:
            Summary dictionary.
        """
        key_findings = []
        recommended_changes = []
        risks = []
        
        # Task 1 findings
        if task_1:
            key_findings.append(
                f"Optimal base_fraction: {task_1.optimal_base_fraction:.2f} "
                f"(geometric mean return: {task_1.geometric_mean_return:.4f})"
            )
            recommended_changes.append({
                "parameter": "base_fraction",
                "current": 0.5,
                "recommended": task_1.optimal_base_fraction,
                "confidence": "high" if task_1.risk_of_ruin < 0.01 else "medium",
                "evidence": task_1.recommendation,
            })
        
        # Task 2 findings
        if task_2:
            key_findings.append(
                f"Optimal calibration_alpha: {task_2.optimal_alpha:.2f} "
                f"(Brier score: {task_2.brier_score:.3f})"
            )
            recommended_changes.append({
                "parameter": "calibration_alpha",
                "current": 0.7,
                "recommended": task_2.optimal_alpha,
                "confidence": "high" if task_2.brier_score < 0.2 else "medium",
                "evidence": f"Brier score minimization",
            })
        
        # Task 3 findings
        if task_3:
            if task_3.overall_brier_score > 0.3:
                key_findings.append(
                    f"CRITICAL: Poor calibration (Brier score: {task_3.overall_brier_score:.3f})"
                )
                risks.append("Poor calibration may lead to overbetting and ruin")
        
        # Task 4 findings
        if task_4:
            if task_4.overall.bias == "overestimate" and task_4.overall.mean_error > 0.30:
                key_findings.append(
                    f"CRITICAL: Edge overestimation of {task_4.overall.mean_error*100:.1f}%"
                )
                risks.append("Edge overestimation leads to overbetting and higher risk of ruin")
        
        # Task 5 findings
        if task_5:
            key_findings.append(
                f"Regime multipliers: calm={task_5.calm.get('optimal_multiplier', 1.0):.2f}, "
                f"volatile={task_5.volatile.get('optimal_multiplier', 0.7):.2f}, "
                f"crisis={task_5.crisis.get('optimal_multiplier', 0.4):.2f}"
            )
        
        # Task 6 findings
        if task_6:
            key_findings.append(
                f"Correlation adjustment impact: "
                f"Sharpe with={task_6.with_adjustment.get('sharpe', 0.0):.2f}, "
                f"without={task_6.without_adjustment.get('sharpe', 0.0):.2f}"
            )
        
        return {
            "key_findings": key_findings,
            "recommended_changes": recommended_changes,
            "risks": risks,
        }

    def _flag_critical_issues(
        self,
        task_3: Optional[CalibrationReport],
        task_4: Optional[EdgeAccuracyReport],
        task_1: Optional[BaseFractionOptimizationResult],
    ) -> list[str]:
        """Flag critical issues that need immediate attention.
        
        Args:
            task_3: Calibration validation results.
            task_4: Edge accuracy results.
            task_1: Base fraction results.
        
        Returns:
            List of critical issue descriptions.
        """
        issues = []
        
        # Check Brier score
        if task_3 and task_3.overall_brier_score > 0.3:
            issues.append(
                f"CRITICAL: Brier score {task_3.overall_brier_score:.3f} > 0.3 (poor calibration)"
            )
        
        # Check edge estimation error
        if task_4 and abs(task_4.overall.mean_error) > 0.30:
            issues.append(
                f"CRITICAL: Edge estimation error {abs(task_4.overall.mean_error)*100:.1f}% > 30%"
            )
        
        # Check max drawdown
        if task_1 and task_1.max_drawdown > 0.30:
            issues.append(
                f"CRITICAL: Max drawdown {task_1.max_drawdown*100:.1f}% > 30% in backtest"
            )
        
        # Check risk of ruin
        if task_1 and task_1.risk_of_ruin > 0.05:
            issues.append(
                f"CRITICAL: Risk of ruin {task_1.risk_of_ruin*100:.1f}% > 5%"
            )
        
        if not issues:
            issues.append("No critical issues detected.")
        
        return issues
