#!/usr/bin/env python3
"""
Insider Detection Category Baseline Analysis.

Collects per-category data to inform category-specific insider detection tuning.
Run against production database to understand what insider detection looks like
across different market categories BEFORE setting any category-specific thresholds.

Outputs:
  reports/analysis/insider_category_baseline.md

Usage:
  python scripts/analysis/insider_category_baseline.py

Requires DATABASE_URL environment variable.
"""

import asyncio
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

# Add project root to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root / "src"))


async def get_session() -> AsyncSession:
    """Create async database session."""
    database_url = os.environ.get("DATABASE_URL", "")
    if not database_url:
        print("ERROR: DATABASE_URL not set")
        sys.exit(1)

    # Convert postgres:// to postgresql+asyncpg://
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+asyncpg://", 1)

    engine = create_async_engine(database_url, echo=False, pool_recycle=280)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return async_session()


async def query_market_volume_by_category(session: AsyncSession) -> dict:
    """Get volume and liquidity distribution per category."""
    query = text("""
        SELECT
            COALESCE(category, 'Unknown') as category,
            COUNT(*) as market_count,
            ROUND(AVG(volume_24h)::numeric, 2) as avg_volume_24h,
            ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY volume_24h)::numeric, 2) as median_volume_24h,
            ROUND(AVG(liquidity)::numeric, 2) as avg_liquidity,
            ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY liquidity)::numeric, 2) as median_liquidity,
            SUM(volume_24h) as total_volume_24h
        FROM markets
        WHERE status IN ('open', 'OPEN')
        GROUP BY COALESCE(category, 'Unknown')
        ORDER BY total_volume_24h DESC NULLS LAST
    """)
    result = await session.execute(query)
    rows = result.fetchall()
    return {
        "columns": ["category", "market_count", "avg_volume_24h", "median_volume_24h",
                     "avg_liquidity", "median_liquidity", "total_volume_24h"],
        "rows": [dict(zip(["category", "market_count", "avg_volume_24h", "median_volume_24h",
                           "avg_liquidity", "median_liquidity", "total_volume_24h"],
                          [r.category, r.market_count, r.avg_volume_24h, r.median_volume_24h,
                           r.avg_liquidity, r.median_liquidity, r.total_volume_24h]))
                 for r in rows]
    }


async def query_insider_signals_by_category(session: AsyncSession) -> dict:
    """Get insider signal distribution per market category."""
    query = text("""
        SELECT
            COALESCE(m.category, 'Unknown') as category,
            COUNT(*) as signal_count,
            ROUND(AVG(its.strength)::numeric, 3) as avg_strength,
            ROUND(AVG(its.confidence)::numeric, 3) as avg_confidence,
            ROUND(AVG(its.false_positive_probability)::numeric, 3) as avg_fp_prob,
            ROUND(AVG(its.category_accuracy_score)::numeric, 3) as avg_category_accuracy_score,
            COUNT(CASE WHEN its.strength >= 0.7 THEN 1 END) as high_strength_count,
            COUNT(CASE WHEN its.status = 'active' THEN 1 END) as active_count,
            ARRAY_AGG(DISTINCT its.source_type) as source_types
        FROM insider_trading_signals its
        JOIN markets m ON its.market_id = m.id
        GROUP BY COALESCE(m.category, 'Unknown')
        ORDER BY signal_count DESC
    """)
    result = await session.execute(query)
    rows = result.fetchall()
    return {
        "columns": ["category", "signal_count", "avg_strength", "avg_confidence",
                     "avg_fp_prob", "avg_cat_acc_score", "high_strength", "active", "source_types"],
        "rows": [dict(zip(["category", "signal_count", "avg_strength", "avg_confidence",
                           "avg_fp_prob", "avg_cat_acc_score", "high_strength", "active", "source_types"],
                          [r.category, r.signal_count, r.avg_strength, r.avg_confidence,
                           r.avg_fp_prob, r.avg_category_accuracy_score, r.high_strength_count,
                           r.active_count, r.source_types]))
                 for r in rows]
    }


