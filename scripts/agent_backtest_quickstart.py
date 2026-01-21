#!/usr/bin/env python3
"""
Quick start script for agent backtesting.

One-command backtesting for agents to get started quickly.
"""

import sys
from pathlib import Path
from datetime import datetime
from decimal import Decimal

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.backtest import BacktestEngine, BacktestConfig
from polytrader.backtest.walk_forward import WalkForwardAnalyzer
from polytrader.backtest.tail_risk import TailRiskAnalyzer
from polytrader.backtest.clv_tracker import CLVTracker
from polytrader.backtest.reporting import generate_html_report
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def run_agent_quickstart(agent_id: int, start_date: datetime, end_date: datetime):
    """Run quickstart workflow for an agent.

    Args:
        agent_id: Agent ID (1-6).
        start_date: Backtest start date.
        end_date: Backtest end date.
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
    print(f"AGENT {agent_id:02d} - {agent_name.upper()} - BACKTEST QUICKSTART")
    print(f"{'='*80}\n")

    # Step 1: Validate data
    print("Step 1: Validating data...")
    from validate_backtest_data import BacktestDataValidator

    validator = BacktestDataValidator()
    validation_report = validator.validate_for_agent(agent_id)

    if not validation_report.ready_for_backtest:
        print(f"❌ Data validation failed!")
        print(validator.generate_report(validation_report))
        return

    print(f"✅ Data validation passed")
    print(f"   - {validation_report.ohlcv_bars_available:,} OHLCV bars")
    print(f"   - {validation_report.markets_covered:,} markets covered")
    print(f"   - Quality score: {validation_report.data_quality_score:.2f}/1.0\n")

    # Step 2: Get agent strategies
    print("Step 2: Loading agent strategies...")
    registry = get_default_registry()
    all_strategies = registry.list_all()

    if not all_strategies:
        print("❌ No strategies found! Register strategies first.")
        return

    print(f"✅ Found {len(all_strategies)} strategies")
    print(f"   Available: {', '.join(all_strategies[:5])}{'...' if len(all_strategies) > 5 else ''}\n")

    # For quickstart, use first registered strategy
    if not all_strategies:
        print("❌ No strategies available")
        return

    strategy_name = all_strategies[0]
    print(f"   Using strategy: {strategy_name}\n")

    # Step 3: Run baseline backtest
    print("Step 3: Running baseline backtest...")

    try:
        strategy = registry.create_instance(strategy_name)
    except Exception as e:
        print(f"❌ Failed to create strategy: {e}")
        return

    # Create Kelly config
    kelly_config = KellyConfig(
        base_fraction=0.25,
        max_bet_fraction=0.10,
    )

    config = BacktestConfig(kelly_config=kelly_config)
    engine = BacktestEngine(config=config)

    try:
        result = engine.run_backtest(
            strategies=[strategy],
            start_date=start_date,
            end_date=end_date,
            initial_capital=Decimal("10000"),
        )

        print(f"✅ Backtest completed")
        print(f"   - Total Return: {result.total_return_pct:.2f}%")
        print(f"   - Sharpe Ratio: {result.sharpe_ratio:.2f}")
        print(f"   - Win Rate: {result.win_rate:.2%}")
        print(f"   - Total Trades: {result.total_trades}\n")
    except Exception as e:
        print(f"❌ Backtest failed: {e}")
        return

    # Step 4: CLV Analysis
    print("Step 4: Analyzing CLV (edge detection)...")
    clv_tracker = CLVTracker()
    clv_metrics = clv_tracker.calculate_clv_metrics(result)

    edge_status = "✅ HAS EDGE" if clv_metrics.avg_clv > 0 else "❌ NO EDGE"
    print(f"{edge_status}")
    print(f"   - Average CLV: {clv_metrics.avg_clv:.2%}")
    print(f"   - CLV Win Rate: {clv_metrics.clv_win_rate:.2%}\n")

    # Step 5: Risk Assessment
    print("Step 5: Assessing tail risk...")
    tail_analyzer = TailRiskAnalyzer()
    tail_metrics = tail_analyzer.calculate_tail_risk_metrics(result)

    print(f"✅ Risk assessment complete")
    print(f"   - Tail Index: {tail_metrics.tail_index:.2f}")
    print(f"   - 99.9% VaR: ${tail_metrics.var_999:,.2f}")
    print(f"   - Extreme DD Probability: {tail_metrics.extreme_drawdown_probability:.2%}\n")

    # Step 6: Generate report
    print("Step 6: Generating HTML report...")

    output_dir = Path.home() / ".polytrader" / f"agent_{agent_id:02d}"
    output_dir.mkdir(parents=True, exist_ok=True)

    report_path = output_dir / f"backtest_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
    generate_html_report(result, str(report_path))

    print(f"✅ Report generated: {report_path}\n")

    # Summary
    print(f"{'='*80}")
    print(f"QUICKSTART COMPLETE FOR AGENT {agent_id:02d} - {agent_name.upper()}")
    print(f"{'='*80}")
    print(f"\nResults:")
    print(f"  📊 Sharpe Ratio: {result.sharpe_ratio:.2f}")
    print(f"  💰 Total Return: {result.total_return_pct:.2f}%")
    print(f"  🎯 Win Rate: {result.win_rate:.2%}")
    print(f"  ⚖️  CLV (Edge): {clv_metrics.avg_clv:.2%} {edge_status}")
    print(f"  📈 Trades: {result.total_trades}")
    print(f"  📄 Report: {report_path}")
    print()


def main():
    """Main function."""
    import argparse

    parser = argparse.ArgumentParser(description="Agent backtest quickstart")
    parser.add_argument(
        "--agent-id",
        type=int,
        required=True,
        choices=[1, 2, 3, 4, 5, 6],
        help="Agent ID (1-6)",
    )
    parser.add_argument(
        "--start",
        type=str,
        default="2026-01-17",
        help="Start date (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--end",
        type=str,
        default="2026-01-19",
        help="End date (YYYY-MM-DD)",
    )

    args = parser.parse_args()

    start_date = datetime.fromisoformat(args.start)
    end_date = datetime.fromisoformat(args.end)

    run_agent_quickstart(args.agent_id, start_date, end_date)


if __name__ == "__main__":
    main()
