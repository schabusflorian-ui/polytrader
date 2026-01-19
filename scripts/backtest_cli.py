#!/usr/bin/env python3
"""
CLI tool for running backtests.

Usage:
    python scripts/backtest_cli.py run --strategy MyStrategy --start 2024-01-01 --end 2024-12-31
    python scripts/backtest_cli.py list-strategies
    python scripts/backtest_cli.py view <result_id>
    python scripts/backtest_cli.py export <result_id> --format json --output result.json
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import click
from datetime import datetime
from decimal import Decimal

from polytrader.backtest.cli import BacktestCLI


@click.group()
def cli():
    """Polytrader backtesting CLI."""
    pass


@cli.group()
def backtest():
    """Backtest commands."""
    pass


@backtest.command()
@click.option("--strategy", required=True, help="Strategy name")
@click.option("--start", required=True, type=click.DateTime(formats=["%Y-%m-%d"]), help="Start date (YYYY-MM-DD)")
@click.option("--end", required=True, type=click.DateTime(formats=["%Y-%m-%d"]), help="End date (YYYY-MM-DD)")
@click.option("--capital", default=10000, type=float, help="Initial capital")
@click.option("--config", type=click.Path(exists=True), help="Config file path (YAML/JSON)")
def run(strategy, start, end, capital, config):
    """Run a backtest."""
    try:
        cli_handler = BacktestCLI()
        result_id = cli_handler.run_backtest(
            strategy_name=strategy,
            start_date=start,
            end_date=end,
            initial_capital=Decimal(str(capital)),
            config_path=config,
        )
        click.echo(f"\n✓ Backtest completed with result ID: {result_id}")
    except Exception as e:
        click.echo(f"✗ Error: {e}", err=True)
        sys.exit(1)


@backtest.command("list-strategies")
def list_strategies():
    """List all available strategies."""
    try:
        cli_handler = BacktestCLI()
        strategies = cli_handler.list_strategies()
        
        if not strategies:
            click.echo("No strategies registered.")
            return
        
        click.echo("Available strategies:")
        for strategy in strategies:
            click.echo(f"  - {strategy}")
    except Exception as e:
        click.echo(f"✗ Error: {e}", err=True)
        sys.exit(1)


@backtest.command()
@click.argument("result_id")
def view(result_id):
    """View a backtest result."""
    try:
        cli_handler = BacktestCLI()
        result = cli_handler.view_result(result_id)
        
        click.echo(f"\nBacktest Result: {result_id}")
        click.echo(f"Strategy: {result.get('strategy_name', 'N/A')}")
        click.echo(f"Period: {result.get('start_date', 'N/A')} to {result.get('end_date', 'N/A')}")
        click.echo(f"\nPerformance Metrics:")
        click.echo(f"  Total Return: {result.get('total_return_pct', 0):.2f}%")
        click.echo(f"  Sharpe Ratio: {result.get('sharpe_ratio', 0):.2f}")
        click.echo(f"  Sortino Ratio: {result.get('sortino_ratio', 0):.2f}")
        click.echo(f"  Max Drawdown: {result.get('max_drawdown_pct', 0):.2f}%")
        click.echo(f"  Win Rate: {result.get('win_rate', 0):.2%}")
        click.echo(f"  Total Trades: {result.get('total_trades', 0)}")
    except FileNotFoundError as e:
        click.echo(f"✗ Error: {e}", err=True)
        sys.exit(1)
    except Exception as e:
        click.echo(f"✗ Error: {e}", err=True)
        sys.exit(1)


@backtest.command()
@click.argument("result_id")
@click.option("--format", "export_format", default="json", type=click.Choice(["json", "csv", "html"]), help="Export format")
@click.option("--output", type=click.Path(), help="Output file path")
def export(result_id, export_format, output):
    """Export a backtest result."""
    try:
        cli_handler = BacktestCLI()
        
        if not output:
            # Generate default output path
            from pathlib import Path
            output = f"{result_id}.{export_format}"
        
        cli_handler.export_result(result_id, output, export_format)
        click.echo(f"✓ Result exported to: {output}")
    except FileNotFoundError as e:
        click.echo(f"✗ Error: {e}", err=True)
        sys.exit(1)
    except Exception as e:
        click.echo(f"✗ Error: {e}", err=True)
        sys.exit(1)


@backtest.command()
@click.option("--results", required=True, help="Comma-separated list of result IDs")
@click.option("--output", type=click.Path(), help="Output file path for comparison report")
def compare(results, output):
    """Compare multiple backtest results."""
    try:
        cli_handler = BacktestCLI()
        result_ids = [r.strip() for r in results.split(",")]
        
        comparison = cli_handler.compare_results(result_ids)
        
        # Display summary
        summary = comparison.get_summary()
        click.echo(f"\nStrategy Comparison Summary:")
        click.echo(f"  Number of strategies: {summary['num_strategies']}")
        if summary.get("best_by_sharpe"):
            click.echo(f"  Best by Sharpe: {summary['best_by_sharpe'][0]} ({summary['best_by_sharpe'][1]:.2f})")
        if summary.get("best_by_return"):
            click.echo(f"  Best by Return: {summary['best_by_return'][0]} ({summary['best_by_return'][1]:.2f}%)")
        
        # Display rankings
        click.echo(f"\nRankings by Sharpe Ratio:")
        for rank, (strategy, value) in enumerate(comparison.rankings.get("sharpe_ratio", [])[:5], 1):
            click.echo(f"  {rank}. {strategy}: {value:.2f}")
        
        # Generate comparison chart if matplotlib available
        if output:
            try:
                from polytrader.backtest.reporting import plot_strategy_comparison
                import matplotlib.pyplot as plt
                
                fig = plot_strategy_comparison(comparison)
                if fig:
                    fig.savefig(output, dpi=150, bbox_inches="tight")
                    click.echo(f"\n✓ Comparison chart saved to: {output}")
                    plt.close(fig)
            except ImportError:
                click.echo("Note: matplotlib not available, skipping chart generation")
        
    except FileNotFoundError as e:
        click.echo(f"✗ Error: {e}", err=True)
        sys.exit(1)
    except Exception as e:
        click.echo(f"✗ Error: {e}", err=True)
        sys.exit(1)


@backtest.command()
@click.option("--strategies", required=True, help="Comma-separated list of strategy names")
@click.option("--start", required=True, type=click.DateTime(formats=["%Y-%m-%d"]), help="Start date (YYYY-MM-DD)")
@click.option("--end", required=True, type=click.DateTime(formats=["%Y-%m-%d"]), help="End date (YYYY-MM-DD)")
@click.option("--capital", default=10000, type=float, help="Initial capital")
@click.option("--config", type=click.Path(exists=True), help="Batch config file path (YAML/JSON)")
@click.option("--output", type=click.Path(), help="Output file path for summary report")
@click.option("--parallel/--no-parallel", default=True, help="Run in parallel")
def batch(strategies, start, end, capital, config, output, parallel):
    """Run batch backtests on multiple strategies."""
    try:
        from polytrader.backtest.batch import BatchBacktestRunner, BatchBacktestConfig
        
        # Load config from file or create from CLI args
        if config:
            batch_config = BatchBacktestConfig.from_file(config)
        else:
            batch_config = BatchBacktestConfig(
                strategies=[s.strip() for s in strategies.split(",")],
                start_date=start,
                end_date=end,
                initial_capital=Decimal(str(capital)),
                parallel=parallel,
            )
        
        runner = BatchBacktestRunner()
        batch_result = runner.run_batch(batch_config)
        
        # Display summary
        summary = batch_result.summary
        click.echo(f"\nBatch Backtest Summary:")
        click.echo(f"  Completed: {summary.get('num_backtests', 0)} backtests")
        click.echo(f"  Average Return: {summary.get('avg_return', 0.0):.2f}%")
        click.echo(f"  Average Sharpe: {summary.get('avg_sharpe', 0.0):.2f}")
        click.echo(f"  Best Return: {summary.get('best_return', 0.0):.2f}%")
        click.echo(f"  Worst Return: {summary.get('worst_return', 0.0):.2f}%")
        
        # Generate summary report if output specified
        if output:
            runner.generate_summary_report(batch_result, output)
            click.echo(f"\n✓ Summary report saved to: {output}")
        
    except Exception as e:
        click.echo(f"✗ Error: {e}", err=True)
        sys.exit(1)


if __name__ == "__main__":
    cli()