async def query_fresh_wallet_alerts_by_category(session: AsyncSession) -> dict:
    """Get fresh wallet alert distribution per category."""
    query = text("""
        SELECT
            COALESCE(market_category, 'Unknown') as category,
            COUNT(*) as alert_count,
            ROUND(AVG(suspicion_score)::numeric, 3) as avg_suspicion,
            ROUND(AVG(confidence)::numeric, 3) as avg_confidence,
            ROUND(AVG(trade_size_usd)::numeric, 2) as avg_trade_size,
            ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY trade_size_usd)::numeric, 2) as median_trade_size,
            ROUND(AVG(position_pct_of_liquidity)::numeric, 4) as avg_liquidity_pct,
            COUNT(CASE WHEN suspicion_score >= 0.7 THEN 1 END) as high_suspicion_count
        FROM fresh_wallet_alerts
        GROUP BY COALESCE(market_category, 'Unknown')
        ORDER BY alert_count DESC
    """)
    result = await session.execute(query)
    rows = result.fetchall()
    return {
        "columns": ["category", "alert_count", "avg_suspicion", "avg_confidence",
                     "avg_trade_size", "median_trade_size", "avg_liquidity_pct", "high_suspicion"],
        "rows": [dict(zip(["category", "alert_count", "avg_suspicion", "avg_confidence",
                           "avg_trade_size", "median_trade_size", "avg_liquidity_pct", "high_suspicion"],
                          [r.category, r.alert_count, r.avg_suspicion, r.avg_confidence,
                           r.avg_trade_size, r.median_trade_size, r.avg_liquidity_pct,
                           r.high_suspicion_count]))
                 for r in rows]
    }


async def query_trader_category_accuracy(session: AsyncSession) -> dict:
    """Get trader accuracy distribution per category (if populated)."""
    query = text("""
        SELECT
            category,
            COUNT(*) as trader_count,
            ROUND(AVG(accuracy)::numeric, 3) as avg_accuracy,
            ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY accuracy)::numeric, 3) as median_accuracy,
            ROUND(PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY accuracy)::numeric, 3) as p75_accuracy,
            ROUND(PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY accuracy)::numeric, 3) as p90_accuracy,
            ROUND(AVG(total_positions)::numeric, 1) as avg_positions,
            COUNT(CASE WHEN accuracy >= 0.80 THEN 1 END) as above_80_pct,
            COUNT(CASE WHEN accuracy >= 0.72 THEN 1 END) as above_72_pct
        FROM trader_category_accuracy
        WHERE total_positions >= 5
        GROUP BY category
        ORDER BY trader_count DESC
    """)
    result = await session.execute(query)
    rows = result.fetchall()
    return {
        "columns": ["category", "trader_count", "avg_accuracy", "median_accuracy",
                     "p75_accuracy", "p90_accuracy", "avg_positions", "above_80%", "above_72%"],
        "rows": [dict(zip(["category", "trader_count", "avg_accuracy", "median_accuracy",
                           "p75_accuracy", "p90_accuracy", "avg_positions", "above_80%", "above_72%"],
                          [r.category, r.trader_count, r.avg_accuracy, r.median_accuracy,
                           r.p75_accuracy, r.p90_accuracy, r.avg_positions,
                           r.above_80_pct, r.above_72_pct]))
                 for r in rows]
    }


