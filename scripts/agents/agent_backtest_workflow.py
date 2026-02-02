#!/usr/bin/env python3
"""
Complete backtest workflow for agents.

Runs full analysis pipeline: baseline, optimization, validation, risk assessment.
"""

import sys
from pathlib import Path
from datetime import datetime, timedelta
from decimal import Decimal
import yaml

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.backtest import (
    BacktestEngine,
    BacktestConfig,
    ParameterOptimizer,
    WalkForwardAnalyzer,
    MonteCarloSimulator,
    TailRiskAnalyzer,
    CLVTracker,
    BlackSwanSimulator,
)
from polytrader.backtest.reporting import generate_html_report
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class AgentBacktestWorkflow:
    """Standardized backtesting workflow for agents."""

    def __init__(self, agent_id: int, config_path: Optional[str] = None):
        """Initialize workflow.

        Args:
            agent_id: Agent ID (1-6).
            config_path: Path to agent config file (optional).
        """
        self.agent_id = agent_id
        self.agent_names = {
            1: "Value Hunter",
            2: "Sentiment Trader",
            3: "Arbitrage Specialist",
            4: "Information Edge",
            5: "Timing Master",
            6: "Market Maker",
        }
        self.agent_name = self.agent_names.get(agent_id, f"Agent {agent_id}")

        # Load config
        if config_path:
            with open(config_path) as f:
                self.config_data = yaml.safe_load(f)
        else:
            # Use default template
            default_path = Path(__file__).parent.parent / "config" / "backtest_templates" / f"agent_{agent_id:02d}_config.yaml"
            if default_path.exists():
                with open(default_path) as f:
                    self.config_data = yaml.safe_load(f)
            else:
                self.config_data = {}

        self.registry = get_default_registry()
        self.output_dir = Path.home() / ".polytrader" / f"agent_{agent_id:02d}"
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def run_full_analysis(
        self,
        strategy_names: list[str],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal = Decimal("10000"),
    ) -> dict:
        """Run complete analysis workflow.

        Args:
            strategy_names: List of strategy names to test.
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Initial capital.

        Returns:
            Dictionary with all analysis results.
        """
        results = {
            "agent_id": self.agent_id,
            "agent_name": self.agent_name,
            "strategies": strategy_names,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }

        print(f"\n{'='*80}")
        print(f"AGENT {self.agent_id:02d} - {self.agent_name.upper()} - FULL ANALYSIS WORKFLOW")
        print(f"{'='*80}\n")

        # Step 1: Baseline backtest
        print("Step 1: Running baseline backtest...")
        baseline_results = []
        for strategy_name in strategy_names:
            try:
                strategy = self.registry.create_instance(strategy_name)
                result = self._run_backtest(strategy, start_date, end_date, initial_capital)
                baseline_results.append(result)
                print(f"   ✅ {strategy_name}: Sharpe={result.sharpe_ratio:.2f}, Return={result.total_return_pct:.2f}%")
            except Exception as e:
                print(f"   ❌ {strategy_name}: {e}")
                logger.error("baseline_backtest_failed", strategy=strategy_name, error=str(e))

        if not baseline_results:
            print("❌ No baseline results - cannot continue")
            return results

        results["baseline"] = baseline_results
        print()

        # Step 2: Parameter optimization (if enabled)
        if self.config_data.get("parameter_optimization", {}).get("enabled", False):
            print("Step 2: Optimizing parameters...")
            # Skip for quickstart - would take too long
            print("   ⏭️  Skipped (run separately for optimization)")
            print()

        # Step 3: Walk-forward validation
        if self.config_data.get("walk_forward", {}).get("enabled", False):
            print("Step 3: Walk-forward validation...")
            wf_results = []
            for strategy_name in strategy_names[:1]:  # Just first strategy for quickstart
                try:
                    strategy = self.registry.create_instance(strategy_name)
                    wf_result = self._run_walk_forward(strategy, start_date, end_date, initial_capital)
                    wf_results.append(wf_result)
                    print(f"   ✅ {strategy_name}: Overfitting score={wf_result.overfitting_score:.2f}")
                except Exception as e:
                    print(f"   ❌ {strategy_name}: {e}")
            
            results["walk_forward"] = wf_results
            print()

        # Step 4: Tail risk assessment
        if self.config_data.get("risk_assessment", {}).get("tail_risk_analysis", False):
            print("Step 4: Tail risk assessment...")
            for idx, result in enumerate(baseline_results[:1]):  # Just first result
                tail_analyzer = TailRiskAnalyzer()
                tail_metrics = tail_analyzer.calculate_tail_risk_metrics(result)
                print(f"   ✅ Tail Index: {tail_metrics.tail_index:.2f}, VaR(99.9%): ${tail_metrics.var_999:,.2f}")
                results["tail_risk"] = tail_metrics
            print()

        # Step 5: CLV analysis
        print("Step 5: CLV analysis (edge detection)...")
        clv_tracker = CLVTracker()
        for idx, result in enumerate(baseline_results):
            clv_metrics = clv_tracker.calculate_clv_metrics(result)
            edge_status = "✅ HAS EDGE" if clv_metrics.avg_clv > 0 else "⚠️  NO EDGE"
            print(f"   {edge_status} - {strategy_names[idx]}: CLV={clv_metrics.avg_clv:.2%}")
            
        results["clv"] = [clv_tracker.calculate_clv_metrics(r) for r in baseline_results]
        print()

        # Step 6: Generate report
        print("Step 6: Generating comprehensive report...")
        report_path = self.output_dir / f"full_analysis_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
        
        # Generate HTML for best result
        if baseline_results:
            best_result = max(baseline_results, key=lambda r: r.sharpe_ratio)
            generate_html_report(best_result, str(report_path))
            print(f"   ✅ Report: {report_path}\n")

        # Summary
        print(f"{'='*80}")
        print(f"WORKFLOW COMPLETE - AGENT {self.agent_id:02d}")
        print(f"{'='*80}")
        print(f"\nBest Strategy: {strategy_names[baseline_results.index(best_result)]}")
        print(f"  Sharpe: {best_result.sharpe_ratio:.2f}")
        print(f"  Return: {best_result.total_return_pct:.2f}%")
        print(f"  Win Rate: {best_result.win_rate:.2%}")
        print(f"\nFull report: {report_path}\n")

        return results

    def _run_backtest(self, strategy, start_date, end_date, initial_capital):
        """Run a single backtest."""
        # Build Kelly config from settings
        kelly_config_data = self.config_data.get("kelly_config", {})
        kelly_config = KellyConfig(
            base_fraction=kelly_config_data.get("base_fraction", 0.25),
            max_bet_fraction=kelly_config_data.get("max_bet_fraction", 0.10),
            max_total_exposure=kelly_config_data.get("max_total_exposure", 0.20),
        )

        # Build backtest config
        bt_config_data = self.config_data.get("backtest", {})
        config = BacktestConfig(
            slippage_bps=bt_config_data.get("slippage_bps", 10),
            fee_rate=Decimal(str(bt_config_data.get("fee_rate", 0.025))),
            gas_fee_per_trade=Decimal(str(bt_config_data.get("gas_fee_per_trade", 0.05))),
            kelly_config=kelly_config,
        )

        engine = BacktestEngine(config=config)
        return engine.run_backtest([strategy], start_date, end_date, initial_capital)

    def _run_walk_forward(self, strategy, start_date, end_date, initial_capital):
        """Run walk-forward validation."""
        wf_config = self.config_data.get("walk_forward", {})
        train_hours = wf_config.get("train_period_hours", 24)
        test_hours = wf_config.get("test_period_hours", 12)
        step_hours = wf_config.get("step_size_hours", 6)

        analyzer = WalkForwardAnalyzer()
        return analyzer.run_walk_forward(
            strategies=[strategy],
            start_date=start_date,
            end_date=end_date,
            train_period=timedelta(hours=train_hours),
            test_period=timedelta(hours=test_hours),
            step_size=timedelta(hours=step_hours),
            initial_capital=initial_capital,
        )


def main():
    """Main function."""
    import argparse

    parser = argparse.ArgumentParser(description="Agent backtest workflow")
    parser.add_argument("--agent-id", type=int, required=True, choices=[1,2,3,4,5,6])
    parser.add_argument("--strategies", type=str, help="Comma-separated strategy names")
    parser.add_argument("--config", type=str, help="Path to agent config file")
    parser.add_argument("--start", type=str, default="2026-01-17")
    parser.add_argument("--end", type=str, default="2026-01-19")

    args = parser.parse_args()

    workflow = AgentBacktestWorkflow(args.agent_id, args.config)

    # Get strategies
    if args.strategies:
        strategy_names = [s.strip() for s in args.strategies.split(",")]
    else:
        # Use strategies from config
        strategy_names = workflow.config_data.get("strategies", [])

    if not strategy_names:
        print("❌ No strategies specified")
        sys.exit(1)

    start_date = datetime.fromisoformat(args.start)
    end_date = datetime.fromisoformat(args.end)

    workflow.run_full_analysis(strategy_names, start_date, end_date)


if __name__ == "__main__":
    main()
