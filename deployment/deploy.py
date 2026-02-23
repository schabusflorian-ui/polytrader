#!/usr/bin/env python3
"""
Master Deployment Script - Week 1-2.

Orchestrates shadow mode (Week 1) and paper trading (Week 2) deployment.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import yaml

from polytrader.data.storage.database import Database
from polytrader.core.logging import get_logger
from polytrader.portfolio import HRPTradePlanner
from polytrader.signals.polymarket.trade_planner import TradePlanner

# Import deployment modules
sys.path.insert(0, str(Path(__file__).parent.parent))
from deployment.comparison_analyzer import ComparisonAnalyzer
from deployment.paper_trading import PaperTradingSimulator
from deployment.shadow_mode import ShadowModeRunner

logger = get_logger(__name__)


class DeploymentOrchestrator:
    """Orchestrates HRP deployment across phases."""
    
    def __init__(self, config_path: str = "deployment/config.yaml"):
        """Initialize deployment orchestrator.
        
        Args:
            config_path: Path to deployment configuration.
        """
        self.config_path = config_path
        self.config = self._load_config()
        
        # Initialize database (optional for Week 1-2)
        try:
            from polytrader.core.config import get_settings
            settings = get_settings()
            self.database = Database(database_url=settings.database_url)
        except Exception as e:
            logger.warning("database_init_failed", error=str(e))
            # For Week 1-2, database is optional (can use mock data)
            self.database = None
        
        # Initialize planners
        self.baseline_planner = None
        self.hrp_planner = None
        
        # Phase runners
        self.shadow_runner = None
        self.paper_simulator = None
    
    def _load_config(self) -> dict:
        """Load deployment configuration."""
        with open(self.config_path, 'r') as f:
            return yaml.safe_load(f)
    
    async def initialize(self):
        """Initialize planners and runners."""
        logger.info("deployment_initializing", config=self.config_path)
        
        # Check if database available
        if self.database is None:
            logger.warning("database_unavailable", message="Running in demo mode without database")
        
        # Initialize baseline planner
        if self.config['baseline']['enabled'] and self.database:
            try:
                self.baseline_planner = TradePlanner(database=self.database)
                logger.info("baseline_planner_initialized")
            except Exception as e:
                logger.warning("baseline_planner_init_failed", error=str(e))
                self.baseline_planner = None
        
        # Initialize HRP planner (with Agent 08 entry timing when enabled)
        if self.config['hrp']['enabled']:
            hrp_config_path = self.config['hrp']['config_path']
            try:
                # Load HRP config file
                import yaml
                with open(hrp_config_path, 'r') as f:
                    hrp_config = yaml.safe_load(f)
                
                entry_timing_optimizer = None
                try:
                    from polytrader.core.config import get_settings
                    settings = get_settings()
                    use_timing = getattr(settings, 'use_entry_timing_optimizer', False) and not (
                        getattr(settings, 'paper_trading', True) and getattr(settings, 'paper_disable_entry_timing_optimizer', False)
                    )
                    if use_timing:
                        from polytrader.signals.polymarket.entry_timing_optimizer import EntryTimingOptimizer
                        kwargs = {}
                        if getattr(settings, 'agent_08_weak_signal_threshold', None) is not None:
                            kwargs['weak_signal_threshold'] = settings.agent_08_weak_signal_threshold
                        if getattr(settings, 'agent_08_near_expiry_hours', None) is not None:
                            kwargs['near_expiry_hours'] = settings.agent_08_near_expiry_hours
                        if getattr(settings, 'agent_08_strong_signal_early_enter', None) is not None:
                            kwargs['strong_signal_early_enter_threshold'] = settings.agent_08_strong_signal_early_enter
                        entry_timing_optimizer = EntryTimingOptimizer(**kwargs)
                        logger.info("agent_08_entry_timing_enabled_for_paper_trading")
                except Exception as e:
                    logger.debug("agent_08_entry_timing_skip", error=str(e))
                
                self.hrp_planner = HRPTradePlanner(
                    database=self.database,
                    enable_hrp=True,
                    hrp_config=hrp_config.get('portfolio_optimization', {}),
                    entry_timing_optimizer=entry_timing_optimizer,
                )
                logger.info("hrp_planner_initialized", config=hrp_config_path)
            except Exception as e:
                logger.warning("hrp_planner_init_failed", error=str(e))
                self.hrp_planner = None
        
        # Initialize shadow mode runner
        if self.config['deployment']['shadow_mode']['enabled']:
            output_file = self.config['deployment']['shadow_mode']['output_file']
            self.shadow_runner = ShadowModeRunner(
                baseline_planner=self.baseline_planner,
                hrp_planner=self.hrp_planner,
                output_file=output_file,
            )
            logger.info("shadow_mode_runner_initialized", output=output_file)
        
        # Initialize paper trading simulator
        if self.config['deployment']['paper_trading']['enabled']:
            starting_bankroll = Decimal(str(self.config['deployment']['paper_trading']['starting_bankroll']))
            output_file = self.config['deployment']['paper_trading']['output_file']
            self.paper_simulator = PaperTradingSimulator(
                hrp_planner=self.hrp_planner,
                starting_bankroll=starting_bankroll,
                output_file=output_file,
            )
            logger.info("paper_trading_simulator_initialized", bankroll=float(starting_bankroll))
    
    async def run_shadow_mode(self, n_runs: int = 5):
        """Run shadow mode comparisons.
        
        Args:
            n_runs: Number of comparison runs to execute.
        """
        if not self.shadow_runner:
            logger.error("shadow_mode_runner_not_initialized")
            print("\n❌ Shadow mode runner not initialized")
            print("   This likely means database connection failed")
            print("   Running demo mode instead...\n")
            # Run demo instead
            import subprocess
            subprocess.run(["python3", "deployment/demo_deployment.py"])
            return False
        
        logger.info("shadow_mode_starting", n_runs=n_runs)
        print(f"\n{'='*70}")
        print("WEEK 1: SHADOW MODE DEPLOYMENT")
        print(f"{'='*70}\n")
        print(f"Running {n_runs} shadow mode comparisons...\n")
        
        # Run comparisons
        for i in range(n_runs):
            print(f"Comparison {i+1}/{n_runs}...")
            
            comparison = await self.shadow_runner.run_shadow_comparison(
                account_equity=Decimal("10000"),
                max_trades=10,
                min_signal_strength=0.6,
            )
            
            print(f"  Baseline: {comparison.baseline_n_orders} orders, ${comparison.baseline_total_size}")
            print(f"  HRP:      {comparison.hrp_n_orders} orders, ${comparison.hrp_total_size}")
            print(f"  Diff:     {comparison.size_difference_pct:+.1%}\n")
        
        # Analyze results
        print("\nAnalyzing shadow mode results...\n")
        analyzer = ComparisonAnalyzer(
            input_file=self.config['deployment']['shadow_mode']['output_file']
        )
        analyzer.load_comparisons()
        insights = analyzer.analyze()
        analyzer.print_report(insights)
        
        # Check success criteria
        criteria = self.config['success_criteria']['shadow_mode']
        ready = self._check_shadow_mode_criteria(insights, criteria)
        
        if ready:
            print("\n✅ Shadow mode validation PASSED!")
            print("   Ready to proceed to Week 2: Paper Trading")
        else:
            print("\n❌ Shadow mode validation FAILED")
            print("   Address concerns before proceeding to paper trading")
        
        return ready
    
    def _check_shadow_mode_criteria(self, insights, criteria) -> bool:
        """Check if shadow mode meets success criteria."""
        checks = []
        
        # Min comparisons
        if insights.n_comparisons >= criteria['min_comparisons']:
            checks.append(True)
            print(f"  ✓ Comparisons: {insights.n_comparisons} >= {criteria['min_comparisons']}")
        else:
            checks.append(False)
            print(f"  ✗ Comparisons: {insights.n_comparisons} < {criteria['min_comparisons']}")
        
        # Category violations
        if insights.category_violations <= criteria['max_category_violations']:
            checks.append(True)
            print(f"  ✓ Category violations: {insights.category_violations} <= {criteria['max_category_violations']}")
        else:
            checks.append(False)
            print(f"  ✗ Category violations: {insights.category_violations} > {criteria['max_category_violations']}")
        
        # Optimization failures
        failure_rate = insights.optimization_failures / insights.n_comparisons
        if failure_rate <= criteria['max_optimization_failure_rate']:
            checks.append(True)
            print(f"  ✓ Optimization failure rate: {failure_rate:.1%} <= {criteria['max_optimization_failure_rate']:.1%}")
        else:
            checks.append(False)
            print(f"  ✗ Optimization failure rate: {failure_rate:.1%} > {criteria['max_optimization_failure_rate']:.1%}")
        
        # Max weight
        if insights.avg_max_weight and insights.avg_max_weight <= criteria['max_avg_max_weight']:
            checks.append(True)
            print(f"  ✓ Avg max weight: {insights.avg_max_weight:.1%} <= {criteria['max_avg_max_weight']:.1%}")
        elif insights.avg_max_weight is None:
            checks.append(True)
            print(f"  ✓ Avg max weight: N/A (no data)")
        else:
            checks.append(False)
            print(f"  ✗ Avg max weight: {insights.avg_max_weight:.1%} > {criteria['max_avg_max_weight']:.1%}")
        
        return all(checks)
    
    async def run_paper_trading(self, n_days: int = 5):
        """Run paper trading simulation.
        
        Args:
            n_days: Number of trading days to simulate.
        """
        if not self.paper_simulator:
            raise RuntimeError("Paper trading simulator not initialized")
        
        logger.info("paper_trading_starting", n_days=n_days)
        print(f"\n{'='*70}")
        print("WEEK 2: PAPER TRADING DEPLOYMENT")
        print(f"{'='*70}\n")
        print(f"Simulating {n_days} trading days...\n")
        
        # Simulate trading days
        for day in range(n_days):
            print(f"Day {day+1}/{n_days}...")
            
            # Simulate prices (in production, would fetch from markets)
            current_prices = {
                f"market_{i}": Decimal("0.5")
                for i in range(20)
            }
            
            summary = await self.paper_simulator.run_trading_day(
                current_prices=current_prices,
                max_trades=self.config['deployment']['paper_trading']['max_trades_per_day'],
                min_signal_strength=self.config['deployment']['paper_trading']['min_signal_strength'],
            )
            
            print(f"  Equity: ${summary['equity']:,.2f}")
            print(f"  Positions: {summary['n_positions']}")
            print(f"  Orders: {summary['n_orders']}\n")
        
        # Performance report
        print("\nCalculating performance...\n")
        perf = self.paper_simulator.calculate_performance()
        self.paper_simulator.print_performance_report(perf)
        
        # Check success criteria
        criteria = self.config['success_criteria']['paper_trading']
        ready = self._check_paper_trading_criteria(perf, criteria)
        
        if ready:
            print("\n✅ Paper trading validation PASSED!")
            print("   Ready to proceed to Week 3: Limited Live Deployment")
        else:
            print("\n❌ Paper trading validation FAILED")
            print("   Review results before proceeding to live trading")
        
        return ready
    
    def _check_paper_trading_criteria(self, perf, criteria) -> bool:
        """Check if paper trading meets success criteria."""
        checks = []
        
        # Min days
        if perf.n_days >= criteria['min_days']:
            checks.append(True)
            print(f"  ✓ Trading days: {perf.n_days} >= {criteria['min_days']}")
        else:
            checks.append(False)
            print(f"  ✗ Trading days: {perf.n_days} < {criteria['min_days']}")
        
        # Return
        if perf.total_return_pct >= criteria['min_return_pct']:
            checks.append(True)
            print(f"  ✓ Return: {perf.total_return_pct:+.2%} >= {criteria['min_return_pct']:+.2%}")
        else:
            checks.append(False)
            print(f"  ✗ Return: {perf.total_return_pct:+.2%} < {criteria['min_return_pct']:+.2%}")
        
        # Drawdown
        if perf.max_drawdown_pct <= criteria['max_drawdown_pct']:
            checks.append(True)
            print(f"  ✓ Max drawdown: {perf.max_drawdown_pct:.2%} <= {criteria['max_drawdown_pct']:.2%}")
        else:
            checks.append(False)
            print(f"  ✗ Max drawdown: {perf.max_drawdown_pct:.2%} > {criteria['max_drawdown_pct']:.2%}")
        
        # Category violations
        if perf.category_violations <= criteria['max_category_violations']:
            checks.append(True)
            print(f"  ✓ Category violations: {perf.category_violations} <= {criteria['max_category_violations']}")
        else:
            checks.append(False)
            print(f"  ✗ Category violations: {perf.category_violations} > {criteria['max_category_violations']}")
        
        # Sharpe ratio
        if perf.sharpe_ratio is None or perf.sharpe_ratio >= criteria['min_sharpe_ratio']:
            checks.append(True)
            print(f"  ✓ Sharpe ratio: {perf.sharpe_ratio:.2f if perf.sharpe_ratio else 'N/A'} >= {criteria['min_sharpe_ratio']:.2f}")
        else:
            checks.append(False)
            print(f"  ✗ Sharpe ratio: {perf.sharpe_ratio:.2f} < {criteria['min_sharpe_ratio']:.2f}")
        
        return all(checks)
    
    async def run_week1_week2(self):
        """Run complete Week 1-2 deployment."""
        print("\n" + "="*70)
        print("HRP DEPLOYMENT: WEEK 1-2")
        print("="*70 + "\n")
        
        # Initialize
        await self.initialize()
        
        # Week 1: Shadow Mode
        shadow_passed = await self.run_shadow_mode(n_runs=5)
        
        if not shadow_passed:
            print("\n❌ Shadow mode validation failed. Fix issues before continuing.")
            return False
        
        # Week 2: Paper Trading
        paper_passed = await self.run_paper_trading(n_days=5)
        
        if not paper_passed:
            print("\n❌ Paper trading validation failed. Review results before continuing.")
            return False
        
        # Success!
        print("\n" + "="*70)
        print("✅ WEEK 1-2 DEPLOYMENT COMPLETE!")
        print("="*70)
        print("\nNext Steps:")
        print("  1. Review all reports and metrics")
        print("  2. Update deployment/config.yaml to enable limited_live")
        print("  3. Proceed to Week 3: Limited Live Deployment (25% capital)")
        print("="*70 + "\n")
        
        return True


# CLI
async def main():
    parser = argparse.ArgumentParser(description="HRP Deployment - Week 1-2")
    parser.add_argument(
        "--phase",
        choices=["shadow", "paper", "full"],
        default="full",
        help="Deployment phase to run"
    )
    parser.add_argument(
        "--config",
        default="deployment/config.yaml",
        help="Path to deployment configuration"
    )
    parser.add_argument(
        "--runs",
        type=int,
        default=5,
        help="Number of runs (shadow mode comparisons or paper trading days)"
    )
    
    args = parser.parse_args()
    
    # Initialize orchestrator
    orchestrator = DeploymentOrchestrator(config_path=args.config)
    await orchestrator.initialize()
    
    # Run requested phase
    if args.phase == "shadow":
        await orchestrator.run_shadow_mode(n_runs=args.runs)
    elif args.phase == "paper":
        await orchestrator.run_paper_trading(n_days=args.runs)
    elif args.phase == "full":
        await orchestrator.run_week1_week2()


if __name__ == "__main__":
    asyncio.run(main())
