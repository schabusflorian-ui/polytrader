#!/usr/bin/env python3
"""
Standalone backtest runner — works without PostgreSQL.

Creates an in-memory SQLite database with realistic synthetic market data,
runs the full backtest engine with real strategies from the registry, and
prints a comprehensive results report.

Usage:
    PYTHONPATH=src python3 scripts/backtest/run_backtest_standalone.py

This exercises the complete pipeline:
    DataProvider.prefetch → event-driven timeline → SignalEngine
    → SignalAggregator → SignalToOrder → Simulator → Position/Trade tracking
    → Stop-loss / Take-profit exits → End-of-backtest closure → Metrics
"""

import os
import sys
import time
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

# Ensure src/ is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src"))

import logging
import numpy as np

# Set DATABASE_URL before any polytrader imports
os.environ["DATABASE_URL"] = "sqlite:///"

# Reduce logging noise — only show WARNING+ from everything
logging.getLogger().setLevel(logging.WARNING)
logging.getLogger("polytrader").setLevel(logging.WARNING)
logging.getLogger("sqlalchemy").setLevel(logging.WARNING)

from polytrader.backtest.engine import BacktestConfig, BacktestEngine
from polytrader.backtest.results import BacktestResult
from polytrader.core.types import Timeframe
from polytrader.data.storage.database import Database
from polytrader.data.storage.models import (
    Base,
    MarketModel,
    OHLCVBarModel,
    OutcomeModel,
)

# Reset settings singleton to pick up our DATABASE_URL
try:
    from polytrader.core.config import reload_settings
    reload_settings()
except Exception:
    pass


# ---------------------------------------------------------------------------
# Data generation
# ---------------------------------------------------------------------------

def _create_sqlite_tables(db: Database) -> None:
    """Create only the tables needed for backtesting, with SQLite-safe types."""
    from sqlalchemy.dialects.sqlite import JSON as SQLiteJSON

    for table in Base.metadata.tables.values():
        for column in table.columns:
            type_name = type(column.type).__name__
            if type_name in ("JSONB", "ARRAY"):
                column.type = SQLiteJSON()

    needed_tables = [
        "markets", "outcomes", "ohlcv_bars", "orderbook_snapshots", "positions",
    ]
    tables_to_create = [
        Base.metadata.tables[t]
        for t in needed_tables
        if t in Base.metadata.tables
    ]
    Base.metadata.create_all(bind=db.engine, tables=tables_to_create)


def generate_markets(
    n_markets: int = 10,
    n_bars: int = 200,
    start_dt: datetime = datetime(2025, 6, 1),
    seed: int = 42,
) -> tuple[list[dict], datetime]:
    """Generate synthetic market definitions with realistic OHLCV.

    Returns (market_defs, end_date).
    """
    np.random.seed(seed)

    categories = ["Crypto", "Politics", "Sports", "Finance", "Tech"]
    trends = ["up", "down", "flat", "volatile", "mean_revert"]

    markets = []
    for i in range(n_markets):
        trend = trends[i % len(trends)]
        base_price = round(0.25 + 0.50 * np.random.random(), 2)  # 0.25–0.75
        end_date = start_dt + timedelta(hours=n_bars + 48)

        # Some markets resolve within the backtest window.
        # DB constraint: resolution_date >= end_date, so set end_date = resolution_date
        resolves = i % 3 == 0  # every 3rd market
        resolution_dt = (
            start_dt + timedelta(hours=int(n_bars * 0.8)) if resolves else None
        )
        # For resolving markets, end_date = resolution_date (satisfies CHECK constraint)
        mkt_end_date = resolution_dt if resolves else end_date
        resolved_outcome_id = f"mkt_{i:02d}_yes" if resolves else None

        markets.append({
            "id": f"mkt_{i:02d}",
            "question": f"Synthetic market {i} ({trend})?",
            "category": categories[i % len(categories)],
            "status": "open",
            "market_type": "binary",
            "start_date": start_dt,
            "end_date": mkt_end_date,
            "resolution_date": resolution_dt,
            "resolved_outcome_id": resolved_outcome_id,
            "volume_total": 20000 + 30000 * np.random.random(),
            "liquidity": 5000 + 15000 * np.random.random(),
            "outcomes": [
                (f"mkt_{i:02d}_yes", "YES", base_price),
                (f"mkt_{i:02d}_no", "NO", round(1.0 - base_price, 2)),
            ],
            "trend": trend,
            "base_price": base_price,
        })

    return markets, start_dt + timedelta(hours=n_bars)


