#!/usr/bin/env python3
"""
Run backtest on real PostgreSQL data.

This script:
1. Loads backtest-ready markets from assessment report
2. Prefetches OHLCV data (CRITICAL for performance)
3. Runs backtest with all strategies
4. Captures detailed signal funnel metrics
5. Analyzes rejection reasons

Usage:
    python scripts/backtest/run_real_data_backtest.py
    python scripts/backtest/run_real_data_backtest.py --markets 5 --days 7  # Small test
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import argparse
from datetime import datetime, timedelta
from decimal import Decimal
import json

from polytrader.core.logging import setup_logging, get_logger
from polytrader.backtest import BacktestEngine, BacktestConfig
from polytrader.backtest.data_provider import DataProvider
from polytrader.core.types import Timeframe
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

setup_logging()
logger = get_logger(__name__)


def load_backtest_ready_markets(assessment_file: str, limit: int = 30) -> list[dict]:
    """Load top N backtest-ready markets from assessment report."""
    with open(assessment_file, 'r') as f:
        data = json.load(f)

    # Filter markets with quality_score=100, backtest_ready=true
    market_details = data.get("market_details", [])
    ready_markets = [
        m for m in market_details
        if m.get("backtest_ready", False) and m.get("quality_score", 0) == 100.0
    ]

    # Sort by total_bars descending
    ready_markets.sort(key=lambda m: m.get("total_bars", 0), reverse=True)

    return ready_markets[:limit]


def main():
    parser = argparse.ArgumentParser(description="Run backtest on real PostgreSQL data")
    parser.add_argument("--markets", type=int, default=30, help="Number of markets to test (default: 30)")
    parser.add_argument("--days", type=int, default=30, help="Number of days to backtest (default: 30)")
    parser.add_argument("--start-date", type=str, help="Start date (YYYY-MM-DD), default: 30 days before end")
    parser.add_argument("--end-date", type=str, help="End date (YYYY-MM-DD), default: 2025-01-31")
    parser.add_argument("--capital", type=float, default=10000, help="Initial capital (default: 10000)")
    args = parser.parse_args()

    # Configuration
    NUM_MARKETS = args.markets
    TIMEFRAME = Timeframe.HOUR_1  # 1h has best coverage (7.4M bars)
    INITIAL_CAPITAL = Decimal(str(args.capital))

    # Date range
    if args.end_date:
        END_DATE = datetime.strptime(args.end_date, "%Y-%m-%d")
    else:
        END_DATE = datetime(2025, 1, 31)

    if args.start_date:
        START_DATE = datetime.strptime(args.start_date, "%Y-%m-%d")
    else:
        START_DATE = END_DATE - timedelta(days=args.days)

    print("\n" + "=" * 80)
    print("BACKTEST ON REAL POSTGRESQL DATA")
    print("=" * 80)
    print(f"\nConfiguration:")
    print(f"  Markets: {NUM_MARKETS}")
    print(f"  Period: {START_DATE.date()} to {END_DATE.date()} ({args.days} days)")
    print(f"  Capital: ${INITIAL_CAPITAL:,}")
    print(f"  Timeframe: {TIMEFRAME.value}")

    # Step 1: Load market IDs
    assessment_file = "reports/backtest_data_assessment.json"
    markets_info = load_backtest_ready_markets(assessment_file, NUM_MARKETS)
    market_ids = [m["market_id"] for m in markets_info]

    print(f"\n1. Loaded {len(market_ids)} backtest-ready markets:")
    for i, m in enumerate(markets_info[:5], 1):
        print(f"   {i}. {m['title'][:60]}: {m['total_bars']} bars")
    if len(markets_info) > 5:
        print(f"   ... and {len(markets_info) - 5} more")

    # Step 2: Initialize database and data provider
    db = get_database()
    data_provider = DataProvider(db)

    # Step 3: CRITICAL - Prefetch data for performance
    print(f"\n2. Prefetching market data...")
    print(f"   This may take 30-60 seconds for {NUM_MARKETS} markets...")

    start_prefetch = datetime.now()
    data_provider.prefetch_market_data(
        market_ids=market_ids,
        start_date=START_DATE,
        end_date=END_DATE,
        timeframes=[TIMEFRAME],
    )
    prefetch_time = (datetime.now() - start_prefetch).total_seconds()
    print(f"   ✅ Prefetch complete in {prefetch_time:.1f}s. Data cached in memory.")

    # Step 4: Load specific markets directly (skip slow load_markets query)
    print(f"\n3. Loading specific markets...")
    from polytrader.data.storage.repositories.market_repository import MarketRepository
    from polytrader.core.models_polymarket import Market

    with db.session() as session:
        market_repo = MarketRepository(session)

        markets = []
        for market_id in market_ids:
            db_market = market_repo.get(market_id)
            if db_market:
                market = Market(
                    id=db_market.id,
                    slug=db_market.slug,
                    question=db_market.question,
                    description=db_market.description,
                    category=db_market.category,
                    status=db_market.status,
                    market_type=db_market.market_type,
                    start_date=db_market.start_date,
                    end_date=db_market.end_date,
                    resolution_date=db_market.resolution_date,
                    resolved_outcome_id=db_market.resolved_outcome_id,
                    volume_total=db_market.volume_total,
                    volume_24h=db_market.volume_24h,
                    liquidity=db_market.liquidity,
                )
                markets.append(market)

    print(f"   Loaded {len(markets)}/{len(market_ids)} markets")

    if len(markets) == 0:
        print("\n❌ No markets found. Check market IDs.")
        sys.exit(1)

    # Step 5: Configure backtest
    config = BacktestConfig(
        timeframe=TIMEFRAME,
        timestep_minutes=60,  # Match 1h timeframe
        slippage_bps=20,  # 0.2% conservative slippage
        fee_rate=Decimal("0.025"),  # 2.5% fee
        gas_fee_per_trade=Decimal("0.05"),  # $0.05 gas
        enable_slippage=True,
        enable_fees=True,
        enable_gas_fees=True,
        enable_market_impact_feedback=True,
        min_liquidity=Decimal("100"),
        min_price_levels=3,
    )

    # Step 6: Load strategies
    registry = get_default_registry()

    strategy_names = [
        "value_based_market_selection",
        "clear_win_detection",
        "momentum_value_strategy",
        "mean_reversion_value_strategy",
        "contrarian_enhanced",
        # "whale_following",  # Temporarily removed - needs factor calculation (Phase 3)
        # "sentiment_divergence",  # Removed - needs external sentiment data (out of scope)
        "tail_risk_optionality",
    ]

    strategies = []
    available_strategies = registry.list_all()
    for name in strategy_names:
        if name in available_strategies:
            strategies.append(registry.create_instance(name))

    print(f"\n4. Running backtest with {len(strategies)} strategies:")
    for s in strategies:
        print(f"   - {s.name}")

    # Step 7: Run backtest
    print(f"\n5. Running backtest...")
    print(f"   This may take 5-10 minutes depending on data volume...")
    print(f"   Progress will be logged to console.")

    engine = BacktestEngine(database=db, config=config)

    # Use prefetched data provider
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
        print(f"\n❌ Backtest failed with error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

    backtest_time = (datetime.now() - start_backtest).total_seconds()

    # Step 8: Print results
    print("\n" + "=" * 80)
    print("BACKTEST RESULTS")
    print("=" * 80)
    print(f"\nBacktest Runtime: {backtest_time:.1f}s ({backtest_time/60:.1f} minutes)")
    print(f"\nPerformance Metrics:")
    print(f"  Total Return: {result.total_return_pct:.2f}%")
    print(f"  Sharpe Ratio: {result.sharpe_ratio:.2f}")
    print(f"  Max Drawdown: {result.max_drawdown_pct:.2f}%")
    print(f"  Win Rate: {result.win_rate:.1f}%")
    print(f"  Total Trades: {result.total_trades}")

    if result.total_trades > 0:
        print(f"  Profit Factor: {result.profit_factor:.2f}")
        print(f"  Average Win: ${result.avg_win:.2f}")
        print(f"  Average Loss: ${result.avg_loss:.2f}")
    else:
        print(f"  Profit Factor: N/A (no trades)")

    # Step 9: Signal funnel analysis
    print(f"\n\nSignal Funnel Analysis:")

    # Check if we have signal funnel data
    has_funnel_data = hasattr(result, 'signal_funnel') and result.signal_funnel is not None

    if has_funnel_data:
        funnel = result.signal_funnel.summary_dict()
        print(f"  Total Signals: {funnel.get('total_signals', 'N/A')}")
        print(f"  Aggregated Signals: {funnel.get('aggregated_signals', 'N/A')}")
        print(f"  Orders Created: {funnel.get('orders_created', 'N/A')}")
        print(f"  Orders Executed: {funnel.get('orders_filled', 'N/A')}")

        if 'rejection_reasons' in funnel:
            print(f"\n  Rejection Reasons:")
            for reason, count in sorted(funnel['rejection_reasons'].items(), key=lambda x: x[1], reverse=True):
                pct = (count / funnel.get('total_signals', 1) * 100) if funnel.get('total_signals', 0) > 0 else 0
                print(f"    {reason}: {count} ({pct:.1f}%)")
    else:
        print(f"  No signal funnel data available")
        print(f"  This is normal if BacktestResult doesn't track funnel metrics")

    # Step 10: Trade details
    if result.total_trades > 0:
        print(f"\n\nFirst 10 Trades:")
        for i, trade in enumerate(result.trades[:10], 1):
            pnl_sign = "+" if trade.pnl > 0 else ""
            print(f"  {i}. {trade.entry_time.strftime('%Y-%m-%d %H:%M')} | "
                  f"{trade.side.value:4s} | "
                  f"Entry: ${trade.entry_price:.3f} | "
                  f"Exit: ${trade.exit_price:.3f} | "
                  f"P&L: {pnl_sign}${trade.pnl:.2f}")

    # Step 11: Save results
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    output_file = f"reports/backtest_real_data_{timestamp}.json"

    result_data = {
        "config": {
            "num_markets": NUM_MARKETS,
            "start_date": START_DATE.isoformat(),
            "end_date": END_DATE.isoformat(),
            "initial_capital": str(INITIAL_CAPITAL),
            "strategies": [s.name for s in strategies],
            "timeframe": TIMEFRAME.value,
            "slippage_bps": config.slippage_bps,
            "fee_rate": str(config.fee_rate),
        },
        "performance": {
            "total_return_pct": float(result.total_return_pct),
            "sharpe_ratio": float(result.sharpe_ratio),
            "max_drawdown_pct": float(result.max_drawdown_pct),
            "win_rate": float(result.win_rate),
            "total_trades": result.total_trades,
            "profit_factor": float(result.profit_factor) if result.total_trades > 0 else None,
        },
        "runtime": {
            "prefetch_seconds": prefetch_time,
            "backtest_seconds": backtest_time,
            "total_seconds": prefetch_time + backtest_time,
        },
        "signal_funnel": funnel if has_funnel_data else None,
        "trades": [
            {
                "timestamp": t.entry_time.isoformat(),
                "market_id": t.market_id,
                "outcome_id": t.outcome_id,
                "side": t.side.value,
                "quantity": float(t.quantity),
                "entry_price": float(t.entry_price),
                "exit_price": float(t.exit_price) if t.exit_price else None,
                "pnl": float(t.pnl),
            }
            for t in result.trades[:100]  # First 100 trades
        ]
    }

    with open(output_file, 'w') as f:
        json.dump(result_data, f, indent=2)

    print(f"\n\n📊 Results saved to: {output_file}")

    # Step 12: Summary and recommendations
    print("\n" + "=" * 80)
    print("SUMMARY AND RECOMMENDATIONS")
    print("=" * 80)

    # Compare to expected baselines
    if result.total_trades == 0:
        print("\n⚠️  WARNING: No trades executed")
        print("   Possible causes:")
        print("   - Over-filtering (all signals rejected)")
        print("   - No signals generated (market conditions)")
        print("   - Date range has no resolvable markets")
        print("\n   Recommendations:")
        print("   - Check rejection reasons in signal funnel")
        print("   - Try lowering min_edge_threshold")
        print("   - Try a different date range")
        print("   - Increase number of markets")
    elif result.win_rate < 40:
        print("\n⚠️  WARNING: Low win rate (<40%)")
        print("   This suggests strategies may not be well-calibrated for real data")
        print("\n   Recommendations:")
        print("   - Review strategy parameters")
        print("   - Check for look-ahead bias (win rate should be 50-70%)")
        print("   - Analyze which strategies are performing poorly")
    elif result.win_rate > 90:
        print("\n🚨 ALERT: Unrealistically high win rate (>90%)")
        print("   This suggests possible look-ahead bias")
        print("\n   CRITICAL - Verify:")
        print("   - market_data_override is used in signal generation")
        print("   - Strategies don't access future data")
        print("   - Timestamp progression is correct")
    elif result.profit_factor < 1.0:
        print("\n⚠️  WARNING: Profit factor < 1.0 (losing money)")
        print("   Costs may be too high relative to edge")
        print("\n   Recommendations:")
        print("   - Review fee structure")
        print("   - Check slippage settings")
        print("   - Analyze trade selection (may be taking low-edge trades)")
    else:
        print("\n✅ Results look reasonable!")
        print(f"   Win rate: {result.win_rate:.1f}% (expected 50-70%)")
        print(f"   Profit factor: {result.profit_factor:.2f} (expected 1.5-3.0)")
        print(f"   Sharpe ratio: {result.sharpe_ratio:.2f} (>1.0 is good)")
        print("\n   Next steps:")
        print("   - Scale to 50-100 markets")
        print("   - Test on different date ranges")
        print("   - Analyze strategy-level performance")
        print("   - Tune parameters based on rejection analysis")

    print("\n" + "=" * 80 + "\n")


if __name__ == "__main__":
    main()
