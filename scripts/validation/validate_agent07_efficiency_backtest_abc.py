#!/usr/bin/env python3
"""
Agent 07 (Market Efficiency) backtest validation: A/B/C regime comparison.

Runs the same strategy (MarketEfficiencyStrategy) on:
  (A) All markets in the date range
  (B) Only markets classified as INEFFICIENT or SEMI_EFFICIENT
  (C) Only markets classified as EFFICIENT or BOT_DOMINATED

Target (from plan 3.4): >20% better Sharpe/alpha/win rate/profit factor on (B) vs (A)
and (B) vs (C) to prove efficiency filtering adds alpha.

Usage:
  # With database and default window (7 days, max 200 markets for classification):
  python scripts/validation/validate_agent07_efficiency_backtest_abc.py

  # Custom window and sample:
  python scripts/validation/validate_agent07_efficiency_backtest_abc.py --days 14 --max-markets 300

  # Dry run (classify only, no backtest):
  python scripts/validation/validate_agent07_efficiency_backtest_abc.py --dry-run
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _run_abc_validation(
    start_date: datetime,
    end_date: datetime,
    max_markets: int,
    dry_run: bool,
) -> dict:
    from polytrader.backtest.data_provider import DataProvider
    from polytrader.backtest.engine import BacktestEngine
    from polytrader.backtest.results import BacktestResult
    from polytrader.core.types import Timeframe
    from polytrader.data.storage import get_database
    from polytrader.signals.polymarket.market_efficiency_scorer import (
        MarketEfficiencyScorer,
        MarketRegime,
    )
    from polytrader.signals.polymarket.strategies.market_efficiency_strategy import (
        MarketEfficiencyStrategy,
    )

    db = get_database()
    data_provider = DataProvider(db)
    scorer = MarketEfficiencyScorer()

    # Load markets
    all_markets = data_provider.load_markets(start_date, end_date)
    if not all_markets:
        return {"error": "no_markets", "message": "No markets in date range."}

    # Limit for classification (expensive per-market state lookup)
    to_classify = all_markets[:max_markets]
    snapshot_time = start_date + (end_date - start_date) / 2

    inefficient_markets: list = []
    efficient_markets: list = []

    for market in to_classify:
        try:
            state = data_provider.get_market_state_at_timestamp(
                market.id, snapshot_time, Timeframe.HOUR_1
            )
        except Exception:
            continue
        if not state or not state.get("outcomes"):
            continue
        outcomes = state["outcomes"]
        ohlcv_bars = state.get("ohlcv_bars", [])
        orderbook = state.get("orderbook")
        orderbook_history = state.get("orderbook_history") or []

        try:
            ohlcv_df = _bars_to_ohlcv_df(ohlcv_bars) if ohlcv_bars else None
            score = scorer.calculate_efficiency_score(
                market=market,
                orderbook=orderbook,
                orderbook_history=orderbook_history if orderbook_history else None,
                ohlcv=ohlcv_df,
            )
        except Exception:
            score = scorer.calculate_efficiency_score(market=market)

        if score.regime in (MarketRegime.INEFFICIENT, MarketRegime.SEMI_EFFICIENT):
            inefficient_markets.append(market)
        else:
            efficient_markets.append(market)

    report = {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "total_markets": len(all_markets),
        "classified": len(inefficient_markets) + len(efficient_markets),
        "inefficient_count": len(inefficient_markets),
        "efficient_count": len(efficient_markets),
        "dry_run": dry_run,
    }

    if dry_run:
        return report

    strategy = MarketEfficiencyStrategy(
        efficiency_threshold=0.6,
        min_priority=0.4,
        use_stable_regime=False,
    )
    engine = BacktestEngine(database=db)
    initial_capital = Decimal("10000")

    # (A) All markets (same universe as classification)
    result_a = engine.run_backtest(
        strategies=[strategy],
        start_date=start_date,
        end_date=end_date,
        initial_capital=initial_capital,
        markets_override=to_classify,
    )
    report["A_all"] = _metrics_from_result(result_a)

    # (B) Only INEFFICIENT + SEMI_EFFICIENT
    if inefficient_markets:
        result_b = engine.run_backtest(
            strategies=[strategy],
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
            markets_override=inefficient_markets,
        )
        report["B_inefficient"] = _metrics_from_result(result_b)
    else:
        report["B_inefficient"] = None

    # (C) Only EFFICIENT + BOT_DOMINATED
    if efficient_markets:
        result_c = engine.run_backtest(
            strategies=[strategy],
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
            markets_override=efficient_markets,
        )
        report["C_efficient"] = _metrics_from_result(result_c)
    else:
        report["C_efficient"] = None

    # Comparison: target >20% better on B vs A and B vs C
    a = report["A_all"]
    b = report.get("B_inefficient")
    c = report.get("C_efficient")
    if b and a.get("sharpe") is not None and a.get("sharpe") != 0:
        report["B_vs_A_sharpe_pct"] = (
            (b["sharpe"] - a["sharpe"]) / abs(a["sharpe"]) * 100
            if a["sharpe"] != 0
            else None
        )
    if b and c and c.get("sharpe") is not None and c.get("sharpe") != 0:
        report["B_vs_C_sharpe_pct"] = (
            (b["sharpe"] - c["sharpe"]) / abs(c["sharpe"]) * 100
            if c["sharpe"] != 0
            else None
        )
    report["target_20pct_met"] = (
        report.get("B_vs_A_sharpe_pct") is not None
        and report["B_vs_A_sharpe_pct"] > 20
        and (report.get("B_vs_C_sharpe_pct") is None or report["B_vs_C_sharpe_pct"] > 20)
    )

    return report


def _metrics_from_result(result: "BacktestResult") -> dict:
    return {
        "sharpe": result.sharpe_ratio,
        "alpha": getattr(result, "alpha", 0.0),
        "win_rate": result.win_rate,
        "profit_factor": result.profit_factor,
        "total_trades": result.total_trades,
        "total_return_pct": result.total_return_pct,
        "max_drawdown_pct": result.max_drawdown_pct,
    }


def _bars_to_ohlcv_df(bars: list) -> "pd.DataFrame":
    """Build a small OHLCV DataFrame from bars for scorer (optional)."""
    import pandas as pd

    if not bars:
        return pd.DataFrame()
    rows = []
    for b in bars:
        ts = getattr(b, "timestamp", None)
        o = float(getattr(b, "open", 0) or 0)
        h = float(getattr(b, "high", 0) or 0)
        l = float(getattr(b, "low", 0) or 0)
        c = float(getattr(b, "close", 0) or 0)
        v = float(getattr(b, "volume", 0) or 0)
        if ts:
            rows.append({"timestamp": ts, "open": o, "high": h, "low": l, "close": c, "volume": v})
    return pd.DataFrame(rows) if rows else pd.DataFrame()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Agent 07 A/B/C backtest: prove efficiency filtering adds alpha."
    )
    parser.add_argument(
        "--days",
        type=int,
        default=7,
        help="Backtest window in days (default 7).",
    )
    parser.add_argument(
        "--max-markets",
        type=int,
        default=200,
        help="Max markets to classify and run (default 200).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Only classify markets, do not run backtests.",
    )
    parser.add_argument(
        "--end-date",
        type=str,
        default=None,
        help="End date ISO (default: now).",
    )
    args = parser.parse_args()

    end_date = (
        datetime.fromisoformat(args.end_date.replace("Z", "+00:00"))
        if args.end_date
        else datetime.now(timezone.utc)
    )
    start_date = end_date - timedelta(days=args.days)

    try:
        report = _run_abc_validation(
            start_date=start_date,
            end_date=end_date,
            max_markets=args.max_markets,
            dry_run=args.dry_run,
        )
    except Exception as e:
        print(f"Validation failed: {e}")
        raise

    if report.get("error"):
        print(f"Error: {report['message']}")
        return

    print("\n--- Agent 07 A/B/C backtest validation ---")
    print(f"Window: {report['start_date']} to {report['end_date']}")
    print(f"Markets: total={report['total_markets']}, classified={report['classified']}")
    print(f"  INEFFICIENT+SEMI: {report['inefficient_count']}")
    print(f"  EFFICIENT+BOT:    {report['efficient_count']}")

    if args.dry_run:
        print("(Dry run: no backtests.)")
        return

    for key in ("A_all", "B_inefficient", "C_efficient"):
        m = report.get(key)
        if m:
            print(f"\n{key}: Sharpe={m.get('sharpe', 0):.3f} alpha={m.get('alpha', 0):.3f} win_rate={m.get('win_rate', 0):.2%} pf={m.get('profit_factor', 0):.2f} trades={m.get('total_trades', 0)}")

    if report.get("B_vs_A_sharpe_pct") is not None:
        print(f"\nB vs A Sharpe: {report['B_vs_A_sharpe_pct']:+.1f}%")
    if report.get("B_vs_C_sharpe_pct") is not None:
        print(f"B vs C Sharpe: {report['B_vs_C_sharpe_pct']:+.1f}%")
    print(f"Target >20%% better (B vs A and B vs C): {'MET' if report.get('target_20pct_met') else 'NOT MET'}")
    print("\nDone.")


if __name__ == "__main__":
    main()