def _generate_bars(
    base_price: float, trend: str, n_bars: int, seed_offset: int,
) -> list[dict]:
    """Generate OHLCV bars for one market."""
    bars = []
    price = base_price

    for i in range(n_bars):
        # Trend drift per bar
        if trend == "up":
            drift = 0.001 + 0.0005 * np.random.random()
        elif trend == "down":
            drift = -0.001 - 0.0005 * np.random.random()
        elif trend == "volatile":
            drift = 0.003 * np.random.choice([-1, 1])
        elif trend == "mean_revert":
            drift = -0.005 * (price - base_price)  # pull back to base
        else:  # flat
            drift = 0.0

        noise = float(np.random.normal(0, 0.008))
        price = max(0.05, min(0.95, price + drift + noise))

        o = round(price - 0.003 + 0.006 * np.random.random(), 4)
        c = round(price + 0.003 * np.random.choice([-1, 1]), 4)
        h = round(max(o, c) + 0.005 + 0.01 * np.random.random(), 4)
        lo = round(min(o, c) - 0.005 - 0.01 * np.random.random(), 4)

        # Clamp to [0.01, 0.99]
        o = max(0.01, min(0.99, o))
        c = max(0.01, min(0.99, c))
        h = max(o, max(c, max(0.01, min(0.99, h))))
        lo = min(o, min(c, max(0.01, min(0.99, lo))))
        vol = round(500 + 1500 * np.random.random(), 2)

        bars.append({"o": o, "h": h, "l": lo, "c": c, "v": vol})
        price = c  # next bar starts from close

    return bars


def populate_database(db: Database, market_defs: list[dict], n_bars: int, start_dt: datetime) -> None:
    """Insert market, outcome, and OHLCV data into the database."""
    with db.session() as session:
        for idx, mkt in enumerate(market_defs):
            session.add(MarketModel(
                id=mkt["id"],
                question=mkt["question"],
                category=mkt["category"],
                status=mkt["status"],
                market_type=mkt["market_type"],
                start_date=mkt["start_date"],
                end_date=mkt["end_date"],
                resolution_date=mkt.get("resolution_date"),
                resolved_outcome_id=mkt.get("resolved_outcome_id"),
                volume_total=mkt["volume_total"],
                liquidity=mkt["liquidity"],
            ))

            for oid, oname, oprice in mkt["outcomes"]:
                session.add(OutcomeModel(
                    id=oid,
                    market_id=mkt["id"],
                    name=oname,
                    price=oprice,
                ))

            # Generate OHLCV bars for YES outcome
            yes_id = mkt["outcomes"][0][0]
            bars = _generate_bars(mkt["base_price"], mkt["trend"], n_bars, idx)

            for i, bar in enumerate(bars):
                session.add(OHLCVBarModel(
                    market_id=mkt["id"],
                    outcome_id=yes_id,
                    timestamp=start_dt + timedelta(hours=i),
                    timeframe=Timeframe.HOUR_1.value,
                    open=bar["o"],
                    high=bar["h"],
                    low=bar["l"],
                    close=bar["c"],
                    volume=bar["v"],
                ))

        session.commit()


# ---------------------------------------------------------------------------
# Strategy loading
# ---------------------------------------------------------------------------

