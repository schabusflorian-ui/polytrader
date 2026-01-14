"""Command-line interface for PolyTrader."""

import asyncio
from decimal import Decimal
from pathlib import Path

import click
import structlog
import yaml

from polytrader import (
    BacktestConfig,
    BacktestEngine,
    MomentumStrategy,
    Orchestrator,
    OrchestratorConfig,
    PaperExchange,
    PolymarketExchange,
)
from polytrader.core import Market, MarketStatus, Quote
from polytrader.risk import RiskLimits


# Configure logging
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.dev.ConsoleRenderer(),
    ],
    wrapper_class=structlog.stdlib.BoundLogger,
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

log = structlog.get_logger()


@click.group()
@click.version_option(version="0.1.0")
def main() -> None:
    """PolyTrader - Prediction market trading platform."""
    pass


@main.command()
@click.option("--config", "-c", type=click.Path(exists=True), help="Config file path")
@click.option("--balance", "-b", type=float, default=10000, help="Initial balance")
def paper(config: str | None, balance: float) -> None:
    """Run paper trading."""
    click.echo("Starting paper trading...")

    async def run_paper() -> None:
        # Create exchange
        exchange = PaperExchange(
            initial_balance=Decimal(str(balance)),
            fee_rate=Decimal("0.001"),
        )

        # Add sample market for testing
        sample_market = Market(
            id="sample-market",
            exchange="paper",
            question="Will this work?",
            status=MarketStatus.OPEN,
        )
        exchange.add_market(sample_market)

        # Create strategy
        strategy = MomentumStrategy()

        # Create orchestrator
        orchestrator = Orchestrator(
            exchange=exchange,
            strategies=[strategy],
            config=OrchestratorConfig(
                poll_interval=1.0,
                persist_quotes=False,
                persist_trades=True,
            ),
        )

        click.echo(f"Paper trading with ${balance} initial balance")
        click.echo("Press Ctrl+C to stop")

        try:
            await orchestrator.run()
        except KeyboardInterrupt:
            click.echo("\nStopping...")

    asyncio.run(run_paper())


@main.command()
@click.option("--strategy", "-s", default="momentum", help="Strategy name")
@click.option("--balance", "-b", type=float, default=10000, help="Initial balance")
@click.option("--output", "-o", type=click.Path(), help="Output file for results")
def backtest(strategy: str, balance: float, output: str | None) -> None:
    """Run backtest on historical data."""
    click.echo(f"Running backtest with {strategy} strategy...")

    async def run_backtest() -> None:
        # Create backtest engine
        config = BacktestConfig(
            initial_balance=Decimal(str(balance)),
            fee_rate=Decimal("0.001"),
            slippage=Decimal("0.001"),
        )
        engine = BacktestEngine(config)

        # Add sample market
        market = Market(
            id="test-market",
            exchange="backtest",
            question="Test market",
            status=MarketStatus.OPEN,
        )
        engine.add_market(market)

        # Generate sample data for testing
        from datetime import datetime, timedelta, UTC
        import random

        base_time = datetime.now(UTC) - timedelta(days=30)
        price = Decimal("0.5")

        for i in range(30 * 24):  # 30 days of hourly data
            # Random walk price
            change = Decimal(str(random.uniform(-0.02, 0.02)))
            price = max(Decimal("0.01"), min(Decimal("0.99"), price + change))

            quote = Quote(
                market_id="test-market",
                timestamp=base_time + timedelta(hours=i),
                bid=price - Decimal("0.01"),
                ask=price + Decimal("0.01"),
                last=price,
            )
            engine.add_quote(quote)

        # Add strategy
        if strategy == "momentum":
            engine.add_strategy(MomentumStrategy())
        else:
            click.echo(f"Unknown strategy: {strategy}")
            return

        # Run backtest
        result = await engine.run()

        # Print results
        click.echo("\n=== Backtest Results ===")
        click.echo(f"Period: {result.start_time} to {result.end_time}")
        click.echo(f"Initial Balance: ${result.initial_balance}")
        click.echo(f"Final Balance: ${result.final_balance}")
        click.echo(f"Total Return: {result.return_pct:.2%}")
        click.echo(f"Total Trades: {result.total_trades}")
        click.echo(f"Win Rate: {result.win_rate:.2%}")
        click.echo(f"Max Drawdown: {result.max_drawdown:.2%}")
        if result.sharpe_ratio:
            click.echo(f"Sharpe Ratio: {result.sharpe_ratio}")

        # Save to file if requested
        if output:
            import json
            with open(output, "w") as f:
                json.dump(result.to_dict(), f, indent=2)
            click.echo(f"\nResults saved to {output}")

    asyncio.run(run_backtest())


@main.command()
@click.option("--api-key", envvar="POLYMARKET_API_KEY", help="Polymarket API key")
@click.option("--api-secret", envvar="POLYMARKET_API_SECRET", help="Polymarket API secret")
@click.option("--passphrase", envvar="POLYMARKET_PASSPHRASE", help="Polymarket passphrase")
def live(api_key: str | None, api_secret: str | None, passphrase: str | None) -> None:
    """Run live trading (requires API credentials)."""
    if not all([api_key, api_secret, passphrase]):
        click.echo("Error: API credentials required for live trading")
        click.echo("Set POLYMARKET_API_KEY, POLYMARKET_API_SECRET, and POLYMARKET_PASSPHRASE")
        return

    click.echo("Starting live trading...")
    click.echo("WARNING: This will execute real trades!")

    if not click.confirm("Are you sure you want to continue?"):
        return

    async def run_live() -> None:
        exchange = PolymarketExchange(
            api_key=api_key,
            api_secret=api_secret,
            passphrase=passphrase,
        )

        strategy = MomentumStrategy()

        orchestrator = Orchestrator(
            exchange=exchange,
            strategies=[strategy],
            config=OrchestratorConfig(
                poll_interval=5.0,
                persist_quotes=True,
                persist_trades=True,
            ),
        )

        try:
            await orchestrator.run()
        except KeyboardInterrupt:
            click.echo("\nStopping...")

    asyncio.run(run_live())


@main.command()
def status() -> None:
    """Show system status."""
    click.echo("PolyTrader Status")
    click.echo("-" * 40)
    click.echo("Version: 0.1.0")
    click.echo("Exchanges: Polymarket, Paper")
    click.echo("Strategies: Momentum, MeanReversion")


if __name__ == "__main__":
    main()
