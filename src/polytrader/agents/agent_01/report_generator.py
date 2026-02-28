"""
Report Generator for Agent 01.

Generates comprehensive backtest reports in YAML format matching the prompt specification.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import yaml

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class ReportGenerator:
    """Generates backtest reports for Agent 01."""

    def __init__(self, base_path: Optional[Path] = None):
        """Initialize report generator.
        
        Args:
            base_path: Base path for reports. Defaults to docs/learnings/agent_01/backtest_results/
        """
        if base_path is None:
            project_root = Path(__file__).parent.parent.parent.parent.parent
            base_path = project_root / "docs" / "learnings" / "agent_01" / "backtest_results"
        
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
    
    def generate_backtest_report(
        self,
        report_date: str,
        data_range: dict[str, str],
        baseline_results: Optional[dict[str, Any]] = None,
        optimization_results: Optional[dict[str, Any]] = None,
        category_results: Optional[dict[str, Any]] = None,
        regime_results: Optional[dict[str, Any]] = None,
        factor_results: Optional[dict[str, Any]] = None,
        execution_results: Optional[dict[str, Any]] = None,
        stress_results: Optional[dict[str, Any]] = None,
        signal_decay_results: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Generate comprehensive backtest report.
        
        Args:
            report_date: Report date (YYYY-MM-DD).
            data_range: Dictionary with 'start' and 'end' dates.
            baseline_results: Baseline performance results.
            optimization_results: Parameter optimization results.
            category_results: Category-specific performance results.
            regime_results: Regime-conditional performance results.
            factor_results: Factor exposure analysis results.
            execution_results: Execution reality check results.
            stress_results: Stress testing results.
            signal_decay_results: Signal decay analysis results.
            
        Returns:
            Complete report dictionary.
        """
        # Generate executive summary
        executive_summary = self.generate_executive_summary(
            baseline_results=baseline_results,
            category_results=category_results,
        )
        
        # Generate strategy reports
        strategy_reports = self.generate_strategy_reports(
            baseline_results=baseline_results,
            optimization_results=optimization_results,
            category_results=category_results,
            regime_results=regime_results,
            execution_results=execution_results,
        )
        
        # Generate recommendations
        recommendations = self.generate_recommendations(
            baseline_results=baseline_results,
            optimization_results=optimization_results,
            category_results=category_results,
            regime_results=regime_results,
            execution_results=execution_results,
        )
        
        report = {
            "report_date": report_date,
            "data_range": data_range,
            "executive_summary": executive_summary,
            "strategy_reports": strategy_reports,
            "recommended_changes": recommendations,
        }
        
        # Add detailed results if available
        if baseline_results:
            report["baseline_performance"] = baseline_results
        if optimization_results:
            report["parameter_optimization"] = optimization_results
        if category_results:
            report["category_performance"] = category_results
        if regime_results:
            report["regime_performance"] = regime_results
        if factor_results:
            report["factor_exposure"] = factor_results
        if execution_results:
            report["execution_reality"] = execution_results
        if stress_results:
            report["stress_testing"] = stress_results
        if signal_decay_results:
            report["signal_decay"] = signal_decay_results
        
        return report
    
    def generate_executive_summary(
        self,
        baseline_results: Optional[dict[str, Any]] = None,
        category_results: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Generate executive summary.
        
        Args:
            baseline_results: Baseline performance results.
            category_results: Category-specific performance results.
            
        Returns:
            Executive summary dictionary.
        """
        if not baseline_results:
            return {
                "best_strategy": None,
                "worst_strategy": None,
                "overall_assessment": "No baseline results available",
            }
        
        # Find best and worst strategies by Sharpe
        strategy_ranking = baseline_results.get("strategy_ranking", [])
        
        best_strategy = strategy_ranking[0]["strategy"] if strategy_ranking else None
        worst_strategy = strategy_ranking[-1]["strategy"] if strategy_ranking else None
        
        # Generate assessment
        assessment_parts = []
        if category_results:
            # Identify best/worst categories
            for strategy_name, cat_data in category_results.items():
                if "best_categories" in cat_data:
                    best_cats = cat_data["best_categories"]
                    worst_cats = cat_data.get("worst_categories", [])
                    if best_cats:
                        assessment_parts.append(
                            f"{strategy_name} performs well in {', '.join(best_cats)}"
                        )
                    if worst_cats:
                        assessment_parts.append(
                            f"{strategy_name} weak in {', '.join(worst_cats)}"
                        )
        
        overall_assessment = ". ".join(assessment_parts) if assessment_parts else "Baseline assessment complete"
        
        return {
            "best_strategy": best_strategy,
            "worst_strategy": worst_strategy,
            "overall_assessment": overall_assessment,
        }
    
    def generate_strategy_reports(
        self,
        baseline_results: Optional[dict[str, Any]] = None,
        optimization_results: Optional[dict[str, Any]] = None,
        category_results: Optional[dict[str, Any]] = None,
        regime_results: Optional[dict[str, Any]] = None,
        execution_results: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Generate per-strategy detailed reports.
        
        Args:
            baseline_results: Baseline performance results.
            optimization_results: Parameter optimization results.
            category_results: Category-specific performance results.
            regime_results: Regime-conditional performance results.
            execution_results: Execution reality check results.
            
        Returns:
            Dictionary of strategy reports.
        """
        strategy_reports = {}
        
        if not baseline_results:
            return strategy_reports
        
        baseline_perf = baseline_results.get("baseline_performance", {})
        
        for strategy_name, baseline_data in baseline_perf.items():
            if "error" in baseline_data:
                continue
            
            # Determine status
            sharpe = baseline_data.get("sharpe_ratio", 0)
            if sharpe >= 1.0:
                status = "production_ready"
            elif sharpe >= 0.5:
                status = "needs_optimization"
            else:
                status = "not_viable"
            
            report = {
                "status": status,
                "baseline_sharpe": sharpe,
                "baseline_return": baseline_data.get("total_return"),
                "recommended_parameters": {},
                "category_recommendations": {},
                "regime_recommendations": {},
                "execution_recommendations": {},
                "risk_warnings": [],
            }
            
            # Add optimization results if available
            if optimization_results and strategy_name in optimization_results:
                opt_data = optimization_results[strategy_name]
                report["optimized_sharpe"] = opt_data.get("test_performance", {}).get("sharpe")
                report["recommended_parameters"] = opt_data.get("optimal_parameters", {})
            
            # Add category recommendations
            if category_results and strategy_name in category_results:
                cat_data = category_results[strategy_name]
                report["category_recommendations"] = {
                    "enable": cat_data.get("best_categories", []),
                    "disable": cat_data.get("worst_categories", []),
                }
            
            # Add regime recommendations
            if regime_results and strategy_name in regime_results:
                regime_data = regime_results[strategy_name]
                if not regime_data.get("regime_robust", True):
                    worst_regime = regime_data.get("worst_regime")
                    if worst_regime:
                        report["regime_recommendations"] = {
                            "reduce_size_in": [worst_regime],
                        }
            
            # Add execution recommendations
            if execution_results and strategy_name in execution_results:
                exec_data = execution_results[strategy_name]
                breakeven_edge = exec_data.get("breakeven_edge")
                if breakeven_edge:
                    report["execution_recommendations"] = {
                        "min_edge_threshold": breakeven_edge,
                    }
            
            # Add risk warnings
            if sharpe < 0.5:
                report["risk_warnings"].append("Sharpe ratio below 0.5, strategy may not be viable")
            
            if baseline_data.get("max_drawdown", 0) > 25:
                report["risk_warnings"].append("Maximum drawdown exceeds 25%")
            
            strategy_reports[strategy_name] = report
        
        return strategy_reports
    
    def generate_recommendations(
        self,
        baseline_results: Optional[dict[str, Any]] = None,
        optimization_results: Optional[dict[str, Any]] = None,
        category_results: Optional[dict[str, Any]] = None,
        regime_results: Optional[dict[str, Any]] = None,
        execution_results: Optional[dict[str, Any]] = None,
    ) -> list[dict[str, Any]]:
        """Generate actionable recommendations.
        
        Args:
            baseline_results: Baseline performance results.
            optimization_results: Parameter optimization results.
            category_results: Category-specific performance results.
            regime_results: Regime-conditional performance results.
            execution_results: Execution reality check results.
            
        Returns:
            List of recommendation dictionaries.
        """
        recommendations = []
        
        # Recommendations from execution analysis
        if execution_results:
            for strategy_name, exec_data in execution_results.items():
                breakeven_edge = exec_data.get("breakeven_edge")
                current_threshold = exec_data.get("current_min_edge_threshold")
                
                if breakeven_edge and current_threshold:
                    if breakeven_edge > current_threshold:
                        recommendations.append({
                            "strategy": strategy_name,
                            "change": f"Increase min_edge_threshold from {current_threshold} to {breakeven_edge}",
                            "reason": "Current threshold below breakeven after costs",
                            "confidence": "high",
                        })
        
        # Recommendations from baseline results
        if baseline_results:
            baseline_perf = baseline_results.get("baseline_performance", {})
            for strategy_name, data in baseline_perf.items():
                sharpe = data.get("sharpe_ratio", 0)
                if sharpe < 0.5:
                    recommendations.append({
                        "strategy": strategy_name,
                        "change": "Disable for now",
                        "reason": f"Sharpe {sharpe:.2f} < 0.5 after costs, insufficient edge",
                        "confidence": "high",
                    })
        
        return recommendations
    
    def save_report(
        self,
        report: dict[str, Any],
        filename: Optional[str] = None,
    ) -> Path:
        """Save report to YAML file.
        
        Args:
            report: Report dictionary.
            filename: Optional filename (defaults to report_date).
            
        Returns:
            Path to saved report file.
        """
        if filename is None:
            report_date = report.get("report_date", datetime.now(timezone.utc).strftime("%Y-%m-%d"))
            filename = f"{report_date}_backtest_report.yaml"
        
        filepath = self.base_path / filename
        
        with open(filepath, "w") as f:
            yaml.dump(report, f, default_flow_style=False, sort_keys=False)
        
        logger.info("report_saved", path=str(filepath))
        return filepath