async def query_prenews_timing_by_category(session: AsyncSession) -> dict:
    """Analyze when suspicious trades happen relative to resolution, per category."""
    query = text("""
        WITH trade_timing AS (
            SELECT
                COALESCE(m.category, 'Unknown') as category,
                wt.timestamp as trade_time,
                m.end_date as resolution_time,
                EXTRACT(EPOCH FROM (m.end_date - wt.timestamp)) / 3600 as hours_before_resolution,
                wt.size_usd,
                wt.is_large_trade
            FROM wallet_trades wt
            JOIN markets m ON wt.market_id = m.id
            WHERE m.end_date IS NOT NULL
              AND wt.timestamp < m.end_date
              AND wt.is_large_trade = TRUE
              AND wt.size_usd >= 1000
        )
        SELECT
            category,
            COUNT(*) as large_trade_count,
            ROUND(AVG(hours_before_resolution)::numeric, 1) as avg_hours_before,
            ROUND(PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY hours_before_resolution)::numeric, 1) as p25_hours,
            ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY hours_before_resolution)::numeric, 1) as median_hours,
            ROUND(PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY hours_before_resolution)::numeric, 1) as p75_hours,
            COUNT(CASE WHEN hours_before_resolution <= 24 THEN 1 END) as within_24h,
            COUNT(CASE WHEN hours_before_resolution <= 48 THEN 1 END) as within_48h,
            COUNT(CASE WHEN hours_before_resolution <= 168 THEN 1 END) as within_7d
        FROM trade_timing
        WHERE hours_before_resolution > 0
        GROUP BY category
        ORDER BY large_trade_count DESC
    """)
    result = await session.execute(query)
    rows = result.fetchall()
    return {
        "columns": ["category", "large_trades", "avg_hrs_before", "p25_hrs", "median_hrs",
                     "p75_hrs", "within_24h", "within_48h", "within_7d"],
        "rows": [dict(zip(["category", "large_trades", "avg_hrs_before", "p25_hrs", "median_hrs",
                           "p75_hrs", "within_24h", "within_48h", "within_7d"],
                          [r.category, r.large_trade_count, r.avg_hours_before, r.p25_hours,
                           r.median_hours, r.p75_hours, r.within_24h, r.within_48h,
                           r.within_7d]))
                 for r in rows]
    }


async def query_category_coverage(session: AsyncSession) -> dict:
    """Check how many markets have category data vs NULL."""
    query = text("""
        SELECT
            CASE WHEN category IS NOT NULL AND category != '' THEN 'has_category'
                 ELSE 'no_category' END as coverage_status,
            COUNT(*) as market_count,
            COUNT(CASE WHEN status IN ('open', 'OPEN') THEN 1 END) as open_count,
            COUNT(CASE WHEN status = 'resolved' THEN 1 END) as resolved_count
        FROM markets
        GROUP BY
            CASE WHEN category IS NOT NULL AND category != '' THEN 'has_category'
                 ELSE 'no_category' END
    """)
    result = await session.execute(query)
    rows = result.fetchall()
    return {
        "columns": ["coverage_status", "market_count", "open_count", "resolved_count"],
        "rows": [{"coverage_status": r.coverage_status, "market_count": r.market_count,
                  "open_count": r.open_count, "resolved_count": r.resolved_count}
                 for r in rows]
    }


def format_table(data: dict) -> str:
    """Format query results as markdown table."""
    if not data.get("rows"):
        return "*No data available*\n"

    columns = data.get("columns", list(data["rows"][0].keys()))
    header = "| " + " | ".join(str(c) for c in columns) + " |"
    separator = "| " + " | ".join("---" for _ in columns) + " |"

    lines = [header, separator]
    for row in data["rows"]:
        values = [str(row.get(c, "")) for c in columns]
        lines.append("| " + " | ".join(values) + " |")

    return "\n".join(lines) + "\n"


