#!/usr/bin/env python3
"""
Lightweight signal quality diagnostic.

Runs the strategy's analyze() on historical markets WITHOUT full backtest
execution (no position tracking, equity curves, or order management).
Collects and prints distributions of confidence, edge, and time-to-close.

Usage:
    python scripts/backtest/diagnose_signal_quality.py --strategy momentum_value_strategy --days 30 --max-markets 50
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import os as _os
_os.environ["ENVIRONMENT"] = "production"

import pandas as pd

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.backtest.data_provider import DataProvider
from polytrader.core.types import Timeframe

setup_logging()
logger = get_logger(__name__)


def run_diagnostic(
    strategy_name: str,
    days: int = 30,
    max_markets: int = 50,
    end_date: Optional[datetime] = None,
):
    """Run signal diagnostic without full backtest."""
    if end_date is None:
        end_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    if end_date.tzinfo is not None:
        end_date = end_date.replace(tzinfo=None)
    start_date = end_date - timedelta(days=days)

    print(f"\n{'='*70}")
    print(f"SIGNAL DIAGNOSTIC: {strategy_name}")
    print(f"{'='*70}")
    print(f"  Period: {start_date.date()} to {end_date.date()} ({days} days)")
    print(f"  Max markets: {max_markets}")

    # Get strategy
    registry = get_default_registry()
    try:
        strategy = registry.create_instance(strategy_name)
    except (ValueError, KeyError) as e:
        print(f"  ERROR: Strategy '{strategy_name}' not found: {e}")
        return

    # Load markets and data
    db = get_database()
    data_provider = DataProvider(db)
    markets = data_provider.load_markets(start_date, end_date, max_markets=max_markets)
    print(f"  Markets loaded: {len(markets)}")

    if not markets:
        print("  No markets found. Exiting.")
        return

    # Prefetch market data
    market_ids = [m.id for m in markets]
    data_provider.prefetch_market_data(market_ids, start_date, end_date)
    print(f"  Prefetch: {len(data_provider._prefetch_ohlcv)} OHLCV entries, "
          f"{len(data_provider._prefetch_outcomes)} outcome entries, "
          f"prefetched={data_provider._prefetched}")
    # Debug: check a sample OHLCV entry
    for key, bars in list(data_provider._prefetch_ohlcv.items())[:1]:
        print(f"  DEBUG OHLCV key={key}, bars={len(bars)}")
        if bars:
            print(f"    Type: {type(bars)}, sample keys: {list(bars.keys())[:3] if isinstance(bars, dict) else 'N/A'}")

    # Use actual bar timestamps from prefetched data (where OHLCV data exists)
    bar_timestamps = set()
    for market_id, outcome_bars in data_provider._prefetch_ohlcv.items():
        for outcome_id, bars in outcome_bars.items():
            for bar in bars:
                if hasattr(bar, 'timestamp') and start_date <= bar.timestamp <= end_date:
                    bar_timestamps.add(bar.timestamp)
    sample_times = sorted(bar_timestamps)
    # Sample up to 20 evenly-spaced timestamps to keep it fast
    if len(sample_times) > 20:
        step = len(sample_times) // 20
        sample_times = sample_times[::step][:20]

    # Collect diagnostics
    total_calls = 0
    rejection_reasons = Counter()
    signals_produced = []
    confidence_values = []
    edge_values = []
    direction_counts = Counter()

    print(f"  Sampling {len(sample_times)} timestamps...")

    for i, sample_time in enumerate(sample_times):
        active = 0
        for market in markets:
            if market.start_date and market.start_date > sample_time:
                continue
            if market.end_date and market.end_date < sample_time:
                continue

            # Get market state at this time
            market_state = data_provider.get_market_state_at_timestamp(
                market.id, sample_time, Timeframe.HOUR_1
            )
            if not market_state or not market_state.get("outcomes"):
                continue

            outcomes = market_state["outcomes"]
            ohlcv_bars = market_state.get("ohlcv_bars", [])

            # Build OHLCV DataFrame
            ohlcv_df = None
            if ohlcv_bars:
                ohlcv_df = pd.DataFrame(ohlcv_bars)
                # Log first market's OHLCV shape for debugging
                if total_calls == 0:
                    print(f"    DEBUG: OHLCV shape={ohlcv_df.shape}, cols={list(ohlcv_df.columns)[:8]}")
            elif total_calls == 0:
                print(f"    DEBUG: No OHLCV bars for first market ({market.id})")

            # Build MarketData directly
            market_data = MarketData(
                market=market,
                ohlcv=ohlcv_df,
                all_outcomes=outcomes,
                timestamp=sample_time,
            )

            # Build context
            context = StrategyContext(
                account_equity=Decimal("10000"),
                current_positions={},
                risk_limits=RiskLimits(
                    max_position_size=Decimal("500"),
                    max_category_exposure=Decimal("2000"),
                    risk_per_trade=Decimal("0.02"),
                    max_drawdown=Decimal("0.20"),
                ),
                available_capital=Decimal("10000"),
                current_time=sample_time,
            )

            # Call strategy
            total_calls += 1
            active += 1
            try:
                result = strategy.analyze(market, market_data, context)
            except Exception as e:
                err_key = f"error:{type(e).__name__}: {str(e)[:80]}"
                rejection_reasons[err_key] += 1
                if rejection_reasons[err_key] == 1:
                    import traceback
                    traceback.print_exc()
                continue

            if result.signals:
                for signal in result.signals:
                    signals_produced.append(signal)
                    meta = signal.metadata or {}

                    conf = float(meta.get("confidence", 0))
                    confidence_values.append(conf)

                    edge_pct = float(meta.get("edge_pct", 0))
                    edge_values.append(edge_pct)

                    direction_counts[signal.direction.value] += 1
            else:
                reason = (result.market_conditions or {}).get("error", "unknown")
                rejection_reasons[reason] += 1

        print(f"    [{i+1}/{len(sample_times)}] {sample_time.date()} — {active} active markets, {len(signals_produced)} signals so far")

    # Print results
    print(f"\n  Strategy calls: {total_calls}")
    print(f"  Signals produced: {len(signals_produced)}")
    print(f"  Signal rate: {len(signals_produced)/max(1,total_calls)*100:.1f}%")

    print(f"\n  --- Rejection Reasons ---")
    for reason, count in rejection_reasons.most_common(10):
        pct = count / max(1, total_calls) * 100
        print(f"    {reason}: {count} ({pct:.1f}%)")

    if signals_produced:
        print(f"\n  --- Signal Direction ---")
        for direction, count in direction_counts.most_common():
            print(f"    {direction}: {count}")

    if confidence_values:
        confidence_values.sort()
        n = len(confidence_values)
        print(f"\n  --- Confidence Distribution (n={n}) ---")
        print(f"    Min:    {min(confidence_values):.3f}")
        print(f"    P25:    {confidence_values[n//4]:.3f}")
        print(f"    Median: {confidence_values[n//2]:.3f}")
        print(f"    P75:    {confidence_values[3*n//4]:.3f}")
        print(f"    Max:    {max(confidence_values):.3f}")
        print(f"    Mean:   {sum(confidence_values)/n:.3f}")

        # Histogram
        buckets = [0, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
        print(f"\n    Histogram:")
        for i in range(len(buckets)-1):
            lo, hi = buckets[i], buckets[i+1]
            count = sum(1 for v in confidence_values if lo <= v < hi)
            bar = "#" * min(count, 50)
            print(f"      [{lo:.1f}-{hi:.1f}): {count:3d} {bar}")

    if edge_values:
        edge_values.sort()
        n = len(edge_values)
        print(f"\n  --- Edge % Distribution (n={n}) ---")
        print(f"    Min:    {min(edge_values):.1f}%")
        print(f"    P25:    {edge_values[n//4]:.1f}%")
        print(f"    Median: {edge_values[n//2]:.1f}%")
        print(f"    P75:    {edge_values[3*n//4]:.1f}%")
        print(f"    Max:    {max(edge_values):.1f}%")

    # Time-to-close distribution for active markets
    ttc_values = []
    for sample_time in sample_times:
        for market in markets:
            if market.end_date:
                end_dt = market.end_date.replace(tzinfo=None) if market.end_date.tzinfo is not None else market.end_date
                ttc = (end_dt - sample_time).total_seconds() / 3600
                if ttc > 0:
                    ttc_values.append(ttc)

    if ttc_values:
        ttc_values.sort()
        n = len(ttc_values)
        print(f"\n  --- Time-to-Close (hours) for active markets (n={n}) ---")
        print(f"    Min:    {min(ttc_values):.0f}h")
        print(f"    P25:    {ttc_values[n//4]:.0f}h")
        print(f"    Median: {ttc_values[n//2]:.0f}h")
        print(f"    P75:    {ttc_values[3*n//4]:.0f}h")
        print(f"    Max:    {ttc_values[-1]:.0f}h")

        under_6 = sum(1 for v in ttc_values if v < 6)
        under_24 = sum(1 for v in ttc_values if 6 <= v < 24)
        under_48 = sum(1 for v in ttc_values if 24 <= v < 48)
        over_48 = sum(1 for v in ttc_values if v >= 48)
        print(f"\n    Penalty tiers:")
        print(f"      <6h  (x0.5):  {under_6:4d} ({under_6/n*100:.1f}%)")
        print(f"      <24h (x0.7):  {under_24:4d} ({under_24/n*100:.1f}%)")
        print(f"      <48h (x0.85): {under_48:4d} ({under_48/n*100:.1f}%)")
        print(f"      >48h (none):  {over_48:4d} ({over_48/n*100:.1f}%)")

    print(f"\n{'='*70}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Signal quality diagnostic")
    parser.add_argument("--strategy", default="momentum_value_strategy")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--max-markets", type=int, default=50)
    parser.add_argument("--end-date", type=str, default=None)
    args = parser.parse_args()

    end_date = None
    if args.end_date:
        end_date = datetime.strptime(args.end_date, "%Y-%m-%d")

    run_diagnostic(
        strategy_name=args.strategy,
        days=args.days,
        max_markets=args.max_markets,
        end_date=end_date,
    )
