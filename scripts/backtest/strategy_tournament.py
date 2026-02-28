#!/usr/bin/env python3
"""
Strategy Tournament - Evolutionary Strategy Competition Framework.

Runs all registered strategies on identical historical data and ranks them
by performance. Designed for continuous optimization where strategies
compete head-to-head.

Key principles:
- Simple, practical, runs out of the box
- Scalable to many strategies via parallel execution
- Persists results for tracking evolution over time
- No unnecessary sophistication

Usage:
    # Run shakedown test (5 strategies, 1 day) - use this first!
    python scripts/backtest/strategy_tournament.py --test
    
    # Run quick tournament (all strategies, 3 days, top markets)
    python scripts/backtest/strategy_tournament.py --quick
    
    # Run full tournament on recent data
    python scripts/backtest/strategy_tournament.py
    
    # Run with specific date range
    python scripts/backtest/strategy_tournament.py --start 2026-01-15 --end 2026-01-29
    
    # Run specific strategies only
    python scripts/backtest/strategy_tournament.py --strategies time_decay_strategy,statistical_arbitrage
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

# Must import before multiprocessing forks
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


# Test mode: 5 diverse strategies for shakedown runs
# NOTE: Avoid strategies requiring end_date (most markets don't have it set)
TEST_STRATEGIES = [
    "orderflow_strategy",            # Agent 06 - Orderbook (no end_date required)
    "spread_capture_strategy",       # Agent 06 - Market Making (no end_date required)
    "value_based_market_selection",  # Agent 01 - Value (no end_date required)
    "statistical_arbitrage",         # Agent 03 - Arbitrage (end_date optional)
    "imbalance_reversion",           # Microstructure (no end_date required)
]


@dataclass
class StrategyScore:
    """Performance score for a single strategy."""
    strategy_name: str
    sharpe_ratio: float
    total_return_pct: float
    max_drawdown_pct: float
    win_rate: float
    total_trades: int
    profit_factor: float
    sortino_ratio: float
    # Composite score for ranking
    composite_score: float
    # Metadata
    run_time_seconds: float
    error: Optional[str] = None


@dataclass
class TournamentResult:
    """Complete tournament results."""
    tournament_id: str
    run_date: str
    start_date: str
    end_date: str
    initial_capital: float
    strategies_entered: int
    strategies_completed: int
    strategies_failed: int
    total_run_time_seconds: float
    # Ranked results
    leaderboard: list[dict]
    # Top performers
    top_3: list[str]
    # Bottom performers
    bottom_3: list[str]


def calculate_composite_score(
    sharpe: float,
    returns: float,
    drawdown: float,
    win_rate: float,
    trades: int,
) -> float:
    """Calculate composite score for ranking.
    
    Weights:
    - Sharpe ratio: 40% (risk-adjusted returns are key)
    - Total return: 25% (absolute performance matters)
    - Max drawdown: 20% (penalty for large drawdowns)
    - Win rate: 10% (consistency)
    - Trade count: 5% (activity level - too few trades is suspicious)
    
    Args:
        sharpe: Sharpe ratio
        returns: Total return percentage
        drawdown: Max drawdown percentage (positive number)
        win_rate: Win rate (0-100)
        trades: Total trade count
        
    Returns:
        Composite score (higher is better)
    """
    # Normalize each component to roughly 0-1 scale
    sharpe_norm = max(-2, min(3, sharpe)) / 3  # Clip Sharpe to [-2, 3] then normalize
    returns_norm = max(-50, min(100, returns)) / 100  # Clip returns to [-50%, 100%]
    drawdown_penalty = max(0, min(50, drawdown)) / 50  # Penalty increases with drawdown
    win_rate_norm = win_rate / 100
    
    # Trade count bonus (diminishing returns, max bonus at 50+ trades)
    trade_bonus = min(trades, 50) / 50
    
    # Weighted composite
    score = (
        0.40 * sharpe_norm +
        0.25 * returns_norm +
        0.20 * (1 - drawdown_penalty) +  # Inverted: lower drawdown is better
        0.10 * win_rate_norm +
        0.05 * trade_bonus
    )
    
    return round(score, 4)


@dataclass
class TimingBreakdown:
    """Timing breakdown for debugging."""
    registry_load_ms: float = 0
    strategy_init_ms: float = 0
    engine_init_ms: float = 0
    backtest_run_ms: float = 0
    total_ms: float = 0


def run_single_strategy(
    strategy_name: str,
    start_date: datetime,
    end_date: datetime,
    initial_capital: Decimal,
    verbose: bool = False,
    max_markets: Optional[int] = None,
    timestep_minutes: int = 60,  # Default hourly for performance
    min_liquidity: Decimal = Decimal("100"),  # Skip low-liquidity markets
    min_price_levels: int = 3,  # Skip flat-price markets
) -> tuple[StrategyScore, Optional[TimingBreakdown]]:
    """Run backtest for a single strategy.
    
    Args:
        strategy_name: Name of strategy to test.
        start_date: Backtest start date.
        end_date: Backtest end date.
        initial_capital: Initial capital.
        verbose: If True, capture timing breakdown.
        max_markets: Maximum markets to load (for fast testing).
        timestep_minutes: Backtest timestep resolution (default 60 for hourly).
        min_liquidity: Minimum market liquidity (skip low-liquidity markets).
        min_price_levels: Minimum unique price levels (skip flat markets).
        
    Returns:
        Tuple of (StrategyScore, TimingBreakdown or None).
    """
    import traceback
    
    start_time = time.time()
    timing = TimingBreakdown() if verbose else None
    
    try:
        # Import here to avoid issues with multiprocessing
        t0 = time.time()
        from polytrader.backtest.engine import BacktestEngine, BacktestConfig
        from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
        
        registry = get_default_registry()
        if timing:
            timing.registry_load_ms = (time.time() - t0) * 1000
        
        try:
            t0 = time.time()
            strategy = registry.create_instance(strategy_name)
            if timing:
                timing.strategy_init_ms = (time.time() - t0) * 1000
        except Exception as e:
            return StrategyScore(
                strategy_name=strategy_name,
                sharpe_ratio=0.0,
                total_return_pct=0.0,
                max_drawdown_pct=0.0,
                win_rate=0.0,
                total_trades=0,
                profit_factor=0.0,
                sortino_ratio=0.0,
                composite_score=0.0,
                run_time_seconds=time.time() - start_time,
                error=f"Strategy init failed: {e}\n{traceback.format_exc()}",
            ), timing
        
        t0 = time.time()
        config = BacktestConfig(
            timestep_minutes=timestep_minutes,
            min_liquidity=min_liquidity,
            min_price_levels=min_price_levels,
        )
        engine = BacktestEngine(config=config)
        if timing:
            timing.engine_init_ms = (time.time() - t0) * 1000
        
        t0 = time.time()
        result = engine.run_backtest(
            strategies=[strategy],
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
            max_markets=max_markets,
        )
        if timing:
            timing.backtest_run_ms = (time.time() - t0) * 1000
            timing.total_ms = (time.time() - start_time) * 1000
        
        # Calculate composite score
        composite = calculate_composite_score(
            sharpe=result.sharpe_ratio,
            returns=result.total_return_pct,
            drawdown=result.max_drawdown_pct,
            win_rate=result.win_rate,
            trades=result.total_trades,
        )
        
        return StrategyScore(
            strategy_name=strategy_name,
            sharpe_ratio=round(result.sharpe_ratio, 3),
            total_return_pct=round(result.total_return_pct, 2),
            max_drawdown_pct=round(result.max_drawdown_pct, 2),
            win_rate=round(result.win_rate, 1),
            total_trades=result.total_trades,
            profit_factor=round(result.profit_factor, 2),
            sortino_ratio=round(result.sortino_ratio, 3),
            composite_score=composite,
            run_time_seconds=round(time.time() - start_time, 1),
        ), timing
        
    except Exception as e:
        if timing:
            timing.total_ms = (time.time() - start_time) * 1000
        return StrategyScore(
            strategy_name=strategy_name,
            sharpe_ratio=0.0,
            total_return_pct=0.0,
            max_drawdown_pct=0.0,
            win_rate=0.0,
            total_trades=0,
            profit_factor=0.0,
            sortino_ratio=0.0,
            composite_score=0.0,
            run_time_seconds=time.time() - start_time,
            error=f"{e}\n{traceback.format_exc()}",
        ), timing


def run_tournament(
    strategies: Optional[list[str]] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    initial_capital: float = 10000,
    max_workers: int = 4,
    output_path: Optional[str] = None,
    test_mode: bool = False,
    quick_mode: bool = False,
    days: Optional[int] = None,
    min_liquidity: Decimal = Decimal("100"),
    min_price_levels: int = 3,
) -> TournamentResult:
    """Run strategy tournament.
    
    Args:
        strategies: List of strategy names (all registered if None).
        start_date: Tournament start date.
        end_date: Tournament end date.
        initial_capital: Initial capital for each strategy.
        max_workers: Max parallel workers.
        output_path: Path to save results JSON.
        test_mode: If True, run shakedown test (5 strategies, verbose timing).
        quick_mode: If True, use 3 days instead of 7.
        days: Override number of days.
        min_liquidity: Minimum market liquidity (skip low-liquidity markets).
        min_price_levels: Minimum unique price levels (skip flat markets).
        
    Returns:
        TournamentResult with leaderboard.
    """
    from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
    
    # Generate tournament ID
    tournament_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    
    # Determine mode
    if test_mode:
        mode_name = "SHAKEDOWN TEST"
        default_days = 1
        default_max_markets = 50  # Only 50 markets for shakedown
        default_timestep_minutes = 60  # Hourly for fast testing
        strategies = TEST_STRATEGIES
    elif quick_mode:
        mode_name = "QUICK TOURNAMENT"
        default_days = 3
        default_max_markets = 200  # 200 markets for quick mode
        default_timestep_minutes = 60  # Hourly
    else:
        mode_name = "FULL TOURNAMENT"
        default_days = 7
        default_max_markets = None  # All markets
        default_timestep_minutes = 60  # Hourly (change to 1 for minute-level)
    
    # Set days
    num_days = days if days is not None else default_days
    
    # Default date range - use Jan 24-25 for data-rich period
    # (Jan 25 has 626K bars across 5K markets, Jan 24 has 222K bars)
    if end_date is None:
        end_date = datetime(2026, 1, 25)
    if start_date is None:
        start_date = end_date - timedelta(days=num_days)
    
    # Get strategies
    if strategies is None:
        registry = get_default_registry()
        strategies = registry.list_all()
    
    print("\n" + "=" * 80)
    print(f"🏆 {mode_name}")
    print("=" * 80)
    print(f"\nTournament ID: {tournament_id}")
    print(f"Period: {start_date.date()} to {end_date.date()} ({num_days} days)")
    print(f"Initial Capital: ${initial_capital:,.0f}")
    print(f"Strategies Entered: {len(strategies)}")
    print(f"Max Markets: {default_max_markets or 'ALL'}")
    print(f"Timestep: {default_timestep_minutes} min")
    if test_mode:
        print(f"Verbose Timing: ENABLED")
    
    # Run all strategies
    tournament_start = time.time()
    scores = []
    timings = []
    
    print(f"\n🏃 Running backtests...")
    print("-" * 50)
    
    # Sequential execution for simplicity and debugging
    for i, strategy_name in enumerate(strategies):
        print(f"  [{i+1}/{len(strategies)}] {strategy_name}...", end=" ", flush=True)
        
        score, timing = run_single_strategy(
            strategy_name=strategy_name,
            start_date=start_date,
            end_date=end_date,
            initial_capital=Decimal(str(initial_capital)),
            verbose=test_mode,
            max_markets=default_max_markets,
            timestep_minutes=default_timestep_minutes,
            min_liquidity=min_liquidity,
            min_price_levels=min_price_levels,
        )
        
        scores.append(score)
        if timing:
            timings.append((strategy_name, timing))
        
        if score.error:
            print(f"FAILED ({score.run_time_seconds:.1f}s)")
        else:
            print(f"Sharpe={score.sharpe_ratio:+.2f} Return={score.total_return_pct:+.1f}% ({score.run_time_seconds:.1f}s)")
    
    tournament_time = time.time() - tournament_start
    
    # Separate successful and failed
    successful = [s for s in scores if s.error is None]
    failed = [s for s in scores if s.error is not None]
    
    # Sort by composite score
    leaderboard = sorted(successful, key=lambda x: x.composite_score, reverse=True)
    
    # Build result
    result = TournamentResult(
        tournament_id=tournament_id,
        run_date=datetime.now(timezone.utc).isoformat(),
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
        initial_capital=initial_capital,
        strategies_entered=len(strategies),
        strategies_completed=len(successful),
        strategies_failed=len(failed),
        total_run_time_seconds=round(tournament_time, 1),
        leaderboard=[asdict(s) for s in leaderboard],
        top_3=[s.strategy_name for s in leaderboard[:3]],
        bottom_3=[s.strategy_name for s in leaderboard[-3:]] if len(leaderboard) >= 3 else [],
    )
    
    # Print leaderboard
    print("\n" + "=" * 80)
    print("🏆 LEADERBOARD")
    print("=" * 80)
    
    print(f"\n{'Rank':<5} {'Strategy':<35} {'Score':>7} {'Sharpe':>8} {'Return':>8} {'DD':>7} {'Trades':>7}")
    print("-" * 80)
    
    for i, score in enumerate(leaderboard, 1):
        medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else "  "
        print(f"{medal}{i:<3} {score.strategy_name:<35} {score.composite_score:>7.3f} "
              f"{score.sharpe_ratio:>+7.2f} {score.total_return_pct:>+7.1f}% "
              f"{score.max_drawdown_pct:>6.1f}% {score.total_trades:>7}")
    
    # Summary stats
    print("\n" + "-" * 80)
    print("📊 TOURNAMENT SUMMARY")
    print("-" * 40)
    print(f"  Strategies Completed: {result.strategies_completed}/{result.strategies_entered}")
    print(f"  Strategies Failed:    {result.strategies_failed}")
    print(f"  Total Run Time:       {result.total_run_time_seconds:.1f}s")
    
    if leaderboard:
        avg_sharpe = sum(s.sharpe_ratio for s in leaderboard) / len(leaderboard)
        avg_return = sum(s.total_return_pct for s in leaderboard) / len(leaderboard)
        profitable = sum(1 for s in leaderboard if s.total_return_pct > 0)
        
        print(f"  Average Sharpe:       {avg_sharpe:+.2f}")
        print(f"  Average Return:       {avg_return:+.1f}%")
        print(f"  Profitable Strategies: {profitable}/{len(leaderboard)} ({100*profitable/len(leaderboard):.0f}%)")
    
    print(f"\n🏆 TOP 3:")
    for i, name in enumerate(result.top_3, 1):
        print(f"  {i}. {name}")
    
    if failed:
        print(f"\n⚠️  FAILED ({len(failed)}):")
        for score in failed[:5]:
            # Truncate error but show more context
            error_lines = score.error.split('\n') if score.error else ['Unknown error']
            print(f"  - {score.strategy_name}:")
            print(f"      {error_lines[0][:70]}")
    
    # Show timing breakdown in test mode
    if test_mode and timings:
        print("\n" + "-" * 80)
        print("⏱️  TIMING BREAKDOWN (test mode)")
        print("-" * 80)
        print(f"  {'Strategy':<35} {'Registry':>10} {'Init':>10} {'Engine':>10} {'Backtest':>10}")
        print("-" * 80)
        for name, t in timings:
            print(f"  {name:<35} {t.registry_load_ms:>9.0f}ms {t.strategy_init_ms:>9.0f}ms "
                  f"{t.engine_init_ms:>9.0f}ms {t.backtest_run_ms:>9.0f}ms")
        
        # Summary
        avg_backtest = sum(t.backtest_run_ms for _, t in timings) / len(timings)
        print(f"\n  Average backtest time: {avg_backtest:.0f}ms")
        print(f"  Estimated full run (40 strategies): {avg_backtest * 40 / 1000:.1f}s")
    
    print("\n" + "=" * 80)
    
    # Save results
    if output_path:
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        with open(output_path, 'w') as f:
            json.dump(asdict(result), f, indent=2, default=str)
        print(f"\nResults saved to: {output_path}")
    
    # Generate shakedown report in test mode
    if test_mode:
        avg_bt = sum(t.backtest_run_ms for _, t in timings) / len(timings) if timings else 0
        
        report_path = "reports/shakedown_report.md"
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        with open(report_path, 'w') as f:
            f.write(f"# Backtest Shakedown Report\n\n")
            f.write(f"**Date:** {datetime.now(timezone.utc).isoformat()}\n")
            f.write(f"**Period:** {start_date.date()} to {end_date.date()}\n\n")
            
            f.write(f"## Summary\n\n")
            f.write(f"- Strategies tested: {len(strategies)}\n")
            f.write(f"- Completed: {len(successful)}\n")
            f.write(f"- Failed: {len(failed)}\n")
            f.write(f"- Total runtime: {tournament_time:.1f}s\n\n")
            
            if timings:
                f.write(f"## Timing Analysis\n\n")
                f.write(f"- Average backtest time: {avg_bt:.0f}ms\n")
                f.write(f"- Projected full run (40 strategies): {avg_bt * 40 / 1000:.1f}s\n\n")
            
            if failed:
                f.write(f"## Errors\n\n")
                for score in failed:
                    f.write(f"### {score.strategy_name}\n\n")
                    f.write(f"```\n{score.error}\n```\n\n")
            
            f.write(f"## Next Steps\n\n")
            if failed:
                f.write(f"- Fix {len(failed)} failing strategies\n")
            if avg_bt > 30000:  # > 30 seconds
                f.write(f"- Optimize backtest speed (currently {avg_bt/1000:.1f}s per strategy)\n")
            f.write(f"- Run quick tournament: `python scripts/backtest/strategy_tournament.py --quick`\n")
        
        print(f"Shakedown report saved to: {report_path}")
    
    return result


def main():
    parser = argparse.ArgumentParser(
        description="Run strategy tournament",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Shakedown test (5 strategies, 1 day, verbose timing)
  python scripts/backtest/strategy_tournament.py --test
  
  # Quick tournament (all strategies, 3 days)
  python scripts/backtest/strategy_tournament.py --quick
  
  # Full tournament (all strategies, 7 days)
  python scripts/backtest/strategy_tournament.py
        """,
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Run shakedown test (5 strategies, 1 day, verbose timing)",
    )
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Run quick tournament (all strategies, 3 days)",
    )
    parser.add_argument(
        "--days",
        type=int,
        help="Override number of days (default: 1 for test, 3 for quick, 7 for full)",
    )
    parser.add_argument(
        "--strategies",
        type=str,
        help="Comma-separated list of strategy names (default: all)",
    )
    parser.add_argument(
        "--start",
        type=str,
        help="Start date (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--end",
        type=str,
        help="End date (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--capital",
        type=float,
        default=10000,
        help="Initial capital (default: 10000)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Max parallel workers (default: 4)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="reports/tournament_results.json",
        help="Output JSON path",
    )
    parser.add_argument(
        "--min-liquidity",
        type=float,
        default=100,
        help="Minimum market liquidity (default: 100, skip low-liquidity markets)",
    )
    parser.add_argument(
        "--min-price-levels",
        type=int,
        default=3,
        help="Minimum unique price levels (default: 3, skip flat-price markets)",
    )
    
    args = parser.parse_args()
    
    # Parse arguments
    strategies = args.strategies.split(",") if args.strategies else None
    start_date = datetime.fromisoformat(args.start) if args.start else None
    end_date = datetime.fromisoformat(args.end) if args.end else None
    
    run_tournament(
        strategies=strategies,
        start_date=start_date,
        end_date=end_date,
        initial_capital=args.capital,
        max_workers=args.workers,
        output_path=args.output,
        test_mode=args.test,
        quick_mode=args.quick,
        days=args.days,
        min_liquidity=Decimal(str(args.min_liquidity)),
        min_price_levels=args.min_price_levels,
    )


if __name__ == "__main__":
    main()
