#!/usr/bin/env python3
"""
Agent Tournament - Bundle-Level Strategy Competition.

Runs tournaments at the AGENT BUNDLE level (not individual strategies).
Each bundle (agent_01, agent_02, etc.) contains multiple strategies, and
performance is aggregated across all strategies in the bundle.

Key differences from strategy_tournament.py:
- Competes agent bundles (agent_01, agent_02, etc.), not individual strategies
- Aggregates performance across all strategies within each bundle
- Ranks bundles for capital allocation
- Integrates with Claude AI for post-tournament analysis

Usage:
    # Test mode - 2 bundles, 1 day
    python scripts/backtest/agent_tournament.py --test

    # Quick tournament - all bundles, 3 days
    python scripts/backtest/agent_tournament.py --quick

    # Full tournament - all bundles, 7 days
    python scripts/backtest/agent_tournament.py

    # Specific bundles only
    python scripts/backtest/agent_tournament.py --bundles agent_01,agent_06,agent_15
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


# Agent bundle definitions
# Maps bundle_name -> (specialization, strategy_names)
AGENT_BUNDLES = {
    "agent_01": (
        "value-based",
        [
            "value_based_market_selection",
            "clear_win_detection",
            "mean_reversion_value",
            "momentum_value",
            "time_decay_value",
        ],
    ),
    "agent_02": (
        "sentiment",
        [
            "sentiment_divergence",
            "sentiment_momentum",
            "sentiment_reversal",
        ],
    ),
    "agent_06": (
        "market-making",
        [
            "orderflow_strategy",
            "spread_capture_strategy",
            "liquidity_farming",
        ],
    ),
    "agent_08": (
        "tail-risk",
        [
            "tail_risk_optionality",
            "taleb_style_tail_risk",
        ],
    ),
    "agent_15": (
        "microstructure",
        [
            "imbalance_reversion",
            "informed_flow_following",
        ],
    ),
}

# Test mode: 2 bundles for quick validation
TEST_BUNDLES = ["agent_01", "agent_06"]


@dataclass
class StrategyResult:
    """Result for a single strategy within a bundle."""

    strategy_name: str
    sharpe_ratio: float
    total_return_pct: float
    max_drawdown_pct: float
    win_rate: float
    total_trades: int
    profit_factor: float
    sortino_ratio: float
    run_time_seconds: float
    error: Optional[str] = None


@dataclass
class AgentBundleScore:
    """Aggregated performance score for an agent bundle."""

    bundle_name: str
    specialization: str
    num_strategies: int
    num_successful: int
    num_failed: int

    # Aggregated metrics (weighted by trade count)
    sharpe_ratio: float
    total_return_pct: float
    max_drawdown_pct: float
    win_rate: float
    total_trades: int
    profit_factor: float
    sortino_ratio: float

    # Composite score for ranking
    composite_score: float

    # Individual strategy results
    strategy_results: list[StrategyResult] = field(default_factory=list)

    # Timing
    run_time_seconds: float = 0.0


@dataclass
class AgentTournamentResult:
    """Complete agent tournament results."""

    tournament_id: str
    run_date: str
    start_date: str
    end_date: str
    initial_capital: float
    bundles_entered: int
    bundles_completed: int
    total_run_time_seconds: float

    # Ranked results
    leaderboard: list[dict]

    # Top performers
    top_3: list[str]
    bottom_3: list[str]

    # Summary statistics
    avg_sharpe: float
    avg_return: float
    best_bundle: str
    worst_bundle: str


def calculate_composite_score(
    sharpe: float,
    returns: float,
    drawdown: float,
    win_rate: float,
    trades: int,
) -> float:
    """Calculate composite score for ranking.

    Same weighting as strategy tournament:
    - Sharpe ratio: 40%
    - Total return: 25%
    - Max drawdown: 20% (penalty)
    - Win rate: 10%
    - Trade count: 5%
    """
    sharpe_norm = max(-2, min(3, sharpe)) / 3
    returns_norm = max(-50, min(100, returns)) / 100
    drawdown_penalty = max(0, min(50, drawdown)) / 50
    win_rate_norm = win_rate / 100
    trade_bonus = min(trades, 50) / 50

    score = (
        0.40 * sharpe_norm
        + 0.25 * returns_norm
        + 0.20 * (1 - drawdown_penalty)
        + 0.10 * win_rate_norm
        + 0.05 * trade_bonus
    )

    return round(score, 4)


def aggregate_bundle_performance(results: list[StrategyResult]) -> dict:
    """Aggregate strategy results into bundle performance.

    Uses trade-count weighting: strategies with more trades have more influence.

    Args:
        results: List of strategy results.

    Returns:
        Dictionary with aggregated metrics.
    """
    successful_results = [r for r in results if r.error is None and r.total_trades > 0]

    if not successful_results:
        # All strategies failed or had zero trades
        return {
            "sharpe_ratio": 0.0,
            "total_return_pct": 0.0,
            "max_drawdown_pct": 0.0,
            "win_rate": 0.0,
            "total_trades": 0,
            "profit_factor": 0.0,
            "sortino_ratio": 0.0,
        }

    total_trades = sum(r.total_trades for r in successful_results)

    # Weighted average by trade count
    sharpe = sum(r.sharpe_ratio * r.total_trades for r in successful_results) / total_trades
    returns = sum(r.total_return_pct * r.total_trades for r in successful_results) / total_trades
    win_rate = sum(r.win_rate * r.total_trades for r in successful_results) / total_trades
    profit_factor = sum(r.profit_factor * r.total_trades for r in successful_results) / total_trades
    sortino = sum(r.sortino_ratio * r.total_trades for r in successful_results) / total_trades

    # Max drawdown: use worst (highest) drawdown from any strategy
    max_drawdown = max(r.max_drawdown_pct for r in successful_results)

    return {
        "sharpe_ratio": round(sharpe, 4),
        "total_return_pct": round(returns, 2),
        "max_drawdown_pct": round(max_drawdown, 2),
        "win_rate": round(win_rate, 2),
        "total_trades": total_trades,
        "profit_factor": round(profit_factor, 4),
        "sortino_ratio": round(sortino, 4),
    }


def run_single_strategy(
    strategy_name: str,
    start_date: datetime,
    end_date: datetime,
    initial_capital: Decimal,
    max_markets: Optional[int] = None,
    timestep_minutes: int = 60,
    min_liquidity: Decimal = Decimal("100"),
    min_price_levels: int = 3,
) -> StrategyResult:
    """Run backtest for a single strategy.

    Args:
        strategy_name: Name of strategy to test.
        start_date: Backtest start date.
        end_date: Backtest end date.
        initial_capital: Initial capital.
        max_markets: Maximum markets to load.
        timestep_minutes: Backtest timestep resolution.
        min_liquidity: Minimum market liquidity.
        min_price_levels: Minimum unique price levels.

    Returns:
        StrategyResult.
    """
    import traceback

    start_time = time.time()

    try:
        from polytrader.backtest.engine import BacktestConfig, BacktestEngine
        from polytrader.signals.polymarket.strategies.auto_register import (
            get_default_registry,
        )

        registry = get_default_registry()

        try:
            strategy = registry.create_instance(strategy_name)
        except Exception as e:
            return StrategyResult(
                strategy_name=strategy_name,
                sharpe_ratio=0.0,
                total_return_pct=0.0,
                max_drawdown_pct=0.0,
                win_rate=0.0,
                total_trades=0,
                profit_factor=0.0,
                sortino_ratio=0.0,
                run_time_seconds=time.time() - start_time,
                error=f"Strategy init failed: {e}",
            )

        config = BacktestConfig(
            timestep_minutes=timestep_minutes,
            min_liquidity=min_liquidity,
            min_price_levels=min_price_levels,
        )
        engine = BacktestEngine(config=config)

        result = engine.run_backtest(
            strategies=[strategy],
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
            max_markets=max_markets,
        )

        return StrategyResult(
            strategy_name=strategy_name,
            sharpe_ratio=result.sharpe_ratio,
            total_return_pct=result.total_return_pct,
            max_drawdown_pct=result.max_drawdown_pct,
            win_rate=result.win_rate,
            total_trades=result.total_trades,
            profit_factor=result.profit_factor,
            sortino_ratio=result.sortino_ratio,
            run_time_seconds=time.time() - start_time,
            error=None,
        )

    except Exception as e:
        return StrategyResult(
            strategy_name=strategy_name,
            sharpe_ratio=0.0,
            total_return_pct=0.0,
            max_drawdown_pct=0.0,
            win_rate=0.0,
            total_trades=0,
            profit_factor=0.0,
            sortino_ratio=0.0,
            run_time_seconds=time.time() - start_time,
            error=f"Backtest failed: {e}\n{traceback.format_exc()}",
        )


def run_agent_bundle(
    bundle_name: str,
    specialization: str,
    strategy_names: list[str],
    start_date: datetime,
    end_date: datetime,
    initial_capital: Decimal,
    max_markets: Optional[int] = None,
    timestep_minutes: int = 60,
    min_liquidity: Decimal = Decimal("100"),
    min_price_levels: int = 3,
) -> AgentBundleScore:
    """Run all strategies in an agent bundle and aggregate results.

    Args:
        bundle_name: Bundle identifier (e.g., "agent_01").
        specialization: Bundle specialization.
        strategy_names: List of strategy names in bundle.
        start_date: Backtest start date.
        end_date: Backtest end date.
        initial_capital: Initial capital.
        max_markets: Maximum markets to load.
        timestep_minutes: Backtest timestep resolution.
        min_liquidity: Minimum market liquidity.
        min_price_levels: Minimum unique price levels.

    Returns:
        AgentBundleScore with aggregated performance.
    """
    bundle_start = time.time()
    results = []

    print(f"\n  Running {bundle_name} ({specialization}) - {len(strategy_names)} strategies:")

    for i, strategy_name in enumerate(strategy_names):
        print(f"    [{i+1}/{len(strategy_names)}] {strategy_name}...", end=" ", flush=True)

        result = run_single_strategy(
            strategy_name=strategy_name,
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
            max_markets=max_markets,
            timestep_minutes=timestep_minutes,
            min_liquidity=min_liquidity,
            min_price_levels=min_price_levels,
        )

        results.append(result)

        if result.error:
            print(f"FAILED ({result.run_time_seconds:.1f}s)")
        else:
            print(
                f"Sharpe={result.sharpe_ratio:+.2f} Trades={result.total_trades} ({result.run_time_seconds:.1f}s)"
            )

    # Aggregate performance
    num_successful = sum(1 for r in results if r.error is None)
    num_failed = len(results) - num_successful

    aggregated = aggregate_bundle_performance(results)

    # Calculate composite score
    composite = calculate_composite_score(
        sharpe=aggregated["sharpe_ratio"],
        returns=aggregated["total_return_pct"],
        drawdown=aggregated["max_drawdown_pct"],
        win_rate=aggregated["win_rate"],
        trades=aggregated["total_trades"],
    )

    return AgentBundleScore(
        bundle_name=bundle_name,
        specialization=specialization,
        num_strategies=len(strategy_names),
        num_successful=num_successful,
        num_failed=num_failed,
        sharpe_ratio=aggregated["sharpe_ratio"],
        total_return_pct=aggregated["total_return_pct"],
        max_drawdown_pct=aggregated["max_drawdown_pct"],
        win_rate=aggregated["win_rate"],
        total_trades=aggregated["total_trades"],
        profit_factor=aggregated["profit_factor"],
        sortino_ratio=aggregated["sortino_ratio"],
        composite_score=composite,
        strategy_results=results,
        run_time_seconds=time.time() - bundle_start,
    )


def run_agent_tournament(
    bundles: Optional[list[str]] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    initial_capital: float = 100000,
    output_path: str = "reports/agent_tournament_results.json",
    test_mode: bool = False,
    quick_mode: bool = False,
    days: Optional[int] = None,
    min_liquidity: Decimal = Decimal("100"),
    min_price_levels: int = 3,
) -> AgentTournamentResult:
    """Run agent bundle tournament.

    Args:
        bundles: List of bundle names (all if None).
        start_date: Tournament start date.
        end_date: Tournament end date.
        initial_capital: Initial capital for each bundle.
        output_path: Path to save results JSON.
        test_mode: If True, run test mode (2 bundles, 1 day).
        quick_mode: If True, use 3 days instead of 7.
        days: Override number of days.
        min_liquidity: Minimum market liquidity.
        min_price_levels: Minimum unique price levels.

    Returns:
        AgentTournamentResult with leaderboard.
    """
    # Generate tournament ID
    tournament_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    # Determine mode
    if test_mode:
        mode_name = "TEST MODE"
        default_days = 1
        default_max_markets = 50
        default_timestep_minutes = 60
        bundles = TEST_BUNDLES
    elif quick_mode:
        mode_name = "QUICK TOURNAMENT"
        default_days = 3
        default_max_markets = 200
        default_timestep_minutes = 60
    else:
        mode_name = "FULL TOURNAMENT"
        default_days = 7
        default_max_markets = None
        default_timestep_minutes = 60

    # Set days
    num_days = days if days is not None else default_days

    # Default date range
    if end_date is None:
        end_date = datetime(2026, 1, 25)
    if start_date is None:
        start_date = end_date - timedelta(days=num_days)

    # Get bundles
    if bundles is None:
        bundles = list(AGENT_BUNDLES.keys())

    # Filter to only available bundles
    bundles = [b for b in bundles if b in AGENT_BUNDLES]

    print("\n" + "=" * 80)
    print(f"🏆 AGENT TOURNAMENT - {mode_name}")
    print("=" * 80)
    print(f"\nTournament ID: {tournament_id}")
    print(f"Period: {start_date.date()} to {end_date.date()} ({num_days} days)")
    print(f"Initial Capital: ${initial_capital:,.0f}")
    print(f"Agent Bundles Entered: {len(bundles)}")
    print(f"Max Markets: {default_max_markets or 'ALL'}")
    print(f"Timestep: {default_timestep_minutes} min")

    # Run all bundles
    tournament_start = time.time()
    bundle_scores = []

    print(f"\n🏃 Running agent bundle backtests...")
    print("-" * 80)

    for i, bundle_name in enumerate(bundles):
        specialization, strategy_names = AGENT_BUNDLES[bundle_name]

        print(f"\n[{i+1}/{len(bundles)}] {bundle_name.upper()}")

        score = run_agent_bundle(
            bundle_name=bundle_name,
            specialization=specialization,
            strategy_names=strategy_names,
            start_date=start_date,
            end_date=end_date,
            initial_capital=Decimal(str(initial_capital)),
            max_markets=default_max_markets,
            timestep_minutes=default_timestep_minutes,
            min_liquidity=min_liquidity,
            min_price_levels=min_price_levels,
        )

        bundle_scores.append(score)

    tournament_time = time.time() - tournament_start

    # Rank bundles
    bundle_scores.sort(key=lambda x: x.composite_score, reverse=True)

    # Build leaderboard
    leaderboard = []
    for rank, score in enumerate(bundle_scores, 1):
        leaderboard.append(
            {
                "rank": rank,
                "bundle_name": score.bundle_name,
                "specialization": score.specialization,
                "sharpe_ratio": score.sharpe_ratio,
                "total_return_pct": score.total_return_pct,
                "max_drawdown_pct": score.max_drawdown_pct,
                "win_rate": score.win_rate,
                "total_trades": score.total_trades,
                "composite_score": score.composite_score,
                "num_strategies": score.num_strategies,
                "num_successful": score.num_successful,
                "num_failed": score.num_failed,
                "strategy_breakdown": [
                    {
                        "name": r.strategy_name,
                        "sharpe": r.sharpe_ratio,
                        "return": r.total_return_pct,
                        "trades": r.total_trades,
                        "error": r.error,
                    }
                    for r in score.strategy_results
                ],
            }
        )

    # Summary statistics
    valid_scores = [s for s in bundle_scores if s.total_trades > 0]
    avg_sharpe = sum(s.sharpe_ratio for s in valid_scores) / len(valid_scores) if valid_scores else 0
    avg_return = sum(s.total_return_pct for s in valid_scores) / len(valid_scores) if valid_scores else 0
    best_bundle = bundle_scores[0].bundle_name if bundle_scores else "N/A"
    worst_bundle = bundle_scores[-1].bundle_name if bundle_scores else "N/A"

    # Build result
    result = AgentTournamentResult(
        tournament_id=tournament_id,
        run_date=datetime.now(timezone.utc).isoformat(),
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
        initial_capital=initial_capital,
        bundles_entered=len(bundles),
        bundles_completed=len(bundle_scores),
        total_run_time_seconds=tournament_time,
        leaderboard=leaderboard,
        top_3=[s.bundle_name for s in bundle_scores[:3]],
        bottom_3=[s.bundle_name for s in bundle_scores[-3:]],
        avg_sharpe=round(avg_sharpe, 4),
        avg_return=round(avg_return, 2),
        best_bundle=best_bundle,
        worst_bundle=worst_bundle,
    )

    # Print results
    print("\n" + "=" * 80)
    print("📊 LEADERBOARD")
    print("=" * 80)
    print(
        f"\n{'Rank':<6} {'Bundle':<12} {'Specialization':<16} {'Sharpe':<8} {'Return':<10} {'Trades':<8} {'Score':<8}"
    )
    print("-" * 80)
    for entry in leaderboard:
        print(
            f"{entry['rank']:<6} {entry['bundle_name']:<12} {entry['specialization']:<16} "
            f"{entry['sharpe_ratio']:>7.2f} {entry['total_return_pct']:>9.1f}% {entry['total_trades']:>7} {entry['composite_score']:>7.4f}"
        )

    print("\n" + "=" * 80)
    print(f"⏱️  Total Time: {tournament_time:.1f}s ({tournament_time/60:.1f}m)")
    print(f"🏆 Winner: {best_bundle}")
    print(f"📈 Avg Sharpe: {avg_sharpe:.2f}")
    print(f"💰 Avg Return: {avg_return:.1f}%")
    print("=" * 80)

    # Save results
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(asdict(result), f, indent=2)

    print(f"\n✅ Results saved to {output_path}")

    return result


def main():
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Agent Bundle Tournament")
    parser.add_argument("--bundles", type=str, help="Comma-separated bundle names")
    parser.add_argument("--start", type=str, help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end", type=str, help="End date (YYYY-MM-DD)")
    parser.add_argument("--capital", type=float, default=100000, help="Initial capital")
    parser.add_argument("--days", type=int, help="Number of days to backtest")
    parser.add_argument(
        "--test", action="store_true", help="Test mode (2 bundles, 1 day)"
    )
    parser.add_argument(
        "--quick", action="store_true", help="Quick mode (all bundles, 3 days)"
    )
    parser.add_argument(
        "--output", default="reports/agent_tournament_results.json", help="Output path"
    )

    args = parser.parse_args()

    # Parse bundles
    bundles = args.bundles.split(",") if args.bundles else None

    # Parse dates
    start_date = datetime.fromisoformat(args.start) if args.start else None
    end_date = datetime.fromisoformat(args.end) if args.end else None

    # Run tournament
    run_agent_tournament(
        bundles=bundles,
        start_date=start_date,
        end_date=end_date,
        initial_capital=args.capital,
        output_path=args.output,
        test_mode=args.test,
        quick_mode=args.quick,
        days=args.days,
    )


if __name__ == "__main__":
    main()
