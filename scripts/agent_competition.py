#!/usr/bin/env python3
"""
Agent competition CLI.

Runs agent competitions, generates leaderboards, and manages capital allocation.
"""

from __future__ import annotations

import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import click
from polytrader.core.logging import setup_logging, get_logger
from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.agents.backtest_runner import AgentBacktestRunner, AgentBacktestConfig
from polytrader.agents.competition import AgentCompetition, CompetitionConfig
from polytrader.backtest.engine import BacktestConfig

setup_logging()
logger = get_logger(__name__)


@click.group()
def cli():
    """Agent competition CLI."""
    pass


@cli.command()
@click.option("--start", required=True, type=click.DateTime(formats=["%Y-%m-%d"]), help="Start date (YYYY-MM-DD)")
@click.option("--end", required=True, type=click.DateTime(formats=["%Y-%m-%d"]), help="End date (YYYY-MM-DD)")
@click.option("--capital", default=10000, type=float, help="Initial capital per agent")
@click.option("--agents", help="Comma-separated list of agent names (default: all)")
@click.option("--output", type=click.Path(), help="Output file for leaderboard (JSON)")
def run(start, end, capital, agents, output):
    """Run agent competition."""
    try:
        # Initialize registries
        agent_registry = AgentStrategyRegistry()
        competition = AgentCompetition()
        runner = AgentBacktestRunner(agent_registry=agent_registry, competition=competition)
        
        # Parse agent names
        agent_names = None
        if agents:
            agent_names = [a.strip() for a in agents.split(",")]
        
        # Create config
        config = AgentBacktestConfig(
            start_date=start,
            end_date=end,
            initial_capital=Decimal(str(capital)),
            agent_names=agent_names,
        )
        
        # Run competition
        click.echo(f"\nRunning agent competition...")
        click.echo(f"  Period: {start.date()} to {end.date()}")
        click.echo(f"  Capital per agent: ${capital:,.2f}")
        click.echo(f"  Agents: {len(agent_names) if agent_names else 'all'}\n")
        
        result = runner.run_all_agents(config)
        
        # Display leaderboard
        if result.leaderboard:
            click.echo("\n" + "=" * 80)
            click.echo("LEADERBOARD")
            click.echo("=" * 80)
            click.echo(f"\n{'Rank':<6} {'Agent':<30} {'Sharpe':<8} {'Return%':<10} {'Drawdown%':<12} {'Capital':<12}")
            click.echo("-" * 80)
            
            for ranking in result.leaderboard.rankings:
                click.echo(
                    f"{ranking.rank:<6} "
                    f"{ranking.agent_name:<30} "
                    f"{ranking.sharpe_ratio:<8.2f} "
                    f"{ranking.total_return:<10.2f} "
                    f"{ranking.max_drawdown:<12.2f} "
                    f"${ranking.capital_allocation:<12.2f}"
                )
            
            click.echo("\n" + "=" * 80)
            click.echo(f"\nTop Agent: {result.leaderboard.rankings[0].agent_name}")
            click.echo(f"Total Capital Allocated: ${result.leaderboard.total_capital:,.2f}")
        
        # Save to file if requested
        if output:
            import json
            leaderboard_data = {
                "competition_date": result.leaderboard.competition_date.isoformat(),
                "total_agents": result.leaderboard.total_agents,
                "total_capital": str(result.leaderboard.total_capital),
                "rankings": [
                    {
                        "agent_name": r.agent_name,
                        "rank": r.rank,
                        "sharpe_ratio": r.sharpe_ratio,
                        "max_drawdown": r.max_drawdown,
                        "alpha": r.alpha,
                        "win_rate": r.win_rate,
                        "profit_factor": r.profit_factor,
                        "total_return": r.total_return,
                        "total_score": r.total_score,
                        "capital_allocation": str(r.capital_allocation),
                        "capital_percentage": r.capital_percentage,
                    }
                    for r in result.leaderboard.rankings
                ],
            }
            
            with open(output, "w") as f:
                json.dump(leaderboard_data, f, indent=2)
            
            click.echo(f"\n✓ Leaderboard saved to: {output}")
        
    except Exception as e:
        click.echo(f"✗ Error: {e}", err=True)
        logger.exception("competition_failed")
        sys.exit(1)


@cli.command()
def list_agents():
    """List all registered agents."""
    try:
        agent_registry = AgentStrategyRegistry()
        agents = agent_registry.list_all_agents()
        
        if not agents:
            click.echo("No agents registered.")
            return
        
        click.echo("\nRegistered Agents:")
        click.echo("-" * 60)
        
        for agent_name in agents:
            metadata = agent_registry.get_agent_metadata(agent_name)
            if metadata:
                click.echo(f"\n{agent_name}:")
                click.echo(f"  Specialization: {metadata.specialization}")
                click.echo(f"  Strategies: {', '.join(metadata.strategy_names)}")
                if metadata.substrategies:
                    click.echo(f"  Substrategies: {', '.join(metadata.substrategies)}")
            else:
                click.echo(f"\n{agent_name}: (no metadata)")
        
        click.echo(f"\nTotal: {len(agents)} agents")
        
    except Exception as e:
        click.echo(f"✗ Error: {e}", err=True)
        sys.exit(1)


@cli.command()
@click.argument("agent_name")
def show_agent(agent_name):
    """Show details for a specific agent."""
    try:
        agent_registry = AgentStrategyRegistry()
        
        if not agent_registry.agent_exists(agent_name):
            click.echo(f"✗ Agent not found: {agent_name}")
            sys.exit(1)
        
        metadata = agent_registry.get_agent_metadata(agent_name)
        strategies = agent_registry.get_agent_strategies(agent_name)
        
        click.echo(f"\nAgent: {agent_name}")
        click.echo("=" * 60)
        click.echo(f"Description: {metadata.description}")
        click.echo(f"Specialization: {metadata.specialization}")
        click.echo(f"Version: {metadata.version}")
        click.echo(f"Strategies: {len(strategies)}")
        
        for i, strategy in enumerate(strategies, 1):
            click.echo(f"  {i}. {strategy.name} (v{strategy.version})")
        
        if metadata.substrategies:
            click.echo(f"\nSubstrategies: {len(metadata.substrategies)}")
            for substrategy in metadata.substrategies:
                click.echo(f"  - {substrategy}")
        
    except Exception as e:
        click.echo(f"✗ Error: {e}", err=True)
        sys.exit(1)


if __name__ == "__main__":
    cli()