async def main():
    print("Connecting to database...")
    session = await get_session()

    report_lines = []
    report_lines.append("# Insider Detection Category Baseline Report")
    report_lines.append(f"\nGenerated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}\n")
    report_lines.append("---\n")

    # 1. Category coverage
    print("Querying category coverage...")
    try:
        coverage = await query_category_coverage(session)
        report_lines.append("## 1. Category Data Coverage\n")
        report_lines.append("How many markets have category data populated?\n")
        report_lines.append(format_table(coverage))

        # Also show the actual category values
        cat_query = text("""
            SELECT COALESCE(category, 'NULL') as category,
                   COUNT(*) as total,
                   COUNT(CASE WHEN status IN ('open', 'OPEN') THEN 1 END) as open_markets,
                   COUNT(CASE WHEN status = 'resolved' THEN 1 END) as resolved_markets
            FROM markets
            WHERE category IS NOT NULL AND category != ''
            GROUP BY category
            ORDER BY total DESC
        """)
        result = await session.execute(cat_query)
        cat_rows = result.fetchall()
        report_lines.append("\n### Category Distribution\n")
        report_lines.append("| category | total | open | resolved |")
        report_lines.append("| --- | --- | --- | --- |")
        for r in cat_rows:
            report_lines.append(f"| {r.category} | {r.total} | {r.open_markets} | {r.resolved_markets} |")
        report_lines.append("")
    except Exception as e:
        report_lines.append(f"## 1. Category Data Coverage\n\n*Query failed: {e}*\n")

    # 2. Market volume by category
    print("Querying market volume by category...")
    try:
        volume = await query_market_volume_by_category(session)
        report_lines.append("## 2. Market Volume & Liquidity by Category (Open Markets)\n")
        report_lines.append("Open markets only. Shows what 'large position' and 'niche market' mean per category.\n")
        report_lines.append(format_table(volume))

        # Also show volume_total for ALL markets (including resolved)
        all_vol_query = text("""
            SELECT
                COALESCE(category, 'Unknown') as category,
                COUNT(*) as market_count,
                ROUND(AVG(volume_total)::numeric, 2) as avg_volume_total,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY volume_total)::numeric, 2) as median_volume_total,
                SUM(volume_total) as sum_volume_total
            FROM markets
            WHERE category IS NOT NULL AND category != ''
            GROUP BY category
            ORDER BY sum_volume_total DESC NULLS LAST
        """)
        result = await session.execute(all_vol_query)
        all_vol_rows = result.fetchall()
        if all_vol_rows:
            report_lines.append("\n### Total Volume by Category (All Markets, Including Resolved)\n")
            report_lines.append("| category | market_count | avg_volume_total | median_volume_total | sum_volume_total |")
            report_lines.append("| --- | --- | --- | --- | --- |")
            for r in all_vol_rows:
                report_lines.append(f"| {r.category} | {r.market_count} | {r.avg_volume_total} | {r.median_volume_total} | {r.sum_volume_total} |")
            report_lines.append("")
        report_lines.append("\n**Implications for position thresholds:**\n")
        for row in volume.get("rows", []):
            cat = row["category"]
            median_vol = row.get("median_volume_24h") or 0
            median_liq = row.get("median_liquidity") or 0
            report_lines.append(f"- **{cat}**: Median volume ${median_vol:,.0f}, median liquidity ${median_liq:,.0f}")
            if median_liq > 0:
                pct_1500 = (1500 / float(median_liq)) * 100
                pct_3000 = (3000 / float(median_liq)) * 100
                report_lines.append(f"  - $1.5K = {pct_1500:.1f}% of median liquidity, $3K = {pct_3000:.1f}%")
        report_lines.append("")
    except Exception as e:
        report_lines.append(f"## 2. Market Volume by Category\n\n*Query failed: {e}*\n")

    # 3. Insider signals by category
    print("Querying insider signals by category...")
    try:
        # First check data quality
        diag_query = text("""
            SELECT COUNT(*) as total,
                   COUNT(CASE WHEN market_id LIKE 'test_%' THEN 1 END) as test_ids
            FROM insider_trading_signals
        """)
        diag = await session.execute(diag_query)
        diag_row = diag.fetchone()
        report_lines.append("## 3. Insider Trading Signals by Category\n")
        report_lines.append(f"Total signals: {diag_row.total}, test market IDs: {diag_row.test_ids}\n")
        if diag_row.test_ids == diag_row.total and diag_row.total > 0:
            report_lines.append("*All insider signals reference test market IDs — "
                                "no production data available locally. Run against production DB for real results.*\n")
        else:
            signals = await query_insider_signals_by_category(session)
            report_lines.append("JOINs insider_trading_signals to markets table for category.\n")
            report_lines.append(format_table(signals))
    except Exception as e:
        report_lines.append(f"## 3. Insider Signals by Category\n\n*Query failed: {e}*\n")

    # 4. Fresh wallet alerts by category
    print("Querying fresh wallet alerts by category...")
    try:
        alerts = await query_fresh_wallet_alerts_by_category(session)
        report_lines.append("## 4. Fresh Wallet Alerts by Category\n")
        report_lines.append("Uses market_category stored in fresh_wallet_alerts table.\n")
        report_lines.append(format_table(alerts))
        report_lines.append("\n**Key question:** How many alerts have NULL category? ")
        null_count = sum(1 for r in alerts.get("rows", []) if r["category"] == "Unknown")
        total_count = sum(r["alert_count"] for r in alerts.get("rows", []))
        null_alerts = sum(r["alert_count"] for r in alerts.get("rows", []) if r["category"] == "Unknown")
        report_lines.append(f"{null_alerts}/{total_count} alerts ({null_alerts/total_count*100:.0f}% if total > 0) have Unknown category.\n" if total_count > 0 else "No alerts found.\n")
    except Exception as e:
        report_lines.append(f"## 4. Fresh Wallet Alerts by Category\n\n*Query failed: {e}*\n")

    # 5. Trader category accuracy
    print("Querying trader category accuracy...")
    try:
        accuracy = await query_trader_category_accuracy(session)
        report_lines.append("## 5. Trader Accuracy by Category\n")
        report_lines.append("From trader_category_accuracy table (min 5 positions per category).\n")
        if accuracy.get("rows"):
            report_lines.append(format_table(accuracy))
            report_lines.append("\n**Implications for category specialist thresholds:**\n")
            for row in accuracy.get("rows", []):
                cat = row["category"]
                p90 = row.get("p90_accuracy") or 0
                above_80 = row.get("above_80%", 0)
                total = row.get("trader_count", 0)
                report_lines.append(f"- **{cat}**: P90 accuracy = {float(p90):.1%}, "
                                    f"{above_80}/{total} traders above 80%")
            report_lines.append("")
            report_lines.append("If >20% of traders in a category have >80% accuracy, "
                                "the threshold should be RAISED (80% is normal, not suspicious).\n")
        else:
            report_lines.append("*Table is empty — trader_category_accuracy has not been populated yet.*\n")
            report_lines.append("This table will be populated after the Phase 1 code changes are deployed ")
            report_lines.append("and the insider detection pipeline runs for at least one cycle.\n")
    except Exception as e:
        report_lines.append(f"## 5. Trader Accuracy by Category\n\n*Query failed: {e}*\n")

    # 6. Pre-news timing by category
    print("Querying pre-news timing by category...")
    try:
        timing = await query_prenews_timing_by_category(session)
        report_lines.append("## 6. Large Trade Timing Relative to Resolution\n")
        report_lines.append("For large trades (>$1K) before resolved markets. "
                            "Shows when suspicious trades happen per category.\n")
        report_lines.append(format_table(timing))
        report_lines.append("\n**Implications for prenews window tuning:**\n")
        for row in timing.get("rows", []):
            cat = row["category"]
            median = row.get("median_hrs") or 0
            within_48h = row.get("within_48h", 0)
            total = row.get("large_trades", 0)
            pct_48h = (within_48h / total * 100) if total > 0 else 0
            report_lines.append(f"- **{cat}**: Median {float(median):.0f}h before resolution, "
                                f"{pct_48h:.0f}% within 48h")
        report_lines.append("")
    except Exception as e:
        report_lines.append(f"## 6. Pre-News Timing by Category\n\n*Query failed: {e}*\n")

    # Summary
    report_lines.append("---\n")
    report_lines.append("## Summary & Next Steps\n")
    report_lines.append("1. Review per-category volume/liquidity to set appropriate position thresholds\n")
    report_lines.append("2. Review insider signal distribution to understand which categories are over/under-flagged\n")
    report_lines.append("3. Review trader accuracy distribution to set category specialist thresholds\n")
    report_lines.append("4. Review timing data to set appropriate prenews windows per category\n")
    report_lines.append("5. Use these numbers to populate `config/insider_detection_category_thresholds.yaml`\n")

    # Write report
    report_path = project_root / "reports" / "analysis" / "insider_category_baseline.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(report_lines))
    print(f"\nReport written to: {report_path}")

    await session.close()


if __name__ == "__main__":
    asyncio.run(main())
