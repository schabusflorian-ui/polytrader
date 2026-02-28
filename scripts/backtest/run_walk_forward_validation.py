#!/usr/bin/env python3
"""
Walk-Forward Validation Runner.

Runs walk-forward validation on top strategies to assess out-of-sample performance
and detect overfitting.

Usage:
    python scripts/backtest/run_walk_forward_validation.py [--strategies strategy1,strategy2] [--days 14]
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from polytrader.backtest.engine import BacktestConfig
from polytrader.backtest.walk_forward import WalkForwardAnalyzer, WalkForwardResult
from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

setup_logging()
logger = get_logger(__name__)


@dataclass
class StrategyValidationResult:
    """Results from validating a single strategy."""
    strategy_name: str
    total_windows: int
    avg_train_return_pct: float
    avg_test_return_pct: float
    avg_train_sharpe: float
    avg_test_sharpe: float
    overfitting_score: float
    consistency_score: float
    overfitting_detected: bool
    overfitting_severity: str
    recommendation: str


@dataclass
class ValidationReport:
    """Complete walk-forward validation report."""
    report_date: str
    start_date: str
    end_date: str
    train_period_days: int
    test_period_days: int
    strategies_tested: int
    strategies_passed: int
    results: list[StrategyValidationResult]
    ranking: list[dict]


# Top strategies to validate - selected based on agent coverage and strategy type diversity
DEFAULT_STRATEGIES = [
    # Agent 02 - Sentiment
    "sentiment_mean_reversion_enhanced",
    "contrarian_enhanced",
    # Agent 03 - Arbitrage
    "statistical_arbitrage",
    "correlation_arbitrage",
    # Agent 04 - Information Edge
    "whale_following_enhanced",
    "information_asymmetry",
    # Agent 05 - Timing
    "time_decay_strategy",
    "optimal_timing_strategy",
    # Agent 06 - Market Making
    "spread_capture_strategy",
    # Agent 07 - Efficiency
    "market_efficiency_strategy",
    # Agent 08 - Tail Risk
    "tail_risk_optionality",
    "tail_risk_financed",
    # Agent 09 - Systematic
    "systematic_risk_parity",
    "thorp_quantitative",
    # Agent 10 - Technical
    "technical_pattern_recognition",
]


def run_strategy_validation(
    strategy_name: str,
    start_date: datetime,
    end_date: datetime,
    train_period: timedelta,
    test_period: timedelta,
    initial_capital: Decimal,
) -> Optional[StrategyValidationResult]:
    """Run walk-forward validation for a single strategy.
    
    Args:
        strategy_name: Name of strategy to validate.
        start_date: Validation start date.
        end_date: Validation end date.
        train_period: Training period duration.
        test_period: Test period duration.
        initial_capital: Initial capital for backtests.
        
    Returns:
        StrategyValidationResult or None if validation failed.
    """
    registry = get_default_registry()
    
    try:
        strategy = registry.create_instance(strategy_name)
    except Exception as e:
        logger.warning(
            "strategy_not_found",
            strategy=strategy_name,
            error=str(e),
        )
        return None
    
    print(f"\n  Validating: {strategy_name}")
    print(f"    Train: {train_period.days}d, Test: {test_period.days}d")
    
    try:
        config = BacktestConfig()
        analyzer = WalkForwardAnalyzer(config=config)
        
        result = analyzer.run_walk_forward(
            strategies=[strategy],
            start_date=start_date,
            end_date=end_date,
            train_period=train_period,
            test_period=test_period,
            initial_capital=initial_capital,
        )
        
        # Analyze overfitting
        analysis = analyzer.analyze_overfitting(result)
        
        # Determine recommendation
        if analysis["overfitting_detected"]:
            if analysis["severity"] == "high":
                recommendation = "REJECT - High overfitting detected"
            else:
                recommendation = "CAUTION - Moderate overfitting"
        elif result.consistency_score < 0.4:
            recommendation = "CAUTION - Low consistency"
        elif result.avg_test_sharpe < 0.5:
            recommendation = "WEAK - Low test Sharpe ratio"
        elif result.avg_test_sharpe >= 1.0 and result.consistency_score >= 0.6:
            recommendation = "STRONG - Good OOS performance"
        else:
            recommendation = "ACCEPTABLE - Pass validation"
        
        return StrategyValidationResult(
            strategy_name=strategy_name,
            total_windows=len(result.windows),
            avg_train_return_pct=float(result.avg_train_return) * 100,
            avg_test_return_pct=float(result.avg_test_return) * 100,
            avg_train_sharpe=result.avg_train_sharpe,
            avg_test_sharpe=result.avg_test_sharpe,
            overfitting_score=analysis["overfitting_score"],
            consistency_score=result.consistency_score,
            overfitting_detected=analysis["overfitting_detected"],
            overfitting_severity=analysis["severity"],
            recommendation=recommendation,
        )
        
    except Exception as e:
        logger.warning(
            "validation_failed",
            strategy=strategy_name,
            error=str(e),
        )
        print(f"    ERROR: {e}")
        return None


def run_validation_campaign(
    strategies: list[str],
    days: int = 14,
    train_days: int = 5,
    test_days: int = 2,
    initial_capital: float = 10000,
    output_path: Optional[str] = None,
) -> ValidationReport:
    """Run walk-forward validation on multiple strategies.
    
    Args:
        strategies: List of strategy names to validate.
        days: Total number of days for validation period.
        train_days: Training period in days.
        test_days: Test period in days.
        initial_capital: Initial capital.
        output_path: Optional path to save JSON report.
        
    Returns:
        ValidationReport with all results.
    """
    # Calculate date range - use recent data
    end_date = datetime(2026, 1, 29)  # Latest data
    start_date = end_date - timedelta(days=days)
    
    print("\n" + "=" * 80)
    print("WALK-FORWARD VALIDATION CAMPAIGN")
    print("=" * 80)
    print(f"\nPeriod: {start_date.date()} to {end_date.date()} ({days} days)")
    print(f"Windows: {train_days}d train / {test_days}d test")
    print(f"Strategies: {len(strategies)}")
    print(f"Initial Capital: ${initial_capital:,.0f}")
    
    results = []
    
    for strategy_name in strategies:
        result = run_strategy_validation(
            strategy_name=strategy_name,
            start_date=start_date,
            end_date=end_date,
            train_period=timedelta(days=train_days),
            test_period=timedelta(days=test_days),
            initial_capital=Decimal(str(initial_capital)),
        )
        
        if result:
            results.append(result)
            # Print summary
            status = "✓" if not result.overfitting_detected else "⚠"
            print(f"    {status} OOS Sharpe: {result.avg_test_sharpe:.2f}, "
                  f"Consistency: {result.consistency_score:.1%}, "
                  f"Overfit: {result.overfitting_score:.2f}")
    
    # Rank strategies by test Sharpe (primary) and consistency (secondary)
    ranked = sorted(
        results,
        key=lambda r: (r.avg_test_sharpe * r.consistency_score, -r.overfitting_score),
        reverse=True,
    )
    
    ranking = [
        {
            "rank": i + 1,
            "strategy": r.strategy_name,
            "test_sharpe": round(r.avg_test_sharpe, 2),
            "consistency": round(r.consistency_score, 2),
            "recommendation": r.recommendation,
        }
        for i, r in enumerate(ranked)
    ]
    
    passed_count = sum(
        1 for r in results
        if not r.overfitting_detected and r.consistency_score >= 0.4
    )
    
    report = ValidationReport(
        report_date=datetime.now(timezone.utc).isoformat(),
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
        train_period_days=train_days,
        test_period_days=test_days,
        strategies_tested=len(results),
        strategies_passed=passed_count,
        results=[asdict(r) for r in results],
        ranking=ranking,
    )
    
    # Print summary
    print("\n" + "=" * 80)
    print("VALIDATION RESULTS")
    print("=" * 80)
    print(f"\nStrategies Tested: {report.strategies_tested}")
    print(f"Strategies Passed: {report.strategies_passed} ({100*passed_count/max(len(results), 1):.0f}%)")
    
    print("\n📊 RANKING (by OOS Performance)")
    print("-" * 80)
    print(f"{'Rank':<5} {'Strategy':<35} {'Sharpe':>8} {'Consist':>8} {'Status'}")
    print("-" * 80)
    
    for item in ranking[:10]:
        status_icon = "✓" if "STRONG" in item["recommendation"] or "ACCEPTABLE" in item["recommendation"] else "⚠"
        print(f"{item['rank']:<5} {item['strategy']:<35} {item['test_sharpe']:>8.2f} "
              f"{item['consistency']:>8.1%} {status_icon}")
    
    print("\n💡 RECOMMENDATIONS")
    print("-" * 40)
    
    strong = [r for r in ranked if "STRONG" in r.recommendation]
    acceptable = [r for r in ranked if "ACCEPTABLE" in r.recommendation]
    caution = [r for r in ranked if "CAUTION" in r.recommendation]
    reject = [r for r in ranked if "REJECT" in r.recommendation]
    
    if strong:
        print(f"  STRONG ({len(strong)}): {', '.join(r.strategy_name for r in strong[:3])}")
    if acceptable:
        print(f"  ACCEPTABLE ({len(acceptable)}): {', '.join(r.strategy_name for r in acceptable[:3])}")
    if caution:
        print(f"  CAUTION ({len(caution)}): {', '.join(r.strategy_name for r in caution[:3])}")
    if reject:
        print(f"  REJECT ({len(reject)}): {', '.join(r.strategy_name for r in reject[:3])}")
    
    print("\n" + "=" * 80)
    
    # Save report
    if output_path:
        with open(output_path, 'w') as f:
            json.dump(asdict(report), f, indent=2, default=str)
        print(f"\nReport saved to: {output_path}")
    
    return report


def main():
    parser = argparse.ArgumentParser(
        description="Run walk-forward validation on trading strategies",
    )
    parser.add_argument(
        "--strategies",
        type=str,
        help="Comma-separated list of strategy names (default: top 15 strategies)",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=14,
        help="Total days for validation period (default: 14)",
    )
    parser.add_argument(
        "--train-days",
        type=int,
        default=5,
        help="Training period in days (default: 5)",
    )
    parser.add_argument(
        "--test-days",
        type=int,
        default=2,
        help="Test period in days (default: 2)",
    )
    parser.add_argument(
        "--capital",
        type=float,
        default=10000,
        help="Initial capital (default: 10000)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="reports/walk_forward_validation.json",
        help="Output JSON file path",
    )
    
    args = parser.parse_args()
    
    # Parse strategies
    if args.strategies:
        strategies = [s.strip() for s in args.strategies.split(",")]
    else:
        strategies = DEFAULT_STRATEGIES
    
    # Run validation
    run_validation_campaign(
        strategies=strategies,
        days=args.days,
        train_days=args.train_days,
        test_days=args.test_days,
        initial_capital=args.capital,
        output_path=args.output,
    )


if __name__ == "__main__":
    main()
