#!/usr/bin/env python3
"""
Run Test 4: Q4 2024 backtest to test strategies in low-volatility period.

This tests the full portfolio on Oct-Dec 2024 markets to see if strategies
have sustainable edge without the resolution artifacts from Jan 2026.

Set BACKTEST_RUN_MODE=research to run the research pipeline instead.
Set BACKTEST_RUN_MODE=smoke to run the smoke test (fast strategy elimination).
"""

import sys
import os
from pathlib import Path

# Check for research/smoke mode FIRST before any other imports
_run_mode = os.environ.get("BACKTEST_RUN_MODE", "").lower()


def _run_migrations():
    """Run database migrations before any pipeline."""
    print("\nRunning database migrations...")
    _migrations_script = Path(__file__).parent.parent.parent / "deployment" / "railway" / "run-migrations.py"
    if _migrations_script.exists():
        import importlib.util
        spec = importlib.util.spec_from_file_location("run_migrations", _migrations_script)
        migrations_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migrations_module)
        migrations_module.run_migrations()
    else:
        print(f"WARNING: Migrations script not found at {_migrations_script}")


if _run_mode == "smoke":
    print("=" * 80)
    print("BACKTEST_RUN_MODE=smoke detected")
    print("=" * 80)

    _run_migrations()

    print("\nDelegating to smoke test...")
    print("=" * 80)

    _smoke_script = Path(__file__).parent.parent / "research" / "run_smoke_test.py"
    if _smoke_script.exists():
        sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))
        exec(open(_smoke_script).read())
        sys.exit(0)
    else:
        print(f"ERROR: Smoke test script not found at {_smoke_script}")
        sys.exit(1)

if _run_mode == "validate":
    print("=" * 80)
    print("BACKTEST_RUN_MODE=validate detected")
    print("=" * 80)

    _run_migrations()

    print("\nDelegating to validation backtests...")
    print("=" * 80)

    _validate_script = Path(__file__).parent.parent / "research" / "run_validation_backtests.py"
    if _validate_script.exists():
        sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))
        exec(open(_validate_script).read())
        sys.exit(0)
    else:
        print(f"ERROR: Validation script not found at {_validate_script}")
        sys.exit(1)

if _run_mode == "research":
    print("=" * 80)
    print("BACKTEST_RUN_MODE=research detected")
    print("=" * 80)

    _run_migrations()

    print("\nDelegating to research pipeline...")
    print("=" * 80)

    # Execute the research script
    _research_script = Path(__file__).parent.parent / "research" / "run_research_railway.py"
    if _research_script.exists():
        sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))
        exec(open(_research_script).read())
        sys.exit(0)  # Exit after research completes
    else:
        print(f"ERROR: Research script not found at {_research_script}")
        sys.exit(1)

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from datetime import datetime, timedelta
from decimal import Decimal
import json
import time
import psutil
import os

from polytrader.core.logging import setup_logging, get_logger
from polytrader.backtest import BacktestEngine, BacktestConfig
from polytrader.backtest.data_provider import DataProvider
from polytrader.core.types import Timeframe
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
from polytrader.core.models_polymarket import Market
from polytrader.data.storage.models import OHLCVBarModel, MarketModel
from sqlalchemy import func, and_

setup_logging()
logger = get_logger(__name__)

# Test 4 Configuration
START_DATE = datetime(2024, 10, 1)   # Oct 1, 2024
END_DATE = datetime(2024, 12, 31)    # Dec 31, 2024
TIMEFRAME = Timeframe.HOUR_1
INITIAL_CAPITAL = Decimal("10000.0")
TARGET_MARKETS = 60  # Try to find 60 markets with Q4 2024 data

