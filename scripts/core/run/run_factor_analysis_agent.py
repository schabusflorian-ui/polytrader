#!/usr/bin/env python3
"""
Factor Analysis Agent - Execute all 8 factor analysis tasks and generate YAML report.

This script implements the Factor Analysis Agent prompt by executing:
- Task 1: Calculate Factor IC for All Factors
- Task 2: Factor IC Decay Analysis
- Task 3: Factor IC by Market Category
- Task 4: Factor IC by Market Regime
- Task 5: Factor Interaction Analysis
- Task 6: Alpha vs Beta Decomposition
- Task 7: Factor Turnover Analysis
- Task 8: New Factor Discovery

Output: FACTOR_ANALYSIS_REPORT.yaml
"""

import sys
import asyncio
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, List, Optional

import yaml

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database
from polytrader.backtest.factor_ic_analyzer import (
    FactorICAnalyzer,
    FactorICReport,
    FactorDecayReport,
    CategoryICReport,
    RegimeICReport,
    FactorTurnoverReport,
)
from polytrader.backtest.factor_interaction_analyzer import FactorInteractionAnalyzer
from polytrader.backtest.alpha_decomposition import AlphaDecomposer
from polytrader.backtest.factor_discovery import FactorDiscovery

setup_logging()
logger = get_logger(__name__)


async def run_factor_analysis_agent(
    output_path: Optional[Path] = None,
    factors: Optional[List[str]] = None,
    min_markets: int = 50,
) -> Dict:
    """
    Execute all 8 factor analysis tasks.
    
    Args:
        output_path: Path to save YAML report (default: reports/backtesting/)
        factors: List of factors to analyze (default: all available)
        min_markets: Minimum markets required for analysis
    
    Returns:
        Dictionary with all analysis results
    """
    logger.info("factor_analysis_agent_started", min_markets=min_markets)
    
    db = get_database()
    async with db.async_session() as session:
        # Initialize analyzers
        ic_analyzer = FactorICAnalyzer(session)
        interaction_analyzer = FactorInteractionAnalyzer(session)
        alpha_decomposer = AlphaDecomposer(session)
        factor_discovery = FactorDiscovery(session)
        
        reference_date = datetime.now(timezone.utc)
        
        # Task 1: Calculate Factor IC for All Factors
        logger.info("task_1_started", task="Calculate Factor IC for All Factors")
        ic_report = await ic_analyzer.calculate_factor_ic(
            factors=factors,
            lookforward_period="to_resolution",
            min_markets=min_markets,
            reference_date=reference_date
        )
        logger.info("task_1_complete", significant_factors=len(ic_report.significant_factors))
        
        # Task 2: Factor IC Decay Analysis (for top factors)
        logger.info("task_2_started", task="Factor IC Decay Analysis")
        decay_reports = {}
        top_factors = [r.factor for r in ic_report.factor_rankings[:5]]  # Top 5 factors
        for factor in top_factors:
            try:
                decay_report = await ic_analyzer.calculate_decay_analysis(
                    factor=factor,
                    min_markets=min_markets,
                    reference_date=reference_date
                )
                decay_reports[factor] = decay_report
            except Exception as e:
                logger.error("decay_analysis_failed", factor=factor, error=str(e))
        logger.info("task_2_complete", factors_analyzed=len(decay_reports))
        
        # Task 3: Factor IC by Market Category (for top factors)
        logger.info("task_3_started", task="Factor IC by Market Category")
        category_reports = {}
        for factor in top_factors[:3]:  # Top 3 factors
            try:
                category_report = await ic_analyzer.calculate_category_ic(
                    factor=factor,
                    min_markets=20,
                    reference_date=reference_date
                )
                category_reports[factor] = category_report
            except Exception as e:
                logger.error("category_ic_failed", factor=factor, error=str(e))
        logger.info("task_3_complete", factors_analyzed=len(category_reports))
        
        # Task 4: Factor IC by Market Regime (for top factors)
        logger.info("task_4_started", task="Factor IC by Market Regime")
        regime_reports = {}
        for factor in top_factors[:3]:  # Top 3 factors
            try:
                regime_report = await ic_analyzer.calculate_regime_ic(
                    factor=factor,
                    min_markets=20,
                    reference_date=reference_date
                )
                regime_reports[factor] = regime_report
            except Exception as e:
                logger.error("regime_ic_failed", factor=factor, error=str(e))
        logger.info("task_4_complete", factors_analyzed=len(regime_reports))
        
        # Task 5: Factor Interaction Analysis
        logger.info("task_5_started", task="Factor Interaction Analysis")
        # Test interactions between top factors
        factor_pairs = []
        for i, factor_a in enumerate(top_factors[:5]):
            for factor_b in top_factors[i+1:5]:
                factor_pairs.append((factor_a, factor_b))
        
        interaction_report = await interaction_analyzer.analyze_interactions(
            factor_pairs=factor_pairs,
            min_markets=min_markets,
            reference_date=reference_date
        )
        logger.info("task_5_complete", significant_interactions=len(interaction_report.significant_interactions))
        
        # Task 6: Alpha vs Beta Decomposition
        # Note: This requires backtest results. For now, we'll skip if no backtests available
        logger.info("task_6_started", task="Alpha vs Beta Decomposition")
        alpha_report = None
        # This would require actual backtest results - placeholder for now
        logger.info("task_6_skipped", reason="Requires backtest results")
        
        # Task 7: Factor Turnover Analysis (for top factors)
        logger.info("task_7_started", task="Factor Turnover Analysis")
        turnover_results = {}
        for factor in top_factors[:3]:  # Top 3 factors
            try:
                turnover_result = await ic_analyzer.calculate_turnover(
                    factor=factor,
                    period="daily",
                    min_markets=min_markets,
                    reference_date=reference_date
                )
                turnover_results[factor] = turnover_result
            except Exception as e:
                logger.error("turnover_analysis_failed", factor=factor, error=str(e))
        logger.info("task_7_complete", factors_analyzed=len(turnover_results))
        
        # Task 8: New Factor Discovery
        # Note: This requires factor calculation functions - placeholder for now
        logger.info("task_8_started", task="New Factor Discovery")
        discovery_report = None
        logger.info("task_8_skipped", reason="Requires factor calculation functions")
        
        # Compile results
        results = {
            "report_date": reference_date.strftime("%Y-%m-%d"),
            "data_range": {
                "start": "N/A",  # Would need to query actual data range
                "end": reference_date.strftime("%Y-%m-%d"),
                "resolved_markets": ic_report.total_markets,
            },
            "task_1_factor_ic": _serialize_ic_report(ic_report),
            "task_2_decay_analysis": _serialize_decay_reports(decay_reports),
            "task_3_category_ic": _serialize_category_reports(category_reports),
            "task_4_regime_ic": _serialize_regime_reports(regime_reports),
            "task_5_interactions": _serialize_interaction_report(interaction_report),
            "task_6_alpha_decomposition": None,  # Placeholder
            "task_7_turnover": _serialize_turnover_results(turnover_results),
            "task_8_discovery": None,  # Placeholder
            "summary": _generate_summary(ic_report, decay_reports, category_reports),
        }
        
        # Save YAML report
        if output_path is None:
            output_dir = Path(__file__).parent.parent / "reports" / "backtesting"
            output_dir.mkdir(parents=True, exist_ok=True)
            output_path = output_dir / "FACTOR_ANALYSIS_REPORT.yaml"
        
        with open(output_path, "w") as f:
            yaml.dump(results, f, default_flow_style=False, sort_keys=False)
        
        logger.info("factor_analysis_agent_complete", output_path=str(output_path))
        
        return results