def load_strategies(max_strategies: int = 10) -> list:
    """Load a diverse set of strategies that work without external services."""
    strategies = []

    # 1. Trend following (our proven E2E workhorse)
    try:
        from polytrader.signals.polymarket.strategies.examples.trend_strategy import (
            TrendFollowingStrategy,
        )
        strategies.append(TrendFollowingStrategy(
            short_period=5,
            long_period=20,
            min_strength=0.3,
            use_efficiency_filter=False,
            use_timing_optimization=False,
        ))
    except Exception as e:
        print(f"  [SKIP] TrendFollowingStrategy: {e}")

    # 2. Mean reversion
    try:
        from polytrader.signals.polymarket.strategies.mean_reversion_value_strategy import (
            MeanReversionValueStrategy,
        )
        strategies.append(MeanReversionValueStrategy())
    except Exception as e:
        print(f"  [SKIP] MeanReversionValueStrategy: {e}")

    # 3. Contrarian
    try:
        from polytrader.signals.polymarket.strategies.contrarian_strategy import (
            ContrarianStrategy,
        )
        strategies.append(ContrarianStrategy())
    except Exception as e:
        print(f"  [SKIP] ContrarianStrategy: {e}")

    # 4. Value-based market selection
    try:
        from polytrader.signals.polymarket.strategies.value_based_market_selection import (
            ValueBasedMarketSelection,
        )
        strategies.append(ValueBasedMarketSelection())
    except Exception as e:
        print(f"  [SKIP] ValueBasedMarketSelection: {e}")

    # 5. Clear win detection
    try:
        from polytrader.signals.polymarket.strategies.clear_win_detection import (
            ClearWinDetection,
        )
        strategies.append(ClearWinDetection())
    except Exception as e:
        print(f"  [SKIP] ClearWinDetection: {e}")

    # 6. Momentum value
    try:
        from polytrader.signals.polymarket.strategies.momentum_value_strategy import (
            MomentumValueStrategy,
        )
        strategies.append(MomentumValueStrategy())
    except Exception as e:
        print(f"  [SKIP] MomentumValueStrategy: {e}")

    # 7. Time decay
    try:
        from polytrader.signals.polymarket.strategies.time_decay_strategy import (
            TimeDecayStrategy,
        )
        strategies.append(TimeDecayStrategy())
    except Exception as e:
        print(f"  [SKIP] TimeDecayStrategy: {e}")

    # 8. Technical pattern
    try:
        from polytrader.signals.polymarket.strategies.technical_pattern_strategy import (
            TechnicalPatternStrategy,
        )
        strategies.append(TechnicalPatternStrategy())
    except Exception as e:
        print(f"  [SKIP] TechnicalPatternStrategy: {e}")

    return strategies[:max_strategies]


# ---------------------------------------------------------------------------
# Report formatting
# ---------------------------------------------------------------------------

