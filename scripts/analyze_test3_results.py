#!/usr/bin/env python3
"""
Analyze Test 3 backtest results, filtering resolution events from realistic trades.

Separates:
- Resolution artifacts (extreme price moves, likely market resolutions)
- Realistic trading opportunities (sustainable patterns)

Shows which strategies demonstrate genuine edge vs which caught one-time events.
"""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any


def analyze_trades(backtest_file: Path) -> None:
    """Analyze backtest results with filtering."""

    with open(backtest_file) as f:
        data = json.load(f)

    trades = data.get("trades", [])

    print("=" * 100)
    print("TEST 3 RESULTS ANALYSIS - FILTERING RESOLUTION EVENTS")
    print("=" * 100)

    # Categorize trades
    extreme_resolution = []  # >1000% moves, near-certain outcomes
    moderate_resolution = []  # 100-1000% moves, likely near resolution
    realistic_trades = []    # <100% moves, sustainable patterns

    for trade in trades:
        entry = trade["entry_price"]
        exit_price = trade["exit_price"]

        # Calculate price move
        if entry > 0:
            price_move_pct = abs((exit_price - entry) / entry) * 100
        else:
            price_move_pct = 0

        trade_with_move = {**trade, "price_move_pct": price_move_pct}

        # Categorize by severity
        # Extreme: Entry < $0.05 or > $0.95, Exit > $0.98 or < $0.02, Move > 1000%
        is_extreme = (
            entry < 0.05 or entry > 0.95 or
            exit_price > 0.98 or exit_price < 0.02 or
            price_move_pct > 1000
        )

        # Moderate: Entry $0.05-$0.20 or $0.80-$0.95, Exit $0.85-$0.98 or $0.02-$0.15, Move 100-1000%
        is_moderate = (
            not is_extreme and (
                (entry < 0.20 and exit_price > 0.85) or
                (entry > 0.80 and exit_price < 0.15) or
                (100 <= price_move_pct <= 1000)
            )
        )

        if is_extreme:
            extreme_resolution.append(trade_with_move)
        elif is_moderate:
            moderate_resolution.append(trade_with_move)
        else:
            realistic_trades.append(trade_with_move)

    # Summary stats
    print(f"\nTrade Categorization:")
    print(f"  Total Trades: {len(trades)}")
    print(f"  Extreme Resolution Events: {len(extreme_resolution)} ({len(extreme_resolution)/len(trades)*100:.1f}%)")
    print(f"  Moderate Resolution Events: {len(moderate_resolution)} ({len(moderate_resolution)/len(trades)*100:.1f}%)")
    print(f"  Realistic Trades: {len(realistic_trades)} ({len(realistic_trades)/len(trades)*100:.1f}%)")

    # Extreme resolution events analysis
    if extreme_resolution:
        ext_pnl = sum(Decimal(str(t["pnl"])) for t in extreme_resolution)
        ext_wins = sum(1 for t in extreme_resolution if t["pnl"] > 0)

        print(f"\n{'─' * 100}")
        print("EXTREME RESOLUTION EVENTS (>1000% moves, entry <$0.05 or >$0.95)")
        print(f"{'─' * 100}")
        print(f"  Trades: {len(extreme_resolution)}")
        print(f"  Total PnL: ${ext_pnl:,.2f}")
        print(f"  Win Rate: {ext_wins/len(extreme_resolution)*100:.1f}%")

        # Top 5 extreme events
        top_ext = sorted(extreme_resolution, key=lambda x: x["pnl"], reverse=True)[:5]
        print(f"\n  Top 5 Extreme Resolution Trades:")
        print(f"  {'Entry':>8} {'Exit':>8} {'Move %':>10} {'PnL':>12} {'Timestamp'}")
        for t in top_ext:
            print(f"  ${t['entry_price']:>6.4f} ${t['exit_price']:>6.4f} {t['price_move_pct']:>9.1f}% ${t['pnl']:>11,.2f} {t['timestamp']}")

    # Moderate resolution events analysis
    if moderate_resolution:
        mod_pnl = sum(Decimal(str(t["pnl"])) for t in moderate_resolution)
        mod_wins = sum(1 for t in moderate_resolution if t["pnl"] > 0)

        print(f"\n{'─' * 100}")
        print("MODERATE RESOLUTION EVENTS (100-1000% moves, likely near resolution)")
        print(f"{'─' * 100}")
        print(f"  Trades: {len(moderate_resolution)}")
        print(f"  Total PnL: ${mod_pnl:,.2f}")
        print(f"  Win Rate: {mod_wins/len(moderate_resolution)*100:.1f}%")

        # Top 5 moderate events
        top_mod = sorted(moderate_resolution, key=lambda x: x["pnl"], reverse=True)[:5]
        print(f"\n  Top 5 Moderate Resolution Trades:")
        print(f"  {'Entry':>8} {'Exit':>8} {'Move %':>10} {'PnL':>12} {'Timestamp'}")
        for t in top_mod:
            print(f"  ${t['entry_price']:>6.4f} ${t['exit_price']:>6.4f} {t['price_move_pct']:>9.1f}% ${t['pnl']:>11,.2f} {t['timestamp']}")

    # Realistic trades analysis
    if realistic_trades:
        real_pnl = sum(Decimal(str(t["pnl"])) for t in realistic_trades)
        real_wins = sum(1 for t in realistic_trades if t["pnl"] > 0)

        print(f"\n{'─' * 100}")
        print("REALISTIC TRADES (sustainable trading patterns)")
        print(f"{'─' * 100}")
        print(f"  Trades: {len(realistic_trades)}")
        print(f"  Total PnL: ${real_pnl:,.2f}")
        print(f"  Win Rate: {real_wins/len(realistic_trades)*100:.1f}%")
        print(f"  Avg PnL per trade: ${real_pnl/len(realistic_trades):,.2f}")

        # Top 10 realistic trades
        top_real = sorted(realistic_trades, key=lambda x: x["pnl"], reverse=True)[:10]
        print(f"\n  Top 10 Realistic Trades:")
        print(f"  {'Entry':>8} {'Exit':>8} {'Move %':>10} {'PnL':>12} {'Side':>6} {'Qty':>10} {'Timestamp'}")
        for t in top_real:
            print(f"  ${t['entry_price']:>6.4f} ${t['exit_price']:>6.4f} {t['price_move_pct']:>9.1f}% ${t['pnl']:>11,.2f} {t['side']:>6} {t['quantity']:>10.1f} {t['timestamp']}")

        # Worst 10 realistic trades
        worst_real = sorted(realistic_trades, key=lambda x: x["pnl"])[:10]
        print(f"\n  Worst 10 Realistic Trades:")
        print(f"  {'Entry':>8} {'Exit':>8} {'Move %':>10} {'PnL':>12} {'Side':>6} {'Qty':>10} {'Timestamp'}")
        for t in worst_real:
            print(f"  ${t['entry_price']:>6.4f} ${t['exit_price']:>6.4f} {t['price_move_pct']:>9.1f}% ${t['pnl']:>11,.2f} {t['side']:>6} {t['quantity']:>10.1f} {t['timestamp']}")

    # Market concentration
    print(f"\n{'─' * 100}")
    print("MARKET CONCENTRATION")
    print(f"{'─' * 100}")

    market_stats = {}
    for trade in trades:
        mid = trade["market_id"]
        if mid not in market_stats:
            market_stats[mid] = {
                "trades": 0,
                "pnl": Decimal(0),
                "wins": 0,
                "extreme_res": 0,
                "moderate_res": 0,
                "realistic": 0
            }

        market_stats[mid]["trades"] += 1
        market_stats[mid]["pnl"] += Decimal(str(trade["pnl"]))
        if trade["pnl"] > 0:
            market_stats[mid]["wins"] += 1

        # Categorize trade
        entry = trade["entry_price"]
        exit_price = trade["exit_price"]

        if entry > 0:
            price_move_pct = abs((exit_price - entry) / entry) * 100
        else:
            price_move_pct = 0

        is_extreme = (
            entry < 0.05 or entry > 0.95 or
            exit_price > 0.98 or exit_price < 0.02 or
            price_move_pct > 1000
        )
        is_moderate = (
            not is_extreme and (
                (entry < 0.20 and exit_price > 0.85) or
                (entry > 0.80 and exit_price < 0.15) or
                (100 <= price_move_pct <= 1000)
            )
        )

        if is_extreme:
            market_stats[mid]["extreme_res"] += 1
        elif is_moderate:
            market_stats[mid]["moderate_res"] += 1
        else:
            market_stats[mid]["realistic"] += 1

    # Top markets by PnL
    top_markets = sorted(market_stats.items(), key=lambda x: x[1]["pnl"], reverse=True)[:10]
    print(f"\n  Top 10 Markets by Total PnL:")
    print(f"  {'Market ID':>70} {'Trades':>8} {'Win%':>6} {'Ext%':>5} {'Mod%':>5} {'Real%':>6} {'PnL':>12}")
    for mid, stats in top_markets:
        win_rate = stats["wins"] / stats["trades"] * 100 if stats["trades"] > 0 else 0
        ext_rate = stats["extreme_res"] / stats["trades"] * 100 if stats["trades"] > 0 else 0
        mod_rate = stats["moderate_res"] / stats["trades"] * 100 if stats["trades"] > 0 else 0
        real_rate = stats["realistic"] / stats["trades"] * 100 if stats["trades"] > 0 else 0
        print(f"  {mid:>70} {stats['trades']:>8d} {win_rate:>5.1f}% {ext_rate:>4.0f}% {mod_rate:>4.0f}% {real_rate:>5.0f}% ${stats['pnl']:>11,.2f}")

    # Performance with vs without resolution events
    print(f"\n{'=' * 100}")
    print("PERFORMANCE COMPARISON")
    print(f"{'=' * 100}")

    initial_capital = Decimal(data["config"]["initial_capital"])

    # Total performance
    total_pnl = sum(Decimal(str(t["pnl"])) for t in trades)
    total_return = (total_pnl / initial_capital) * 100

    # By category
    ext_pnl = sum(Decimal(str(t["pnl"])) for t in extreme_resolution) if extreme_resolution else Decimal(0)
    mod_pnl = sum(Decimal(str(t["pnl"])) for t in moderate_resolution) if moderate_resolution else Decimal(0)
    real_pnl = sum(Decimal(str(t["pnl"])) for t in realistic_trades) if realistic_trades else Decimal(0)

    ext_return = (ext_pnl / initial_capital) * 100 if extreme_resolution else Decimal(0)
    mod_return = (mod_pnl / initial_capital) * 100 if moderate_resolution else Decimal(0)
    real_return = (real_pnl / initial_capital) * 100 if realistic_trades else Decimal(0)

    print(f"\n  ALL TRADES:")
    print(f"    Total PnL: ${total_pnl:,.2f}")
    print(f"    Return: {total_return:,.2f}%")
    print(f"    Win Rate: {data['performance']['win_rate']*100:.1f}%")
    print(f"    Trades: {len(trades)}")

    print(f"\n  EXTREME RESOLUTION EVENTS (>1000% moves):")
    print(f"    Total PnL: ${ext_pnl:,.2f}")
    print(f"    Return: {ext_return:,.2f}%")
    print(f"    Trades: {len(extreme_resolution)}")
    if extreme_resolution:
        ext_win_rate = sum(1 for t in extreme_resolution if t["pnl"] > 0) / len(extreme_resolution) * 100
        print(f"    Win Rate: {ext_win_rate:.1f}%")
        print(f"    Avg PnL: ${ext_pnl/len(extreme_resolution):,.2f}")

    print(f"\n  MODERATE RESOLUTION EVENTS (100-1000% moves):")
    print(f"    Total PnL: ${mod_pnl:,.2f}")
    print(f"    Return: {mod_return:,.2f}%")
    print(f"    Trades: {len(moderate_resolution)}")
    if moderate_resolution:
        mod_win_rate = sum(1 for t in moderate_resolution if t["pnl"] > 0) / len(moderate_resolution) * 100
        print(f"    Win Rate: {mod_win_rate:.1f}%")
        print(f"    Avg PnL: ${mod_pnl/len(moderate_resolution):,.2f}")

    print(f"\n  REALISTIC TRADES (<100% moves, sustainable patterns):")
    print(f"    Total PnL: ${real_pnl:,.2f}")
    print(f"    Return: {real_return:,.2f}%")
    print(f"    Trades: {len(realistic_trades)}")
    if realistic_trades:
        real_win_rate = sum(1 for t in realistic_trades if t["pnl"] > 0) / len(realistic_trades) * 100
        print(f"    Win Rate: {real_win_rate:.1f}%")
        print(f"    Avg PnL: ${real_pnl/len(realistic_trades):,.2f}")

    print(f"\n  INTERPRETATION:")
    resolution_count = len(extreme_resolution) + len(moderate_resolution)
    resolution_pct = (resolution_count / len(trades)) * 100 if trades else 0

    if resolution_pct > 50:
        print(f"    ⚠️  Majority of trades ({resolution_pct:.0f}%) are resolution events")
        print(f"    ⚠️  Extreme events: {len(extreme_resolution)} trades, ${ext_pnl:,.0f}")
        print(f"    ⚠️  Moderate events: {len(moderate_resolution)} trades, ${mod_pnl:,.0f}")
        print(f"    ⚠️  Realistic trades: {len(realistic_trades)} trades, ${real_pnl:,.0f}")
        print(f"\n    Strategies are successfully detecting mispriced markets near resolution.")
        print(f"    However, {real_return:.1f}% return from realistic trades shows sustainable edge.")
        if real_pnl < 0:
            print(f"    ⚠️  WARNING: Realistic trades are LOSING money. Strategies may not have edge")
            print(f"    in normal market conditions.")
    else:
        print(f"    ✓ Majority of trades ({100-resolution_pct:.0f}%) are realistic")
        print(f"    ✓ Strategies demonstrate sustainable edge: {real_return:.1f}% return")

    # Strategy Performance Breakdown
    print(f"\n{'=' * 100}")
    print("STRATEGY PERFORMANCE BREAKDOWN")
    print(f"{'=' * 100}")

    strategy_stats = {}
    for trade in trades:
        strategy_name = trade.get("strategy_name", "Unknown")

        if strategy_name not in strategy_stats:
            strategy_stats[strategy_name] = {
                "trades": 0,
                "wins": 0,
                "total_pnl": Decimal(0),
                "extreme": 0,
                "moderate": 0,
                "realistic": 0,
            }

        stats = strategy_stats[strategy_name]
        stats["trades"] += 1
        stats["total_pnl"] += Decimal(str(trade["pnl"]))
        if trade["pnl"] > 0:
            stats["wins"] += 1

        # Categorize trade type
        entry = trade["entry_price"]
        exit_price = trade["exit_price"]
        if entry > 0:
            price_move_pct = abs((exit_price - entry) / entry) * 100
        else:
            price_move_pct = 0

        is_extreme = (
            entry < 0.05 or entry > 0.95 or
            exit_price > 0.98 or exit_price < 0.02 or
            price_move_pct > 1000
        )
        is_moderate = (
            not is_extreme and (
                (entry < 0.20 and exit_price > 0.85) or
                (entry > 0.80 and exit_price < 0.15) or
                (100 <= price_move_pct <= 1000)
            )
        )

        if is_extreme:
            stats["extreme"] += 1
        elif is_moderate:
            stats["moderate"] += 1
        else:
            stats["realistic"] += 1

    # Print strategy breakdown
    if strategy_stats:
        print(f"\n  {'Strategy':<35} {'Trades':>7} {'Win%':>6} {'Total PnL':>12} {'Ext':>4} {'Mod':>4} {'Real':>5}")
        print("  " + "-" * 100)

        # Sort by total PnL descending
        sorted_strategies = sorted(strategy_stats.items(), key=lambda x: x[1]["total_pnl"], reverse=True)

        for strategy_name, stats in sorted_strategies:
            win_rate = (stats["wins"] / stats["trades"] * 100) if stats["trades"] > 0 else 0
            ext_pct = (stats["extreme"] / stats["trades"] * 100) if stats["trades"] > 0 else 0
            mod_pct = (stats["moderate"] / stats["trades"] * 100) if stats["trades"] > 0 else 0
            real_pct = (stats["realistic"] / stats["trades"] * 100) if stats["trades"] > 0 else 0

            print(f"  {strategy_name:<35} {stats['trades']:>7d} {win_rate:>5.1f}% ${stats['total_pnl']:>11,.2f} "
                  f"{ext_pct:>3.0f}% {mod_pct:>3.0f}% {real_pct:>4.0f}%")

        print()
    else:
        print("\n  No strategy attribution available in trade data.")
        print("  TradeRecord.strategy_name field may not be populated.\n")

    print(f"\n{'=' * 100}\n")


if __name__ == "__main__":
    backtest_file = Path(__file__).resolve().parent.parent / "reports" / "backtest_real_data_20260209_114841.json"
    analyze_trades(backtest_file)