def _serialize_ic_report(report: FactorICReport) -> Dict:
    """Serialize FactorICReport to dict."""
    return {
        "report_date": report.report_date,
        "lookforward_period": report.lookforward_period,
        "total_markets": report.total_markets,
        "factor_rankings": [
            {
                "rank": i + 1,
                "factor": r.factor,
                "ic": r.ic,
                "ic_std": r.ic_std,
                "t_stat": r.t_stat,
                "p_value": r.p_value,
                "p_value_adjusted": r.p_value_adjusted,
                "significant": r.significant,
                "sample_size": r.sample_size,
            }
            for i, r in enumerate(report.factor_rankings)
        ],
        "significant_factors": report.significant_factors,
        "non_significant_factors": report.non_significant_factors,
    }


def _serialize_decay_reports(decay_reports: Dict[str, FactorDecayReport]) -> Dict:
    """Serialize decay reports to dict."""
    result = {}
    for factor, report in decay_reports.items():
        if report.factor_decay_curves:
            decay_result = list(report.factor_decay_curves.values())[0]
            decay_data = {
                "ic_by_horizon": decay_result.ic_by_horizon,
                "decay_rate_lambda": decay_result.decay_rate_lambda,
                "half_life_days": decay_result.half_life_days,
                "optimal_holding_period": decay_result.optimal_holding_period,
                "decay_status": decay_result.decay_status,
            }
            # Include diagnostics if available
            if decay_result.diagnostics:
                decay_data["diagnostics"] = {
                    "r_squared": decay_result.diagnostics.r_squared,
                    "ic_0": decay_result.diagnostics.ic_0,
                    "ic_0_ci_lower": decay_result.diagnostics.ic_0_ci_lower,
                    "ic_0_ci_upper": decay_result.diagnostics.ic_0_ci_upper,
                    "lambda_ci_lower": decay_result.diagnostics.lambda_ci_lower,
                    "lambda_ci_upper": decay_result.diagnostics.lambda_ci_upper,
                    "residual_std": decay_result.diagnostics.residual_std,
                    "fit_method": decay_result.diagnostics.fit_method,
                }
            result[factor] = decay_data
    return result


