"""Command-line interface for PolyTrader."""

import asyncio
import functools
import logging
from decimal import Decimal
from pathlib import Path
from typing import Any

import click
import structlog
import yaml

from polytrader import (
    BacktestConfig,
    BacktestEngine,
    MomentumStrategy,
    MeanReversionStrategy,
    Orchestrator,
    OrchestratorConfig,
    PaperExchange,
    PolymarketExchange,
    SQLiteRepository,
)
from polytrader.core import Market, MarketStatus, Quote, ConfigError, ExchangeError
from polytrader.risk import RiskLimits


def configure_logging(level: str = "INFO", format: str = "console") -> None:
    """Configure structured logging."""
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO))

    if format == "json":
        processors = [
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ]
    else:
        processors = [
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer(),
        ]

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


# Default logging config
configure_logging()
log = structlog.get_logger()


def load_config(config_path: str | None) -> dict[str, Any]:
    """Load configuration from YAML file.

    Args:
        config_path: Path to config file, or None for defaults.

    Returns:
        Configuration dictionary.
    """
    if not config_path:
        return {}

    path = Path(config_path)
    if not path.exists():
        raise ConfigError(f"Config file not found: {config_path}")

    with open(path) as f:
        config = yaml.safe_load(f) or {}

    # Apply logging config if present
    logging_config = config.get("logging", {})
    configure_logging(
        level=logging_config.get("level", "INFO"),
        format=logging_config.get("format", "console"),
    )

    return config


def create_risk_limits(config: dict[str, Any]) -> RiskLimits:
    """Create RiskLimits from config dictionary."""
    risk_config = config.get("risk", {})
    return RiskLimits(
        max_position_size=Decimal(str(risk_config.get("max_position_size", 1000))),
        max_position_value=Decimal(str(risk_config.get("max_position_value", 10000))),
        max_positions=risk_config.get("max_positions", 10),
        max_order_size=Decimal(str(risk_config.get("max_order_size", 500))),
        max_order_value=Decimal(str(risk_config.get("max_order_value", 5000))),
        min_order_size=Decimal(str(risk_config.get("min_order_size", 1))),
        max_concentration=Decimal(str(risk_config.get("max_concentration", 0.25))),
        max_daily_drawdown=Decimal(str(risk_config.get("max_daily_drawdown", 0.05))),
        max_total_drawdown=Decimal(str(risk_config.get("max_total_drawdown", 0.20))),
        max_gross_exposure=Decimal(str(risk_config.get("max_gross_exposure", 1.5))),
    )


def create_orchestrator_config(config: dict[str, Any]) -> OrchestratorConfig:
    """Create OrchestratorConfig from config dictionary."""
    orch_config = config.get("orchestrator", {})
    data_config = config.get("data", {})

    return OrchestratorConfig(
        enabled=orch_config.get("enabled", True),
        poll_interval=orch_config.get("poll_interval", 1.0),
        max_signals_per_minute=orch_config.get("max_signals_per_minute", 60),
        risk_limits=create_risk_limits(config),
        db_path=data_config.get("db_path", "polytrader.db"),
        persist_quotes=data_config.get("persist_quotes", True),
        persist_trades=data_config.get("persist_trades", True),
        market_ids=config.get("markets", []),
    )


