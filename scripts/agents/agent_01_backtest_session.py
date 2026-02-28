#!/usr/bin/env python3
"""
Agent 01 Backtesting Session Script.

Main entry point for Agent 01 backtesting sessions following the workflow:
1. Load Prior Learnings → 2. Define Objectives → 3. Execute Backtests → 
4. Document Findings → 5. Update Changelog → 6. Update Knowledge Base → 7. Report Summary
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

from polytrader.agents.agent_01.baseline_assessment import run_baseline_assessment
from polytrader.agents.agent_01.category_analysis import run_category_analysis
from polytrader.agents.agent_01.database_recorder import DatabaseRecorder
from polytrader.agents.agent_01.execution_analysis import run_execution_analysis
from polytrader.agents.agent_01.learning_manager import LearningManager
from polytrader.agents.agent_01.parameter_optimization import run_parameter_optimization, get_parameter_spaces
from polytrader.agents.agent_01.regime_analysis import run_regime_analysis
from polytrader.agents.agent_01.report_generator import ReportGenerator
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.clear_win_detection import ClearWinDetection
from polytrader.signals.polymarket.strategies.mean_reversion_value_strategy import MeanReversionValueStrategy
from polytrader.signals.polymarket.strategies.momentum_value_strategy import MomentumValueStrategy
from polytrader.signals.polymarket.strategies.time_decay_value_strategy import TimeDecayValueStrategy
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection

logger = get_logger(__name__)


def load_strategies() -> list:
    """Load all Agent 01 strategies with default parameters.
    
    Returns:
        List of strategy instances.
    """
    strategies = [
        ValueBasedMarketSelection(),
        MeanReversionValueStrategy(),
        MomentumValueStrategy(),
        TimeDecayValueStrategy(),
        ClearWinDetection(),
    ]
    
    logger.info("strategies_loaded", count=len(strategies))
    return strategies


def load_prior_learnings(learning_manager: LearningManager) -> dict[str, Any]:
    """Step 1: Load prior learnings.
    
    Args:
        learning_manager: LearningManager instance.
        
    Returns:
        Dictionary of prior learnings.
    """
    logger.info("loading_prior_learnings")
    learnings = learning_manager.load_learnings()
    
    logger.info(
        "prior_learnings_loaded",
        strategy_learnings=len(learnings.get("strategy_learnings", [])),
        edge_discoveries=len(learnings.get("edge_discoveries", [])),
        failed_hypotheses=len(learnings.get("failed_hypotheses", [])),
        parameter_insights=len(learnings.get("parameter_insights", [])),
        regime_learnings=len(learnings.get("regime_learnings", [])),
    )
    
    return learnings


def define_session_objectives(
    objectives_file: Optional[Path] = None,
) -> dict[str, Any]:
    """Step 2: Define session objectives.
    
    Args:
        objectives_file: Optional path to objectives YAML file.
        
    Returns:
        Objectives dictionary.
    """
    if objectives_file and objectives_file.exists():
        import yaml
        with open(objectives_file, "r") as f:
            return yaml.safe_load(f)
    
    # Default objectives
    return {
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "goals": [
            "Validate baseline performance on latest resolved markets",
            "Test strategies with default parameters",
        ],
        "prior_learnings_to_validate": [],
        "new_hypotheses_to_test": [],
    }


def run_backtest_tasks(
    tasks: list[str],
    strategies: list,
    start_date: datetime,
    end_date: datetime,
    database_recorder: Optional[DatabaseRecorder] = None,
) -> dict[str, Any]:
    """Step 3: Execute backtesting tasks.
    
    Args:
        tasks: List of task names to run.
        strategies: List of strategy instances.
        start_date: Backtest start date.
        end_date: Backtest end date.
        database_recorder: Optional DatabaseRecorder instance.
        
    Returns:
        Dictionary of task results.
    """
    results = {}
    
    if "baseline" in tasks:
        logger.info("running_baseline_assessment")
        baseline_results = run_baseline_assessment(
            strategies=strategies,
            start_date=start_date,
            end_date=end_date,
        )
        results["baseline"] = baseline_results
        
        # Save to database if recorder provided
        if database_recorder:
            _save_baseline_to_database(baseline_results, database_recorder, start_date, end_date)
    
    if "optimization" in tasks:
        logger.info("running_parameter_optimization")
        optimization_results = {}
        parameter_spaces = get_parameter_spaces()
        
        for strategy in strategies:
            strategy_name = strategy.name
            if strategy_name not in parameter_spaces:
                logger.warning("no_parameter_space", strategy=strategy_name)
                continue
            
            try:
                opt_result = run_parameter_optimization(
                    strategy_class=type(strategy),
                    parameter_space=parameter_spaces[strategy_name],
                    start_date=start_date,
                    end_date=end_date,
                )
                optimization_results[strategy_name] = opt_result
            except Exception as e:
                logger.error("optimization_failed", strategy=strategy_name, error=str(e))
        
        results["optimization"] = optimization_results
    
    if "category" in tasks:
        logger.info("running_category_analysis")
        category_results = run_category_analysis(
            strategies=strategies,
            start_date=start_date,
            end_date=end_date,
        )
        results["category"] = category_results
    
    if "regime" in tasks:
        logger.info("running_regime_analysis")
        regime_results = run_regime_analysis(
            strategies=strategies,
            start_date=start_date,
            end_date=end_date,
        )
        results["regime"] = regime_results
    
    if "execution" in tasks:
        logger.info("running_execution_analysis")
        execution_results = run_execution_analysis(
            strategies=strategies,
            start_date=start_date,
            end_date=end_date,
        )
        results["execution"] = execution_results
    
    return results


def _save_baseline_to_database(
    baseline_results: dict[str, Any],
    database_recorder: DatabaseRecorder,
    start_date: datetime,
    end_date: datetime,
) -> None:
    """Save baseline results to database.
    
    Args:
        baseline_results: Baseline assessment results.
        database_recorder: DatabaseRecorder instance.
        start_date: Start date.
        end_date: End date.
    """
    baseline_perf = baseline_results.get("baseline_performance", {})
    
    for strategy_name, data in baseline_perf.items():
        if "error" in data:
            continue
        
        try:
            database_recorder.save_backtest_result(
                strategy_name=strategy_name,
                start_date=start_date,
                end_date=end_date,
                metrics={
                    "initial_capital": 10000,
                    "final_equity": 10000 * (1 + data.get("total_return", 0) / 100),
                    "total_return_pct": data.get("total_return", 0),
                    "sharpe_ratio": data.get("sharpe_ratio", 0),
                    "sortino_ratio": data.get("sortino_ratio"),
                    "max_drawdown_pct": data.get("max_drawdown", 0),
                    "win_rate": data.get("win_rate", 0) / 100,
                    "profit_factor": data.get("profit_factor"),
                    "total_trades": data.get("num_trades", 0),
                    "avg_trade_duration_hours": data.get("avg_trade_duration_days", 0) * 24 if data.get("avg_trade_duration_days") else None,
                    "avg_edge_per_trade": data.get("avg_edge_per_trade"),
                    "resolved_markets_count": data.get("sample_size", 0),
                },
                parameters={},  # Default parameters
                validation={
                    "method": "walk_forward",
                    "train_sharpe": None,  # TODO: Extract from walk_forward results
                    "test_sharpe": data.get("sharpe_ratio"),
                    "overfitting_score": data.get("walk_forward", {}).get("overfitting_score"),
                },
                notes="Baseline assessment with default parameters",
            )
        except Exception as e:
            logger.error(
                "failed_to_save_baseline",
                strategy=strategy_name,
                error=str(e),
            )


def document_findings(
    results: dict[str, Any],
    learning_manager: LearningManager,
    objectives: dict[str, Any],
) -> None:
    """Step 4: Document findings.
    
    Args:
        results: Task results dictionary.
        learning_manager: LearningManager instance.
        objectives: Session objectives.
    """
    logger.info("documenting_findings")
    
    # Extract learnings from baseline results
    if "baseline" in results:
        baseline_results = results["baseline"]
        baseline_perf = baseline_results.get("baseline_performance", {})
        
        for strategy_name, data in baseline_perf.items():
            if "error" in data:
                continue
            
            sharpe = data.get("sharpe_ratio", 0)
            return_pct = data.get("total_return", 0)
            
            # Record strategy learning
            learning_manager.record_strategy_learning(
                strategy=strategy_name,
                finding=f"Baseline Sharpe: {sharpe:.2f}, Return: {return_pct:.2f}%",
                evidence={
                    "sharpe_ratio": sharpe,
                    "total_return_pct": return_pct,
                    "max_drawdown_pct": data.get("max_drawdown", 0),
                    "win_rate": data.get("win_rate", 0),
                    "num_trades": data.get("num_trades", 0),
                    "sample_size": data.get("sample_size", 0),
                },
                confidence="high" if data.get("sample_size", 0) >= 200 else "medium",
            )


def update_changelog(
    learning_manager: LearningManager,
    objectives: dict[str, Any],
    results: dict[str, Any],
) -> None:
    """Step 5: Update changelog.
    
    Args:
        learning_manager: LearningManager instance.
        objectives: Session objectives.
        results: Task results.
    """
    logger.info("updating_changelog")
    
    session_date = objectives.get("date", datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    
    # Extract backtests run
    backtests_run = []
    if "baseline" in results:
        backtests_run.append("Baseline assessment for all strategies")
    
    # Extract key findings
    key_findings = []
    if "baseline" in results:
        baseline_results = results["baseline"]
        strategy_ranking = baseline_results.get("strategy_ranking", [])
        if strategy_ranking:
            best = strategy_ranking[0]
            key_findings.append(
                f"Best strategy: {best['strategy']} (Sharpe: {best['sharpe']:.2f})"
            )
    
    learning_manager.update_changelog(
        session_date=session_date,
        objectives=objectives.get("goals", []),
        backtests_run=backtests_run,
        key_findings=key_findings,
    )


def update_knowledge_base(
    learning_manager: LearningManager,
    results: dict[str, Any],
) -> None:
    """Step 6: Update knowledge base (only proven insights).
    
    Args:
        learning_manager: LearningManager instance.
        results: Task results.
    """
    logger.info("updating_knowledge_base")
    
    # Only update with high-confidence findings
    # For now, skip if results are preliminary
    if "baseline" in results:
        baseline_results = results["baseline"]
        baseline_perf = baseline_results.get("baseline_performance", {})
        
        # Check if we have reliable results
        has_reliable = any(
            not data.get("is_preliminary", True)
            for data in baseline_perf.values()
            if "error" not in data
        )
        
        if has_reliable:
            # Extract recommended parameters (if any)
            recommended_parameters = {}
            for strategy_name, data in baseline_perf.items():
                if "error" not in data and not data.get("is_preliminary", True):
                    # Use default parameters for now
                    recommended_parameters[strategy_name] = {}
            
            if recommended_parameters:
                learning_manager.update_knowledge_base(
                    recommended_parameters=recommended_parameters,
                )


def generate_summary_report(
    report_generator: ReportGenerator,
    results: dict[str, Any],
    start_date: datetime,
    end_date: datetime,
) -> Path:
    """Step 7: Generate summary report.
    
    Args:
        report_generator: ReportGenerator instance.
        results: Task results.
        start_date: Start date.
        end_date: End date.
        
    Returns:
        Path to saved report.
    """
    logger.info("generating_summary_report")
    
    report_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    
    baseline_results = results.get("baseline")
    
    report = report_generator.generate_backtest_report(
        report_date=report_date,
        data_range={
            "start": start_date.isoformat(),
            "end": end_date.isoformat(),
        },
        baseline_results=results.get("baseline"),
        optimization_results=results.get("optimization"),
        category_results=results.get("category"),
        regime_results=results.get("regime"),
        execution_results=results.get("execution"),
    )
    
    filepath = report_generator.save_report(report)
    logger.info("summary_report_generated", path=str(filepath))
    
    return filepath


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Agent 01 Backtesting Session")
    parser.add_argument(
        "--objectives",
        type=Path,
        help="Path to objectives YAML file",
    )
    parser.add_argument(
        "--tasks",
        type=str,
        default="baseline",
        help="Comma-separated list of tasks to run (baseline,optimization,category,regime,execution,stress,signal_decay)",
    )
    parser.add_argument(
        "--start-date",
        type=str,
        help="Backtest start date (YYYY-MM-DD). Defaults to 6 months ago.",
    )
    parser.add_argument(
        "--end-date",
        type=str,
        help="Backtest end date (YYYY-MM-DD). Defaults to today.",
    )
    parser.add_argument(
        "--save-to-db",
        action="store_true",
        help="Save results to database",
    )
    parser.add_argument(
        "--generate-report",
        action="store_true",
        default=True,
        help="Generate YAML report (default: True)",
    )
    
    args = parser.parse_args()
    
    # Parse dates
    if args.end_date:
        end_date = datetime.fromisoformat(args.end_date)
    else:
        end_date = datetime.now(timezone.utc)
    
    if args.start_date:
        start_date = datetime.fromisoformat(args.start_date)
    else:
        # Default to 6 months ago
        start_date = end_date - timedelta(days=180)
    
    # Parse tasks
    tasks = [t.strip() for t in args.tasks.split(",")]
    
    logger.info(
        "session_started",
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
        tasks=tasks,
    )
    
    # Initialize components
    learning_manager = LearningManager()
    report_generator = ReportGenerator()
    database_recorder = DatabaseRecorder() if args.save_to_db else None
    
    try:
        # Step 1: Load Prior Learnings
        prior_learnings = load_prior_learnings(learning_manager)
        
        # Step 2: Define Session Objectives
        objectives = define_session_objectives(args.objectives)
        logger.info("session_objectives", **objectives)
        
        # Load strategies
        strategies = load_strategies()
        
        # Step 3: Execute Backtests
        results = run_backtest_tasks(
            tasks=tasks,
            strategies=strategies,
            start_date=start_date,
            end_date=end_date,
            database_recorder=database_recorder,
        )
        
        # Step 4: Document Findings
        document_findings(results, learning_manager, objectives)
        
        # Step 5: Update Changelog
        update_changelog(learning_manager, objectives, results)
        
        # Step 6: Update Knowledge Base
        update_knowledge_base(learning_manager, results)
        
        # Step 7: Generate Summary Report
        if args.generate_report:
            report_path = generate_summary_report(
                report_generator,
                results,
                start_date,
                end_date,
            )
            print(f"\n✅ Report saved to: {report_path}")
        
        print("\n✅ Backtesting session completed successfully!")
        
    except Exception as e:
        logger.error("session_failed", error=str(e), exc_info=True)
        raise
    finally:
        if database_recorder:
            database_recorder.close()


if __name__ == "__main__":
    main()