def print_report(result: BacktestResult, elapsed_s: float, n_markets: int, n_strategies: int) -> None:
    """Print a human-readable backtest report."""
    print("\n" + "=" * 72)
    print("  BACKTEST RESULTS")
    print("=" * 72)

    print(f"\n  Execution time:     {elapsed_s:.1f}s")
    print(f"  Markets:            {n_markets}")
    print(f"  Strategies:         {n_strategies}")
    print(f"  Period:             {result.start_date.date()} -> {result.end_date.date()}")

    print(f"\n--- Performance ---")
    print(f"  Initial capital:    ${result.initial_capital:>12,.2f}")
    print(f"  Final equity:       ${result.final_equity:>12,.2f}")
    print(f"  Total return:       ${result.total_return:>12,.2f}  ({result.total_return_pct:+.2f}%)")
    print(f"  Sharpe ratio:       {result.sharpe_ratio:>12.3f}")
    print(f"  Sortino ratio:      {result.sortino_ratio:>12.3f}")
    print(f"  Max drawdown:       ${result.max_drawdown:>12,.2f}  ({result.max_drawdown_pct:.2f}%)")
    print(f"  Profit factor:      {result.profit_factor:>12.3f}")

    print(f"\n--- Trades ---")
    print(f"  Total trades:       {result.total_trades:>8}")
    print(f"  Winning:            {result.winning_trades:>8}")
    print(f"  Losing:             {result.losing_trades:>8}")
    print(f"  Win rate:           {result.win_rate:>8.1%}")
    print(f"  Avg win:            ${result.average_win:>12,.4f}")
    print(f"  Avg loss:           ${result.average_loss:>12,.4f}")
    print(f"  Total fees:         ${result.total_fees:>12,.4f}")
    print(f"  Resolutions:        {result.resolutions_processed:>8}")
    print(f"  Resolution P&L:     ${result.resolution_pnl:>12,.4f}")

    # Signal funnel
    funnel = result.signal_funnel
    if funnel:
        print(f"\n--- Signal Funnel ---")
        print(f"  Timestamps visited: {funnel.timestamps_visited:>8}")
        print(f"  Markets evaluated:  {funnel.markets_evaluated:>8}")
        print(f"  Markets with data:  {funnel.markets_with_data:>8}")
        print(f"  Raw signals:        {funnel.raw_signals_generated:>8}")
        print(f"  After aggregation:  {funnel.signals_after_aggregation:>8}")
        print(f"  Skipped (dup pos):  {funnel.signals_skipped_existing_position:>8}")
        print(f"  Orders created:     {funnel.orders_created:>8}")
        print(f"  Orders rejected:    {funnel.orders_rejected_pipeline:>8}")
        print(f"  Fills executed:     {funnel.fills_executed:>8}")
        print(f"  Fills rejected ($): {funnel.fills_rejected_cash:>8}")
        print(f"  Fills failed:       {funnel.fills_failed_no_trade:>8}")
        print(f"  Proxy orderbooks:   {funnel.proxy_orderbook_activations:>8}")
        print(f"  Biggest drop:       {funnel._biggest_drop()}")

        if funnel.rejection_reasons:
            print(f"\n--- Order Rejection Breakdown ---")
            for reason, count in sorted(funnel.rejection_reasons.items(), key=lambda x: -x[1]):
                print(f"  {reason:<30} {count:>6}")

        print(f"\n--- Position Exits ---")
        print(f"  Stop-loss exits:    {funnel.exits_stop_loss:>8}")
        print(f"  Take-profit exits:  {funnel.exits_take_profit:>8}")
        print(f"  End-of-BT exits:    {funnel.exits_end_of_backtest:>8}")

    # Trade details (first 10)
    if result.trades:
        print(f"\n--- Trade Samples (first 10 of {len(result.trades)}) ---")
        print(f"  {'Market':<14} {'Side':<5} {'Entry':>8} {'Exit':>8} {'PnL':>10} {'Win':>4}")
        print(f"  {'-'*14} {'-'*5} {'-'*8} {'-'*8} {'-'*10} {'-'*4}")
        for t in result.trades[:10]:
            exit_p = f"{t.exit_price:.4f}" if t.exit_price else "  open"
            pnl_str = f"${t.pnl:>+9.4f}" if t.pnl else "     $0"
            win_str = "Y" if t.is_winning else "N"
            print(f"  {t.market_id:<14} {t.side:<5} {t.entry_price:>8.4f} {exit_p:>8} {pnl_str} {win_str:>4}")

    print("\n" + "=" * 72)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    N_MARKETS = 10
    N_BARS = 200  # 200 hours ≈ 8.3 days of hourly data
    START_DT = datetime(2025, 6, 1)
    INITIAL_CAPITAL = Decimal("10000")

    print("=" * 72)
    print("  STANDALONE BACKTEST RUNNER")
    print("=" * 72)

    # 1. Create database
    print("\n[1/4] Creating SQLite database with synthetic data...")
    db = Database("sqlite:///", echo=False)
    _create_sqlite_tables(db)

    market_defs, end_dt = generate_markets(
        n_markets=N_MARKETS, n_bars=N_BARS, start_dt=START_DT,
    )
    populate_database(db, market_defs, N_BARS, START_DT)
    print(f"       {N_MARKETS} markets, {N_BARS} bars each ({N_MARKETS * N_BARS} total)")

    # 2. Load strategies
    print("\n[2/4] Loading strategies...")
    strategies = load_strategies()
    for s in strategies:
        print(f"       - {s.name}")
    print(f"       {len(strategies)} strategies loaded")

    # 3. Configure and run
    print("\n[3/4] Running backtest...")
    config = BacktestConfig(
        timeframe=Timeframe.HOUR_1,
        timestep_minutes=60,
        min_confidence=0.3,
        direction_threshold=0.05,
        enable_slippage=True,
        slippage_bps=20,
        enable_fees=True,
        fee_rate=Decimal("0.02"),
        enable_gas_fees=True,
        gas_fee_per_trade=Decimal("0.05"),
        use_ohlcv_orderbook_proxy=True,
        use_event_driven_stepping=True,
        enable_stop_loss=True,
        stop_loss_pct=0.15,
        enable_take_profit=True,
        take_profit_pct=0.30,
        close_positions_at_end=True,
    )

    engine = BacktestEngine(database=db, config=config)

    t0 = time.time()
    result = engine.run_backtest(
        strategies=strategies,
        start_date=START_DT,
        end_date=end_dt,
        initial_capital=INITIAL_CAPITAL,
    )
    elapsed = time.time() - t0

    # 4. Report
    print_report(result, elapsed, N_MARKETS, len(strategies))

    # Exit code: 0 if trades were generated, 1 otherwise
    if result.total_trades == 0:
        print("\n[FAIL] Zero trades executed — pipeline is broken somewhere.")
        print("       Check the signal funnel above to diagnose.\n")
        sys.exit(1)
    else:
        print(f"\n[OK] Pipeline is functional: {result.total_trades} trades executed.\n")
        sys.exit(0)


if __name__ == "__main__":
    main()
