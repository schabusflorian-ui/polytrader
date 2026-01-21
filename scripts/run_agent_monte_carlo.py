#!/usr/bin/env python3
"""
Monte Carlo simulation for agent strategies.

Runs bootstrap resampling to assess strategy robustness.
"""

import sys
from pathlib import Path
from datetime import datetime
from decimal import Decimal

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.backtest import BacktestEngine, MonteCarloSimulator
from polytrader.backtest.reporting import plot_monte_carlo_fan
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def run_monte_carlo_for_agent(
    agent_id: int,
    strategy_name: str,
    start_date: datetime,
    end_date: datetime,
    iterations: int = 1000,
):
    """Run Monte Carlo simulation for an agent strategy.

    Args:
        agent_id: Agent ID.
        strategy_name: Strategy name.
        start_date: Backtest start date.
        end_date: Backtest end date.
        iterations: Number of Monte Carlo iterations.
    """
    agent_names = {
        1: "Value Hunter",
        2: "Sentiment Trader",
        3: "Arbitrage Specialist",
        4: "Information Edge",
        5: "Timing Master",
        6: "Market Maker",
    }

    agent_name = agent_names.get(agent_id, f"Agent {agent_id}")

    print(f"\n{'='*80}")
    print(f"MONTE CARLO SIMULATION - AGENT {agent_id:02d} ({agent_name})")
    print(f"{'='*80}\n")

    # Run baseline backtest
    print(f"Step 1: Running baseline backtest for {strategy_name}...")
    
    registry = get_default_registry()
    strategy = registry.create_instance(strategy_name)
    
    engine = BacktestEngine()
    result = engine.run_backtest(
        strategies=[strategy],
        start_date=start_date,
        end_date=end_date,
        initial_capital=Decimal("10000"),
    )

    print(f"✅ Baseline: Sharpe={result.sharpe_ratio:.2f}, Return={result.total_return_pct:.2f}%\n")

    # Run Monte Carlo
    print(f"Step 2: Running Monte Carlo simulation ({iterations} iterations)...")
    
    simulator = MonteCarloSimulator()
    mc_result = simulator.run_monte_carlo(
        backtest_result=result,
        iterations=iterations,
        ruin_threshold=Decimal("1000"),  # 10% of capital
    )

    print(f"✅ Monte Carlo complete\n")

    # Display results
    print("PERCENTILE ANALYSIS")
    print("-" * 80)
    print(f"Final Equity:")
    print(f"  5th Percentile:  ${mc_result.p5_final_equity:,.2f}")
    print(f"  50th Percentile: ${mc_result.p50_final_equity:,.2f}")
    print(f"  95th Percentile: ${mc_result.p95_final_equity:,.2f}")
    print()

    print(f"Total Return:")
    print(f"  5th Percentile:  ${mc_result.p5_return:,.2f}")
    print(f"  50th Percentile: ${mc_result.p50_return:,.2f}")
    print(f"  95th Percentile: ${mc_result.p95_return:,.2f}")
    print()

    print(f"Sharpe Ratio:")
    print(f"  5th Percentile:  {mc_result.p5_sharpe:.2f}")
    print(f"  50th Percentile: {mc_result.p50_sharpe:.2f}")
    print(f"  95th Percentile: {mc_result.p95_sharpe:.2f}")
    print()

    print("RISK METRICS")
    print("-" * 80)
    print(f"Risk of Ruin: {mc_result.risk_of_ruin:.2%}")
    print(f"Expected Max Drawdown: ${mc_result.expected_max_drawdown:,.2f}")
    print(f"Worst Case Drawdown: ${mc_result.worst_case_drawdown:,.2f}")
    print()

    print("DISTRIBUTION STATISTICS")
    print("-" * 80)
    print(f"Mean Return: ${mc_result.mean_return:,.2f}")
    print(f"Std Return: ${mc_result.std_return:,.2f}")
    print(f"Skewness: {mc_result.skewness:.2f}")
    print(f"Kurtosis: {mc_result.kurtosis:.2f}")
    print()

    # Generate visualization
    print("Step 3: Generating visualization...")
    try:
        import matplotlib.pyplot as plt
        
        fig = plot_monte_carlo_fan(mc_result)
        if fig:
            output_dir = Path.home() / ".polytrader" / f"agent_{agent_id:02d}"
            output_dir.mkdir(parents=True, exist_ok=True)
            output_path = output_dir / f"monte_carlo_{strategy_name}.png"
            
            fig.savefig(output_path, dpi=150, bbox_inches="tight")
            print(f"✅ Chart saved: {output_path}\n")
            plt.close(fig)
    except ImportError:
        print("⚠️  Matplotlib not available - skipping visualization\n")

    # Generate report
    report = simulator.generate_percentile_report(mc_result)
    report_path = Path.home() / ".polytrader" / f"agent_{agent_id:02d}" / f"monte_carlo_{strategy_name}.txt"
    with open(report_path, "w") as f:
        f.write(report)
    print(f"✅ Full report: {report_path}\n")

    # Summary
    print(f"{'='*80}")
    print(f"MONTE CARLO COMPLETE - AGENT {agent_id:02d}")
    print(f"{'='*80}")
    print(f"\nKey Findings:")
    print(f"  📊 Median Return: ${mc_result.p50_return:,.2f}")
    print(f"  📉 Risk of Ruin: {mc_result.risk_of_ruin:.2%}")
    print(f"  ⚠️  5th Percentile: ${mc_result.p5_return:,.2f}")
    print(f"  📈 95th Percentile: ${mc_result.p95_return:,.2f}\n")


def main():
    """Main function."""
    import argparse

    parser = argparse.ArgumentParser(description="Agent Monte Carlo simulation")
    parser.add_argument("--agent-id", type=int, required=True, choices=[1,2,3,4,5,6])
    parser.add_argument("--strategy", type=str, required=True, help="Strategy name")
    parser.add_argument("--start", type=str, default="2026-01-17")
    parser.add_argument("--end", type=str, default="2026-01-19")
    parser.add_argument("--iterations", type=int, default=1000)

    args = parser.parse_args()

    start_date = datetime.fromisoformat(args.start)
    end_date = datetime.fromisoformat(args.end)

    run_monte_carlo_for_agent(
        args.agent_id,
        args.strategy,
        start_date,
        end_date,
        args.iterations,
    )


if __name__ == "__main__":
    main()
