#!/usr/bin/env python3
"""
Comprehensive analysis of data collection quality for world-class trading.

Checks:
1. Market coverage and metadata completeness
2. Price data freshness and coverage
3. Volume/liquidity data availability
4. OHLCV bar coverage and freshness
5. Orderbook data availability
6. Data integration (do all pieces work together?)
"""

import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

os.environ.setdefault("ENV", "production")

from sqlalchemy import create_engine, text

# Simple tabulate function (avoid external dependency)
def simple_table(rows, headers):
    if not rows:
        return "No data"
    col_widths = [len(str(h)) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            col_widths[i] = max(col_widths[i], len(str(cell)))

    # Header
    result = "  ".join(str(h).ljust(col_widths[i]) for i, h in enumerate(headers)) + "\n"
    result += "  ".join("-" * col_widths[i] for i in range(len(headers))) + "\n"

    # Rows
    for row in rows:
        result += "  ".join(str(cell).ljust(col_widths[i]) for i, cell in enumerate(row)) + "\n"
    return result


def main():
    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        print("ERROR: DATABASE_URL not found")
        sys.exit(1)

    engine = create_engine(db_url)

    print("=" * 100)
    print("TRADING DATA QUALITY ANALYSIS")
    print(f"Generated: {datetime.now(timezone.utc).isoformat()}Z")
    print("=" * 100)

    with engine.connect() as conn:
        # === 1. MARKET COVERAGE ===
        print("\n" + "=" * 100)
        print("1. MARKET COVERAGE & METADATA QUALITY")
        print("=" * 100)

        market_stats = conn.execute(text("""
            SELECT
                COUNT(*) as total_markets,
                COUNT(CASE WHEN status = 'open' THEN 1 END) as open_markets,
                COUNT(CASE WHEN status = 'closed' THEN 1 END) as closed_markets,
                COUNT(CASE WHEN condition_id IS NOT NULL THEN 1 END) as has_condition_id,
                COUNT(CASE WHEN volume_24h IS NOT NULL AND volume_24h > 0 THEN 1 END) as has_volume,
                COUNT(CASE WHEN liquidity IS NOT NULL AND liquidity > 0 THEN 1 END) as has_liquidity,
                MAX(updated_at) as latest_update,
                EXTRACT(EPOCH FROM (NOW() - MAX(updated_at)))/60 as minutes_since_update
            FROM markets
        """)).fetchone()

        print(f"\nTotal Markets: {market_stats[0]:,}")
        print(f"  Open: {market_stats[1]:,} ({market_stats[1]/market_stats[0]*100:.1f}%)")
        print(f"  Closed: {market_stats[2]:,}")
        print(f"\nMetadata Completeness:")
        print(f"  Has condition_id: {market_stats[3]:,} ({market_stats[3]/market_stats[0]*100:.1f}%)")
        print(f"  Has volume_24h > 0: {market_stats[4]:,} ({market_stats[4]/market_stats[0]*100:.1f}%)")
        print(f"  Has liquidity > 0: {market_stats[5]:,} ({market_stats[5]/market_stats[0]*100:.1f}%)")
        print(f"\nLatest Update: {market_stats[6]} ({market_stats[7]:.1f} minutes ago)")

        # Critical gap check
        if market_stats[4] == 0:
            print("\n⚠️  CRITICAL: NO VOLUME DATA! Cannot prioritize liquid markets for trading.")
        if market_stats[5] == 0:
            print("⚠️  CRITICAL: NO LIQUIDITY DATA! Cannot estimate market depth.")

        # === 2. OUTCOME/PRICE DATA ===
        print("\n" + "=" * 100)
        print("2. OUTCOME & PRICE DATA")
        print("=" * 100)

        outcome_stats = conn.execute(text("""
            SELECT
                COUNT(*) as total_outcomes,
                COUNT(CASE WHEN clob_token_id IS NOT NULL THEN 1 END) as has_clob_token,
                COUNT(CASE WHEN price IS NOT NULL THEN 1 END) as has_price,
                COUNT(CASE WHEN price IS NOT NULL AND updated_at > NOW() - INTERVAL '5 minutes' THEN 1 END) as fresh_price,
                MAX(updated_at) as latest_update,
                EXTRACT(EPOCH FROM (NOW() - MAX(updated_at)))/60 as minutes_since_update
            FROM outcomes
        """)).fetchone()

        print(f"\nTotal Outcomes: {outcome_stats[0]:,}")
        print(f"  Has clob_token_id: {outcome_stats[1]:,} ({outcome_stats[1]/outcome_stats[0]*100:.1f}%)")
        print(f"  Has current price: {outcome_stats[2]:,} ({outcome_stats[2]/outcome_stats[0]*100:.1f}%)")
        print(f"  Fresh price (< 5 min): {outcome_stats[3]:,} ({outcome_stats[3]/outcome_stats[0]*100:.1f}%)")
        print(f"\nLatest Update: {outcome_stats[4]} ({outcome_stats[5]:.1f} minutes ago)")

        if outcome_stats[2] == 0:
            print("\n⚠️  CRITICAL: NO PRICE DATA! Cannot identify trading opportunities.")
        elif outcome_stats[3] < outcome_stats[2] * 0.1:
            print(f"\n⚠️  WARNING: Only {outcome_stats[3]/outcome_stats[0]*100:.1f}% of prices are fresh.")

        # === 3. OHLCV DATA ===
        print("\n" + "=" * 100)
        print("3. OHLCV BAR DATA (Historical Price Candles)")
        print("=" * 100)

        ohlcv_stats = conn.execute(text("""
            SELECT
                COUNT(*) as total_bars,
                COUNT(DISTINCT market_id) as unique_markets,
                COUNT(CASE WHEN created_at > NOW() - INTERVAL '5 minutes' THEN 1 END) as bars_last_5min,
                COUNT(CASE WHEN created_at > NOW() - INTERVAL '1 hour' THEN 1 END) as bars_last_hour,
                MAX(created_at) as latest_bar,
                EXTRACT(EPOCH FROM (NOW() - MAX(created_at)))/60 as minutes_since_latest
            FROM ohlcv_bars
        """)).fetchone()

        print(f"\nTotal OHLCV Bars: {ohlcv_stats[0]:,}")
        print(f"Unique Markets Covered: {ohlcv_stats[1]:,}")
        print(f"Bars in Last 5 Minutes: {ohlcv_stats[2]:,}")
        print(f"Bars in Last Hour: {ohlcv_stats[3]:,}")
        print(f"Latest Bar: {ohlcv_stats[4]} ({ohlcv_stats[5]:.1f} minutes ago)")

        # Check coverage by timeframe
        timeframe_coverage = conn.execute(text("""
            SELECT
                timeframe,
                COUNT(*) as bars,
                COUNT(DISTINCT market_id) as markets,
                MAX(created_at) as latest
            FROM ohlcv_bars
            WHERE created_at > NOW() - INTERVAL '1 hour'
            GROUP BY timeframe
            ORDER BY timeframe
        """)).fetchall()

        if timeframe_coverage:
            print("\nTimeframe Coverage (last hour):")
            headers = ["Timeframe", "Bars", "Markets", "Latest Update"]
            rows = [[tf, bars, mkts, latest] for tf, bars, mkts, latest in timeframe_coverage]
            print(simple_table(rows, headers))

        if ohlcv_stats[5] > 10:
            print(f"\n⚠️  WARNING: OHLCV data is stale ({ohlcv_stats[5]:.0f} minutes old)")

        # === 4. ORDERBOOK DATA ===
        print("\n" + "=" * 100)
        print("4. ORDERBOOK DATA (Market Depth)")
        print("=" * 100)

        orderbook_stats = conn.execute(text("""
            SELECT
                COUNT(*) as total_snapshots,
                COUNT(DISTINCT market_id) as unique_markets,
                COUNT(CASE WHEN created_at > NOW() - INTERVAL '5 minutes' THEN 1 END) as snapshots_last_5min,
                COUNT(CASE WHEN created_at > NOW() - INTERVAL '1 hour' THEN 1 END) as snapshots_last_hour,
                MAX(created_at) as latest_snapshot,
                EXTRACT(EPOCH FROM (NOW() - MAX(created_at)))/60 as minutes_since_latest
            FROM orderbook_snapshots
        """)).fetchone()

        print(f"\nTotal Orderbook Snapshots: {orderbook_stats[0]:,}")
        print(f"Unique Markets Covered: {orderbook_stats[1]:,}")
        print(f"Snapshots in Last 5 Minutes: {orderbook_stats[2]:,}")
        print(f"Snapshots in Last Hour: {orderbook_stats[3]:,}")
        if orderbook_stats[4]:
            print(f"Latest Snapshot: {orderbook_stats[4]} ({orderbook_stats[5]:.1f} minutes ago)")
        else:
            print("Latest Snapshot: None")

        if orderbook_stats[0] == 0:
            print("\n⚠️  CRITICAL: NO ORDERBOOK DATA! Cannot estimate slippage or position size.")
        elif orderbook_stats[5] and orderbook_stats[5] > 10:
            print(f"\n⚠️  WARNING: Orderbook data is stale ({orderbook_stats[5]:.0f} minutes old)")

        # === 5. DATA INTEGRATION ===
        print("\n" + "=" * 100)
        print("5. DATA INTEGRATION (Do all pieces work together?)")
        print("=" * 100)

        integration_check = conn.execute(text("""
            SELECT
                m.id,
                m.question,
                m.volume_24h,
                m.liquidity,
                COUNT(DISTINCT ob.created_at) as orderbook_snapshots,
                COUNT(DISTINCT o.id) as outcomes,
                MAX(o.price) as latest_price,
                COUNT(DISTINCT oh.id) as ohlcv_bars
            FROM markets m
            LEFT JOIN outcomes o ON o.market_id = m.id
            LEFT JOIN orderbook_snapshots ob ON ob.market_id = m.id
            LEFT JOIN ohlcv_bars oh ON oh.market_id = m.id
            WHERE m.status = 'open'
            GROUP BY m.id, m.question, m.volume_24h, m.liquidity
            ORDER BY orderbook_snapshots DESC, ohlcv_bars DESC
            LIMIT 10
        """)).fetchall()

        print("\nTop 10 Markets by Data Completeness:")
        headers = ["Market", "Vol 24h", "Liquidity", "Orderbooks", "Outcomes", "Price", "OHLCV Bars"]
        rows = []
        for row in integration_check:
            market_name = (row[1][:50] + "...") if len(row[1]) > 50 else row[1]
            rows.append([
                market_name,
                f"${row[2]:.0f}" if row[2] else "N/A",
                f"${row[3]:.0f}" if row[3] else "N/A",
                row[4],
                row[5],
                f"{float(row[6]):.3f}" if row[6] else "N/A",
                row[7]
            ])
        print(simple_table(rows, headers))

        # Check how many markets have complete data
        complete_data = conn.execute(text("""
            SELECT
                COUNT(DISTINCT m.id) as markets_with_all_data
            FROM markets m
            JOIN outcomes o ON o.market_id = m.id
            LEFT JOIN ohlcv_bars oh ON oh.market_id = m.id AND oh.created_at > NOW() - INTERVAL '1 hour'
            LEFT JOIN orderbook_snapshots ob ON ob.market_id = m.id AND ob.created_at > NOW() - INTERVAL '1 hour'
            WHERE m.status = 'open'
            AND o.price IS NOT NULL
            AND oh.id IS NOT NULL
            AND ob.id IS NOT NULL
        """)).scalar()

        open_markets = market_stats[1]
        print(f"\nMarkets with Complete Fresh Data (price + OHLCV + orderbook in last hour): {complete_data:,} / {open_markets:,} ({complete_data/open_markets*100:.1f}%)")

        # === 6. SUMMARY ===
        print("\n" + "=" * 100)
        print("6. TRADING READINESS SUMMARY")
        print("=" * 100)

        issues = []
        if market_stats[4] == 0:
            issues.append("❌ CRITICAL: No volume_24h data (cannot prioritize liquid markets)")
        if market_stats[5] == 0:
            issues.append("❌ CRITICAL: No liquidity data (cannot estimate market depth)")
        if outcome_stats[2] == 0:
            issues.append("❌ CRITICAL: No price data (cannot identify opportunities)")
        if orderbook_stats[0] == 0:
            issues.append("❌ CRITICAL: No orderbook data (cannot estimate slippage)")

        if ohlcv_stats[5] and ohlcv_stats[5] > 10:
            issues.append(f"⚠️  WARNING: OHLCV data is stale ({ohlcv_stats[5]:.0f} min old)")
        if orderbook_stats[5] and orderbook_stats[5] > 10:
            issues.append(f"⚠️  WARNING: Orderbook data is stale ({orderbook_stats[5]:.0f} min old)")
        if outcome_stats[3] < outcome_stats[0] * 0.1:
            issues.append(f"⚠️  WARNING: Only {outcome_stats[3]/outcome_stats[0]*100:.1f}% of prices are fresh")

        if issues:
            print("\n🚨 ISSUES REQUIRING ATTENTION:")
            for issue in issues:
                print(f"  {issue}")
        else:
            print("\n✅ All critical data streams are functioning properly!")

        print(f"\n📊 Trading Readiness Score: {max(0, 100 - len(issues) * 20)}/100")
        print("=" * 100)


if __name__ == "__main__":
    main()
