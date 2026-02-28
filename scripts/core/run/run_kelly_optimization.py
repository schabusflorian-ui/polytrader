#!/usr/bin/env python3
"""
Kelly Optimization Agent - Main Script

Runs comprehensive Kelly Criterion optimization through backtesting,
calibration validation, and parameter tuning.

Usage:
    python scripts/run_kelly_optimization.py --task all
    python scripts/run_kelly_optimization.py --task base_fraction
    python scripts/run_kelly_optimization.py --task calibration
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.backtest.edge_estimation_accuracy import EdgeEstimationAccuracyTracker
from polytrader.backtest.historical_bet_loader import HistoricalBetLoader
from polytrader.backtest.kelly_optimizer import KellyBacktestOptimizer
from polytrader.backtest.kelly_report_generator import KellyReportGenerator
from polytrader.backtest.probability_calibration_validator import ProbabilityCalibrationValidator
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategy_registry import StrategyRegistry

logger = get_logger(__name__)


def main():
    """Main entry point for Kelly optimization agent."""
    parser = argparse.ArgumentParser(
        description="Kelly Optimization Agent - Optimize Kelly Criterion parameters"
    )
    parser.add_argument(
        "--task",
        type=str,
        default="all",
        choices=["all", "base_fraction", "calibration_alpha", "calibration", "edge_accuracy", "regime_kelly", "correlation"],
        help="Task to run (default: all)",
    )
    parser.add_argument(
        "--start-date",
        type=str,
        default=None,
        help="Start date (YYYY-MM-DD). Default: 90 days ago",
    )
    parser.add_argument(
        "--end-date",
        type=str,
        default=None,
        help="End date (YYYY-MM-DD). Default: today",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="reports/kelly_optimization",
        help="Output directory for reports (default: reports/kelly_optimization)",
    )
    parser.add_argument(
        "--initial-capital",
        type=float,
        default=10000.0,
        help="Initial capital for backtesting (default: 10000)",
    )
    
    args = parser.parse_args()
    
    # Parse dates
    end_date = datetime.now(timezone.utc)
    if args.end_date:
        end_date = datetime.fromisoformat(args.end_date)
    
    start_date = end_date - timedelta(days=90)
    if args.start_date:
        start_date = datetime.fromisoformat(args.start_date)
    
    logger.info(
        "kelly_optimization_started",
        task=args.task,
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
    )
    
    # Initialize components
    database = get_database()
    bet_loader = HistoricalBetLoader(database)
    optimizer = KellyBacktestOptimizer()
    calibration_validator = ProbabilityCalibrationValidator()
    edge_tracker = EdgeEstimationAccuracyTracker()
    report_generator = KellyReportGenerator(output_dir=args.output_dir)
    
    # Get data range
    resolved_markets = bet_loader.get_resolved_markets_count(start_date, end_date)
    total_trades = bet_loader.get_total_trades_count(start_date, end_date)
    
    data_range = {
        "start": start_date.isoformat(),
        "end": end_date.isoformat(),
        "resolved_markets": resolved_markets,
        "total_trades": total_trades,
    }
    
    logger.info(
        "data_range_loaded",
        resolved_markets=resolved_markets,
        total_trades=total_trades,
    )
    
    # Load strategies
    strategy_registry = StrategyRegistry()
    strategies = list(strategy_registry.get_all_strategies().values())
    
    if not strategies:
        logger.error("no_strategies_found")
        return 1
    
    logger.info("strategies_loaded", count=len(strategies))
    
    # Initialize results
    task_1_result = None
    task_2_result = None
    task_3_result = None
    task_4_result = None
    task_5_result = None
    task_6_result = None
    
    # Run tasks
    if args.task in ["all", "base_fraction"]:
        logger.info("running_task_1_base_fraction")
        try:
            base_fractions = [0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5]
            task_1_result = optimizer.optimize_base_fraction(
                strategies=strategies,
                base_fractions=base_fractions,
                start_date=start_date,
                end_date=end_date,
                initial_capital=Decimal(str(args.initial_capital)),
                use_walk_forward=True,
            )
            logger.info(
                "task_1_complete",
                optimal_fraction=task_1_result.optimal_base_fraction,
                geometric_mean=task_1_result.geometric_mean_return,
            )
        except Exception as e:
            logger.error("task_1_failed", error=str(e), exc_info=True)
    
    if args.task in ["all", "calibration_alpha"]:
        logger.info("running_task_2_calibration_alpha")
        try:
            # Load historical bets for calibration
            historical_bets = bet_loader.load_bets(
                start_date=start_date,
                end_date=end_date,
            )
            
            calibration_alphas = [0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9]
            task_2_result = optimizer.optimize_calibration_alpha(
                strategies=strategies,
                calibration_alphas=calibration_alphas,
                start_date=start_date,
                end_date=end_date,
                initial_capital=Decimal(str(args.initial_capital)),
                historical_bets=historical_bets,
            )
            logger.info(
                "task_2_complete",
                optimal_alpha=task_2_result.optimal_alpha,
                brier_score=task_2_result.brier_score,
            )
        except Exception as e:
            logger.error("task_2_failed", error=str(e), exc_info=True)
    
    if args.task in ["all", "calibration"]:
        logger.info("running_task_3_calibration_validation")
        try:
            # Load historical bets
            historical_bets = bet_loader.load_bets(
                start_date=start_date,
                end_date=end_date,
            )
            
            if historical_bets:
                # Convert to TradeOutcome format for validator
                from polytrader.analytics.ic_calculator import TradeOutcome
                trade_outcomes = []
                for bet in historical_bets:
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
                    # Add predicted probability if available
                    if bet.estimated_probability is not None:
                        outcome.predicted_probability = bet.estimated_probability
                    trade_outcomes.append(outcome)
                
                task_3_result = calibration_validator.validate_calibration(trade_outcomes)
                logger.info(
                    "task_3_complete",
                    brier_score=task_3_result.overall_brier_score,
                    calibration_error=task_3_result.calibration_error,
                )
            else:
                logger.warning("no_historical_bets_for_calibration")
        except Exception as e:
            logger.error("task_3_failed", error=str(e), exc_info=True)
    
    if args.task in ["all", "edge_accuracy"]:
        logger.info("running_task_4_edge_accuracy")
        try:
            # Load historical bets
            historical_bets = bet_loader.load_bets(
                start_date=start_date,
                end_date=end_date,
            )
            
            if historical_bets:
                # Convert to TradeOutcome format
                from polytrader.analytics.ic_calculator import TradeOutcome
                trade_outcomes = []
                for bet in historical_bets:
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
                    # Add estimated edge if available
                    if bet.estimated_edge is not None:
                        outcome.estimated_edge = bet.estimated_edge
                    if bet.category:
                        outcome.category = bet.category
                    if bet.liquidity_tier:
                        outcome.liquidity_tier = bet.liquidity_tier
                    if bet.time_to_resolution_hours:
                        outcome.time_to_resolution_hours = bet.time_to_resolution_hours
                    trade_outcomes.append(outcome)
                
                task_4_result = edge_tracker.track_edge_accuracy(trade_outcomes)
                logger.info(
                    "task_4_complete",
                    mean_error=task_4_result.overall.mean_error,
                    bias=task_4_result.overall.bias,
                )
            else:
                logger.warning("no_historical_bets_for_edge_accuracy")
        except Exception as e:
            logger.error("task_4_failed", error=str(e), exc_info=True)
    
    if args.task in ["all", "regime_kelly"]:
        logger.info("running_task_5_regime_kelly")
        try:
            task_5_result = optimizer.optimize_regime_kelly(
                strategies=strategies,
                start_date=start_date,
                end_date=end_date,
                initial_capital=Decimal(str(args.initial_capital)),
            )
            logger.info("task_5_complete")
        except Exception as e:
            logger.error("task_5_failed", error=str(e), exc_info=True)
    
    if args.task in ["all", "correlation"]:
        logger.info("running_task_6_correlation")
        try:
            task_6_result = optimizer.analyze_correlation_impact(
                strategies=strategies,
                start_date=start_date,
                end_date=end_date,
                initial_capital=Decimal(str(args.initial_capital)),
            )
            logger.info("task_6_complete")
        except Exception as e:
            logger.error("task_6_failed", error=str(e), exc_info=True)
    
    # Generate report
    logger.info("generating_report")
    try:
        report_path = report_generator.generate_report(
            report_date=datetime.now(timezone.utc),
            data_range=data_range,
            task_1_base_fraction=task_1_result,
            task_2_calibration_alpha=task_2_result,
            task_3_calibration=task_3_result,
            task_4_edge_accuracy=task_4_result,
            task_5_regime_kelly=task_5_result,
            task_6_correlation=task_6_result,
        )
        
        logger.info("kelly_optimization_complete", report_path=report_path)
        print(f"\n✅ Kelly optimization complete!")
        print(f"📄 Report saved to: {report_path}")
        
        # Print critical issues if any
        if task_3_result or task_4_result or task_1_result:
            critical_issues = report_generator._flag_critical_issues(
                task_3_result, task_4_result, task_1_result
            )
            if critical_issues and len(critical_issues) > 1:  # More than just "No issues"
                print("\n⚠️  CRITICAL ISSUES DETECTED:")
                for issue in critical_issues:
                    if "No critical issues" not in issue:
                        print(f"  - {issue}")
        
        return 0
    except Exception as e:
        logger.error("report_generation_failed", error=str(e), exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