def _serialize_category_reports(category_reports: Dict[str, CategoryICReport]) -> Dict:
    """Serialize category reports to dict."""
    result = {}
    for factor, report in category_reports.items():
        result[factor] = {
            "overall_ic": report.overall_ic,
            "by_category": {
                cat: {
                    "ic": r.ic,
                    "sample_size": r.sample_size,
                    "significant": r.significant,
                }
                for cat, r in report.by_category.items()
            },
            "category_effect": report.category_effect,
            "best_category": report.best_category,
            "worst_category": report.worst_category,
        }
    return result


def _serialize_regime_reports(regime_reports: Dict[str, RegimeICReport]) -> Dict:
    """Serialize regime reports to dict."""
    result = {}
    for factor, report in regime_reports.items():
        result[factor] = {
            "overall_ic": report.overall_ic,
            "by_regime": {
                regime: {
                    "ic": r.ic,
                    "sample_size": r.sample_size,
                }
                for regime, r in report.by_regime.items()
            },
            "regime_stable": report.regime_stable,
        }
    return result


def _serialize_interaction_report(report) -> Dict:
    """Serialize interaction report to dict."""
    return {
        "significant_interactions": [
            {
                "factor_a": i.factor_a,
                "factor_b": i.factor_b,
                "interaction_type": i.interaction_type,
                "ic_a_alone": i.ic_a_alone,
                "ic_a_when_b_high": i.ic_a_when_b_high,
                "ic_a_when_b_low": i.ic_a_when_b_low,
                "interpretation": i.interpretation,
            }
            for i in report.significant_interactions
        ],
        "redundant_pairs": report.redundant_pairs,
    }


def _serialize_turnover_results(turnover_results: Dict) -> Dict:
    """Serialize turnover results to dict."""
    return {
        factor: {
            "rank_autocorrelation": r.rank_autocorrelation,
            "estimated_turnover": r.estimated_turnover,
            "gross_ic": r.gross_ic,
            "net_ic_after_costs": r.net_ic_after_costs,
        }
        for factor, r in turnover_results.items()
    }


def _generate_summary(ic_report, decay_reports, category_reports) -> Dict:
    """Generate summary statistics."""
    return {
        "total_factors_tested": len(ic_report.factor_rankings),
        "significant_factors": len(ic_report.significant_factors),
        "top_5_factors": [
            {
                "factor": r.factor,
                "ic": r.ic,
                "significance": "high" if r.significant else "low",
            }
            for r in ic_report.factor_rankings[:5]
        ],
        "decay_summary": {
            "healthy_factors": sum(
                1 for r in decay_reports.values()
                if r.factor_health_summary.get("healthy")
            ),
            "decaying_factors": sum(
                1 for r in decay_reports.values()
                if r.factor_health_summary.get("decaying")
            ),
            "dead_factors": sum(
                1 for r in decay_reports.values()
                if r.factor_health_summary.get("dead")
            ),
        },
    }


async def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Factor Analysis Agent")
    parser.add_argument(
        "--output",
        type=Path,
        help="Output path for YAML report",
    )
    parser.add_argument(
        "--min-markets",
        type=int,
        default=50,
        help="Minimum markets required (default: 50)",
    )
    parser.add_argument(
        "--factors",
        nargs="+",
        help="Specific factors to analyze (default: all)",
    )
    
    args = parser.parse_args()
    
    try:
        results = await run_factor_analysis_agent(
            output_path=args.output,
            factors=args.factors,
            min_markets=args.min_markets,
        )
        print(f"\n✅ Factor Analysis Complete!")
        print(f"📊 Report saved to: {args.output or 'reports/backtesting/FACTOR_ANALYSIS_REPORT.yaml'}")
        print(f"📈 Significant factors: {results['summary']['significant_factors']}")
    except Exception as e:
        logger.error("factor_analysis_agent_failed", error=str(e), exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