def handle_errors(func):
    """Decorator for consistent error handling in CLI commands."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except ConfigError as e:
            click.echo(f"Configuration error: {e}", err=True)
            raise SystemExit(1)
        except ExchangeError as e:
            click.echo(f"Exchange error: {e}", err=True)
            raise SystemExit(1)
        except KeyboardInterrupt:
            click.echo("\nOperation cancelled.")
            raise SystemExit(0)
        except Exception as e:
            log.exception("Unexpected error")
            click.echo(f"Error: {e}", err=True)
            raise SystemExit(1)
    return wrapper


@click.group()
@click.version_option(version="0.1.0")
def main() -> None:
    """PolyTrader - Prediction market trading platform."""
    pass


@main.command()
@click.option("--config", "-c", type=click.Path(exists=True), help="Config file path")
@click.option("--balance", "-b", type=float, default=10000, help="Initial balance")
@click.option("--strategy", "-s", default="momentum", help="Strategy: momentum, mean_reversion")
@handle_errors
def paper(config: str | None, balance: float, strategy: str) -> None:
    """Run paper trading."""
    click.echo("Starting paper trading...")

    # Load config
    cfg = load_config(config)
    paper_config = cfg.get("paper", {})

    async def run_paper() -> None:
        # Create exchange with config or CLI overrides
        initial_balance = Decimal(str(paper_config.get("initial_balance", balance)))
        fee_rate = Decimal(str(paper_config.get("fee_rate", "0.001")))
        slippage = Decimal(str(paper_config.get("slippage", "0.001")))

        exchange = PaperExchange(
            initial_balance=initial_balance,
            fee_rate=fee_rate,
            slippage=slippage,
        )

        # Add sample market for testing
        sample_market = Market(
            id="sample-market",
            exchange="paper",
            question="Sample prediction market",
            status=MarketStatus.OPEN,
        )
        exchange.add_market(sample_market)

        # Create strategy
        if strategy == "momentum":
            strat = MomentumStrategy()
        elif strategy == "mean_reversion":
            strat = MeanReversionStrategy()
        else:
            raise ConfigError(f"Unknown strategy: {strategy}")

        # Create orchestrator config
        orch_config = create_orchestrator_config(cfg)
        orch_config.persist_quotes = False  # Don't persist for paper by default

        orchestrator = Orchestrator(
            exchange=exchange,
            strategies=[strat],
            config=orch_config,
        )

        click.echo(f"Paper trading with ${initial_balance} initial balance")
        click.echo(f"Strategy: {strategy}")
        click.echo("Press Ctrl+C to stop")

        await orchestrator.run()

    asyncio.run(run_paper())


@main.command()
@click.option("--strategy", "-s", default="momentum", help="Strategy: momentum, mean_reversion")
@click.option("--balance", "-b", type=float, default=10000, help="Initial balance")
@click.option("--output", "-o", type=click.Path(), help="Output file for results (JSON)")
@click.option("--data", "-d", "data_file", type=click.Path(exists=True), help="CSV file with historical data")
@click.option("--db", type=click.Path(exists=True), help="Load data from database")
@click.option("--market-id", "-m", default="backtest-market", help="Market ID for data")
@click.option("--days", type=int, default=30, help="Days of sample data to generate")
@handle_errors
def backtest(strategy: str, balance: float, output: str | None,
             data_file: str | None, db: str | None, market_id: str, days: int) -> None:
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

        # Load data from various sources
        if data_file:
            # Load from CSV
            click.echo(f"Loading data from {data_file}...")
            from polytrader.data import load_quotes_from_csv
            quotes = load_quotes_from_csv(data_file, market_id)
            market = Market(
                id=market_id,
                exchange="backtest",
                question=f"Backtest: {market_id}",
                status=MarketStatus.OPEN,
            )
            engine.add_market(market)
            engine.load_quotes(market_id, quotes)
            click.echo(f"Loaded {len(quotes)} quotes")

        elif db:
            # Load from database
            click.echo(f"Loading data from database {db}...")
            repo = SQLiteRepository(db)
            await repo.connect()
            markets = await repo.get_markets()
            if not markets:
                raise ConfigError(f"No markets found in database {db}")
            for m in markets:
                engine.add_market(m)
                quotes = await repo.get_quotes(m.id, limit=100000)
                engine.load_quotes(m.id, quotes)
                click.echo(f"Loaded {len(quotes)} quotes for {m.id}")
            await repo.disconnect()

        else:
            # Generate sample data
            click.echo(f"Generating {days} days of sample data...")
            from polytrader.data import generate_sample_data
            market, quotes = generate_sample_data(market_id, days=days)
            engine.add_market(market)
            engine.load_quotes(market_id, quotes)
            click.echo(f"Generated {len(quotes)} quotes")

        # Add strategy
        if strategy == "momentum":
            engine.add_strategy(MomentumStrategy())
        elif strategy == "mean_reversion":
            engine.add_strategy(MeanReversionStrategy())
        else:
            raise ConfigError(f"Unknown strategy: {strategy}. Use: momentum, mean_reversion")

        # Run backtest
        result = await engine.run()

        # Print results
        click.echo("\n" + "=" * 40)
        click.echo("BACKTEST RESULTS")
        click.echo("=" * 40)
        click.echo(f"Period:         {result.start_time.date()} to {result.end_time.date()}")
        click.echo(f"Initial:        ${result.initial_balance:,.2f}")
        click.echo(f"Final:          ${result.final_balance:,.2f}")
        click.echo(f"Total Return:   {result.return_pct:+.2%}")
        click.echo(f"Total Trades:   {result.total_trades}")
        click.echo(f"Win Rate:       {result.win_rate:.1%}")
        click.echo(f"Max Drawdown:   {result.max_drawdown:.2%}")
        if result.sharpe_ratio:
            click.echo(f"Sharpe Ratio:   {result.sharpe_ratio}")
        click.echo("=" * 40)

        # Save to file if requested
        if output:
            import json
            with open(output, "w") as f:
                json.dump(result.to_dict(), f, indent=2)
            click.echo(f"\nResults saved to {output}")

    asyncio.run(run_backtest())


@main.command()
@click.option("--config", "-c", type=click.Path(exists=True), help="Config file path")
@click.option("--api-key", envvar="POLYMARKET_API_KEY", help="Polymarket API key")
@click.option("--api-secret", envvar="POLYMARKET_API_SECRET", help="Polymarket API secret")
@click.option("--passphrase", envvar="POLYMARKET_PASSPHRASE", help="Polymarket passphrase")
@click.option("--strategy", "-s", default="momentum", help="Strategy: momentum, mean_reversion")
@handle_errors
def live(config: str | None, api_key: str | None, api_secret: str | None,
         passphrase: str | None, strategy: str) -> None:
    """Run live trading (requires API credentials)."""
    if not all([api_key, api_secret, passphrase]):
        click.echo("Error: API credentials required for live trading", err=True)
        click.echo("Set POLYMARKET_API_KEY, POLYMARKET_API_SECRET, and POLYMARKET_PASSPHRASE")
        raise SystemExit(1)

    click.echo("Starting live trading...")
    click.echo("WARNING: This will execute real trades!")

    if not click.confirm("Are you sure you want to continue?"):
        raise SystemExit(0)

    # Load config
    cfg = load_config(config)

    async def run_live() -> None:
        exchange = PolymarketExchange(
            api_key=api_key,
            api_secret=api_secret,
            passphrase=passphrase,
        )

        # Create strategy
        if strategy == "momentum":
            strat = MomentumStrategy()
        elif strategy == "mean_reversion":
            strat = MeanReversionStrategy()
        else:
            raise ConfigError(f"Unknown strategy: {strategy}")

        orch_config = create_orchestrator_config(cfg)
        orchestrator = Orchestrator(
            exchange=exchange,
            strategies=[strat],
            config=orch_config,
        )

        await orchestrator.run()

    asyncio.run(run_live())


@main.command()
@click.option("--generate", is_flag=True, help="Generate sample data")
@click.option("--input", "-i", "input_file", type=click.Path(exists=True), help="Input CSV file")
@click.option("--market-id", "-m", required=True, help="Market ID for data")
@click.option("--output", "-o", type=click.Path(), default="polytrader.db", help="Output database path")
@click.option("--days", type=int, default=30, help="Days of sample data to generate")
@handle_errors
def data(generate: bool, input_file: str | None, market_id: str,
         output: str, days: int) -> None:
    """Import or generate historical data."""
    from polytrader.data import load_quotes_from_csv, generate_sample_data

    async def run_import() -> None:
        if generate:
            click.echo(f"Generating {days} days of sample data for {market_id}...")
            market, quotes = generate_sample_data(market_id, days=days)
        elif input_file:
            click.echo(f"Loading data from {input_file}...")
            quotes = load_quotes_from_csv(input_file, market_id)
            market = Market(
                id=market_id,
                exchange="imported",
                question=f"Imported: {market_id}",
                status=MarketStatus.OPEN,
            )
        else:
            raise ConfigError("Either --generate or --input is required")

        repo = SQLiteRepository(output)
        await repo.connect()
        await repo.initialize()

        await repo.save_market(market)
        for quote in quotes:
            await repo.save_quote(quote)

        await repo.disconnect()
        click.echo(f"Saved {len(quotes)} quotes to {output}")

    asyncio.run(run_import())


@main.command()
@click.option("--db", type=click.Path(), default="polytrader.db", help="Database path")
@click.option("--json", "json_output", is_flag=True, help="Output as JSON")
@handle_errors
def status(db: str, json_output: bool) -> None:
    """Show system status and database statistics."""
    import json as json_lib

    async def get_status() -> dict[str, Any]:
        status_info: dict[str, Any] = {
            "version": "0.1.0",
            "exchanges": ["polymarket", "paper"],
            "strategies": ["momentum", "mean_reversion"],
            "database": {
                "path": db,
                "exists": Path(db).exists(),
            },
        }

        if Path(db).exists():
            repo = SQLiteRepository(db)
            await repo.connect()

            markets = await repo.get_markets()
            positions = await repo.get_positions()
            orders = await repo.get_orders(limit=1000)
            trades = await repo.get_trades(limit=1000)

            status_info["database"]["markets"] = len(markets)
            status_info["database"]["positions"] = len(positions)
            status_info["database"]["orders"] = len(orders)
            status_info["database"]["trades"] = len(trades)

            await repo.disconnect()

        return status_info

    status_info = asyncio.run(get_status())

    if json_output:
        click.echo(json_lib.dumps(status_info, indent=2))
    else:
        click.echo("PolyTrader Status")
        click.echo("=" * 40)
        click.echo(f"Version:    {status_info['version']}")
        click.echo(f"Exchanges:  {', '.join(status_info['exchanges'])}")
        click.echo(f"Strategies: {', '.join(status_info['strategies'])}")
        click.echo()
        click.echo("Database:")
        click.echo(f"  Path:      {status_info['database']['path']}")
        if status_info['database']['exists']:
            click.echo(f"  Markets:   {status_info['database'].get('markets', 0)}")
            click.echo(f"  Positions: {status_info['database'].get('positions', 0)}")
            click.echo(f"  Orders:    {status_info['database'].get('orders', 0)}")
            click.echo(f"  Trades:    {status_info['database'].get('trades', 0)}")
        else:
            click.echo("  (database not found)")


@main.command()
@click.option("--host", default="127.0.0.1", help="Host to bind to")
@click.option("--port", default=2000, help="Port to listen on")
@click.option("--reload", is_flag=True, help="Enable auto-reload for development")
@handle_errors
def web(host: str, port: int, reload: bool) -> None:
    """Start the web dashboard.

    Launches a web UI on localhost:2000 (default) showing:
    - Live market data from Polymarket
    - Portfolio status
    - Trading activity
    """
    import uvicorn

    click.echo(f"Starting PolyTrader web dashboard...")
    click.echo(f"Open http://{host}:{port} in your browser")
    click.echo("Press Ctrl+C to stop")

    uvicorn.run(
        "polytrader.web.app:app",
        host=host,
        port=port,
        reload=reload,
        log_level="info",
    )


if __name__ == "__main__":
    main()