def main():
    print("=" * 80)
    print("TEST 4: Q4 2024 BACKTEST (Low Volatility Period)")
    print("=" * 80)
    print(f"\nPeriod: {START_DATE.date()} to {END_DATE.date()} (90 days)")
    print(f"Target Markets: {TARGET_MARKETS}")
    print(f"Initial Capital: ${INITIAL_CAPITAL}")

    # Step 1: Connect to database
    print(f"\n1. Connecting to database...")
    db = get_database()

    # Step 2: Query for markets with OHLCV data in Q4 2024
    print(f"\n2. Querying for markets with Q4 2024 data...")

    with db.session() as session:
        # Find markets that have OHLCV data between Oct-Dec 2024
        markets_with_data = (
            session.query(
                MarketModel.id,
                MarketModel.question,
                MarketModel.category,
                func.count(OHLCVBarModel.id).label('bar_count')
            )
            .join(OHLCVBarModel, MarketModel.id == OHLCVBarModel.market_id)
            .filter(
                and_(
                    OHLCVBarModel.timestamp >= START_DATE,
                    OHLCVBarModel.timestamp <= END_DATE,
                    OHLCVBarModel.timeframe == TIMEFRAME.value
                )
            )
            .group_by(MarketModel.id, MarketModel.question, MarketModel.category)
            .having(func.count(OHLCVBarModel.id) >= 100)  # At least 100 bars (4+ days)
            .order_by(func.count(OHLCVBarModel.id).desc())
            .limit(TARGET_MARKETS)
            .all()
        )

        print(f"   Found {len(markets_with_data)} markets with Q4 2024 data")

        if len(markets_with_data) == 0:
            print("\n⚠️  No markets found with Q4 2024 data")
            print("   The database does not have historical OHLCV data for Oct-Dec 2024.")
            print("   This backtest requires Q4 2024 data to be uploaded first.")
            print("   See: scripts/railway/upload_q4_2024_data.py")
            print("\n   Exiting gracefully (no error) to prevent restart loops.")
            sys.exit(0)  # Exit successfully to prevent Railway restart loops

        # Show sample markets
        print(f"\n   Top 10 markets by data quality:")
        for i, (cond_id, question, category, bars) in enumerate(markets_with_data[:10], 1):
            print(f"   {i:2d}. {question[:60]:<60} {bars:>4} bars")

        # Load full market objects
        market_ids = [m[0] for m in markets_with_data]
        markets = []

        for market_id in market_ids:
            db_market = session.query(MarketModel).filter_by(id=market_id).first()
            if db_market:
                market = Market(
                    id=db_market.id,
                    slug=db_market.slug or "",
                    question=db_market.question,
                    description=db_market.description,
                    category=db_market.category,
                    status=db_market.status,
                    market_type=db_market.market_type or "binary",
                    start_date=db_market.start_date,
                    end_date=db_market.end_date,
                    resolution_date=db_market.resolution_date,
                    resolved_outcome_id=db_market.resolved_outcome_id,
                    volume_total=db_market.volume_total,
                    volume_24h=db_market.volume_24h,
                    liquidity=db_market.liquidity,
                )
                markets.append(market)

    print(f"\n   Loaded {len(markets)} market objects")

    # Step 3: Prefetch OHLCV data
    print(f"\n3. Prefetching OHLCV data...")
    data_provider = DataProvider(database=db)

    prefetch_start = datetime.now()
    data_provider.prefetch_market_data(
        market_ids=[m.id for m in markets],
        start_date=START_DATE,
        end_date=END_DATE,
        timeframes=[TIMEFRAME],
    )
    prefetch_time = (datetime.now() - prefetch_start).total_seconds()
    print(f"   Prefetch complete in {prefetch_time:.1f}s")

    # Step 4: Configure backtest
    # NOTE: enable_factors=False because we're backtesting historical data
    # and don't have pre-computed factor scores for all historical dates.
    # Strategies should work without factors for historical backtesting.
    config = BacktestConfig(
        timeframe=TIMEFRAME,
        timestep_minutes=60,
        slippage_bps=20,
        fee_rate=Decimal("0.025"),
        gas_fee_per_trade=Decimal("0.05"),
        enable_slippage=True,
        enable_fees=True,
        enable_gas_fees=True,
        enable_market_impact_feedback=True,
        min_liquidity=Decimal("100"),
        min_price_levels=3,
        enable_factors=False,  # Disabled for historical backtesting
        enable_intelligence=False,  # Disabled for historical backtesting
        enable_indicators=False,  # Disabled for speed
    )

    # Step 5: Load strategies
    print(f"\n4. Loading strategies...")
    registry = get_default_registry()
    all_strategy_names = registry.list_all()

    # Exclude strategies with missing dependencies
    exclude_strategies = [
        "whale_following",
        "sentiment_divergence",
    ]

    strategy_names = [name for name in all_strategy_names if name not in exclude_strategies]

    print(f"   Loading {len(strategy_names)} strategies")

    strategies = []
    failed_strategies = []
    for name in strategy_names:
        try:
            strategy = registry.create_instance(name)
            strategies.append(strategy)
        except Exception as e:
            logger.warning(f"✗ Failed to load {name}: {e}")
            failed_strategies.append((name, str(e)))

    print(f"   ✓ Loaded: {len(strategies)} strategies")
    if failed_strategies:
        print(f"   ✗ Failed: {len(failed_strategies)} strategies")

    # Step 6: Run backtest
    print(f"\n5. Running backtest...")
    print(f"   Period: {START_DATE.date()} to {END_DATE.date()}")
    print(f"   Markets: {len(markets)}")
    print(f"   Strategies: {len(strategies)}")
    print(f"\n   This may take 10-20 minutes...")

    engine = BacktestEngine(database=db, config=config)
    engine.data_provider = data_provider

    start_backtest = datetime.now()
    try:
        result = engine.run_backtest(
            strategies=strategies,
            start_date=START_DATE,
            end_date=END_DATE,
            initial_capital=INITIAL_CAPITAL,
            markets_override=markets,
        )
    except Exception as e:
        print(f"\n❌ Backtest failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

    backtest_time = (datetime.now() - start_backtest).total_seconds()

    # Step 7: Print results
    print("\n" + "=" * 80)
    print("TEST 4 RESULTS - Q4 2024")
    print("=" * 80)
    print(f"\nRuntime:")
    print(f"  Prefetch: {prefetch_time:.1f}s")
    print(f"  Backtest: {backtest_time:.1f}s")
    print(f"  Total: {prefetch_time + backtest_time:.1f}s")

    print(f"\nPerformance:")
    print(f"  Total Return: {result.total_return_pct:.2f}%")
    print(f"  Sharpe Ratio: {result.sharpe_ratio:.2f}")
    print(f"  Max Drawdown: {result.max_drawdown_pct:.2f}%")
    print(f"  Win Rate: {result.win_rate*100:.1f}%")
    print(f"  Total Trades: {result.total_trades}")
    if result.total_trades > 0:
        print(f"  Profit Factor: {result.profit_factor:.2f}")

    # Print strategy attribution (if available)
    print(f"\n{'=' * 80}")
    print("STRATEGY ATTRIBUTION")
    print(f"{'=' * 80}")

    strategy_performance = {}
    for trade in result.trades:
        strategy_name = getattr(trade, 'strategy_name', None)
        if not strategy_name:
            continue

        if strategy_name not in strategy_performance:
            strategy_performance[strategy_name] = {
                'trades': 0,
                'wins': 0,
                'total_pnl': Decimal(0),
                'markets': set(),
            }

        perf = strategy_performance[strategy_name]
        perf['trades'] += 1
        perf['total_pnl'] += Decimal(str(trade.pnl))
        if trade.pnl > 0:
            perf['wins'] += 1
        if hasattr(trade, 'market_id'):
            perf['markets'].add(trade.market_id)

    if strategy_performance:
        print(f"\n  {'Strategy':<40} {'Trades':>7} {'Win%':>6} {'Total PnL':>12} {'Markets':>8}")
        print("  " + "-" * 80)

        # Sort by total PnL
        sorted_strategies = sorted(
            strategy_performance.items(),
            key=lambda x: x[1]['total_pnl'],
            reverse=True
        )

        for strategy_name, perf in sorted_strategies[:20]:  # Top 20
            win_rate = (perf['wins'] / perf['trades'] * 100) if perf['trades'] > 0 else 0
            print(f"  {strategy_name:<40} {perf['trades']:>7d} {win_rate:>5.1f}% "
                  f"${perf['total_pnl']:>11,.2f} {len(perf['markets']):>8d}")

        print()
    else:
        print("\n  No strategy attribution available.")
        print("  This may be because TradeRecord.strategy_name was not populated during backtest.\n")

    print(f"{'=' * 80}\n")

    # Step 8: Save results
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_file = f"reports/backtest_q4_2024_{timestamp}.json"

    # Ensure reports directory exists
    os.makedirs("reports", exist_ok=True)

    # Serialize trades
    trades_data = []
    for trade in result.trades:
        trades_data.append({
            "timestamp": trade.entry_time.isoformat() if hasattr(trade, 'entry_time') else None,
            "market_id": trade.market_id if hasattr(trade, 'market_id') else None,
            "outcome_id": trade.outcome_id if hasattr(trade, 'outcome_id') else None,
            "side": trade.side.value if hasattr(trade.side, 'value') else str(trade.side),
            "quantity": float(trade.quantity) if trade.quantity is not None else 0.0,
            "entry_price": float(trade.entry_price) if trade.entry_price is not None else 0.0,
            "exit_price": float(trade.exit_price) if trade.exit_price is not None else None,
            "pnl": float(trade.pnl) if trade.pnl is not None else 0.0,
            "strategy_name": getattr(trade, 'strategy_name', None),
        })

    # Get signal funnel data
    funnel_data = {}
    if hasattr(result, 'signal_funnel') and result.signal_funnel:
        funnel_data = result.signal_funnel.summary_dict()

    output_data = {
        "config": {
            "num_markets": len(markets),
            "start_date": START_DATE.isoformat(),
            "end_date": END_DATE.isoformat(),
            "initial_capital": str(INITIAL_CAPITAL),
            "strategies": [s.name for s in strategies],
            "timeframe": TIMEFRAME.value,
            "slippage_bps": config.slippage_bps,
            "fee_rate": str(config.fee_rate),
        },
        "performance": {
            "total_return_pct": result.total_return_pct,
            "sharpe_ratio": result.sharpe_ratio,
            "max_drawdown_pct": result.max_drawdown_pct,
            "win_rate": result.win_rate,
            "total_trades": result.total_trades,
            "profit_factor": result.profit_factor if result.total_trades > 0 else 0.0,
        },
        "runtime": {
            "prefetch_seconds": prefetch_time,
            "backtest_seconds": backtest_time,
            "total_seconds": prefetch_time + backtest_time,
        },
        "signal_funnel": funnel_data,
        "trades": trades_data,  # Save all trades
    }

    with open(output_file, 'w') as f:
        json.dump(output_data, f, indent=2)

    print(f"\n✓ Results saved to: {output_file}")
    print(f"\n{'=' * 80}\n")

if __name__ == "__main__":
    main()
