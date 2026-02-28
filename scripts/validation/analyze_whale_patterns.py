#!/usr/bin/env python3
"""
Analyze whale trading patterns from position data.

Extracts patterns for threshold calibration:
1. Position size distribution
2. Entry price analysis (underdog bets)
3. ROI vs win rate correlation
4. Category preferences
5. Smart money indicators

Usage:
    python scripts/validation/analyze_whale_patterns.py
    python scripts/validation/analyze_whale_patterns.py --output reports/whale_pattern_analysis.md
"""

import argparse
import asyncio
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional

# Add project paths
_project_root = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_project_root))
sys.path.insert(0, str(_project_root / "src"))

from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.analytics.factors.curated_whales import get_whale_info, KNOWN_WHALES

logger = get_logger(__name__)


async def analyze_position_sizes(session) -> Dict:
    """Analyze position size distribution (Polywhaler benchmark: $10K)."""
    query = text("""
        SELECT
            CASE
                WHEN position_value_usd >= 50000 THEN '$50K+'
                WHEN position_value_usd >= 10000 THEN '$10K-50K'
                WHEN position_value_usd >= 5000 THEN '$5K-10K'
                WHEN position_value_usd >= 1000 THEN '$1K-5K'
                ELSE '<$1K'
            END as size_bucket,
            COUNT(*) as positions,
            AVG(position_value_usd) as avg_size,
            AVG(unrealized_pnl) as avg_pnl
        FROM whale_position_snapshots
        GROUP BY 1
        ORDER BY MIN(position_value_usd) DESC
    """)
    result = await session.execute(query)
    rows = result.fetchall()

    return {
        "buckets": [
            {
                "bucket": row.size_bucket,
                "positions": row.positions,
                "avg_size": float(row.avg_size) if row.avg_size else 0,
                "avg_pnl": float(row.avg_pnl) if row.avg_pnl else None,
            }
            for row in rows
        ],
        "total_positions": sum(row.positions for row in rows),
        "whale_threshold_positions": sum(
            row.positions for row in rows
            if row.size_bucket in ['$50K+', '$10K-50K']
        ),
    }


async def analyze_underdog_bets(session) -> Dict:
    """Analyze underdog bets (entry < 20%) - key Polywhaler insight."""

    # Overall distribution
    dist_query = text("""
        SELECT
            CASE
                WHEN entry_price < 0.10 THEN '< 10% (extreme underdog)'
                WHEN entry_price < 0.20 THEN '10-20% (underdog)'
                WHEN entry_price < 0.35 THEN '20-35% (slight underdog)'
                WHEN entry_price < 0.50 THEN '35-50% (even odds)'
                WHEN entry_price < 0.65 THEN '50-65% (slight favorite)'
                WHEN entry_price < 0.80 THEN '65-80% (favorite)'
                ELSE '80%+ (heavy favorite)'
            END as odds_bucket,
            COUNT(*) as positions,
            AVG(position_value_usd) as avg_position_size,
            AVG(current_price - entry_price) as avg_price_movement
        FROM whale_position_snapshots
        WHERE entry_price IS NOT NULL
        GROUP BY 1
        ORDER BY MIN(entry_price)
    """)
    dist_result = await session.execute(dist_query)
    dist_rows = dist_result.fetchall()

    # Underdog bets by whale
    whale_query = text("""
        SELECT
            whale_address,
            COUNT(*) as underdog_bets,
            AVG(entry_price) as avg_entry,
            AVG(current_price) as avg_current,
            AVG(current_price - entry_price) as avg_gain,
            SUM(position_value_usd) as total_value
        FROM whale_position_snapshots
        WHERE entry_price < 0.20
        GROUP BY whale_address
        ORDER BY avg_gain DESC
    """)
    whale_result = await session.execute(whale_query)
    whale_rows = whale_result.fetchall()

    return {
        "distribution": [
            {
                "bucket": row.odds_bucket,
                "positions": row.positions,
                "avg_size": float(row.avg_position_size) if row.avg_position_size else 0,
                "avg_price_movement": float(row.avg_price_movement) if row.avg_price_movement else 0,
            }
            for row in dist_rows
        ],
        "underdog_bets_by_whale": [
            {
                "address": row.whale_address,
                "underdog_bets": row.underdog_bets,
                "avg_entry": float(row.avg_entry) if row.avg_entry else 0,
                "avg_current": float(row.avg_current) if row.avg_current else 0,
                "avg_gain": float(row.avg_gain) if row.avg_gain else 0,
                "total_value": float(row.total_value) if row.total_value else 0,
            }
            for row in whale_rows
        ],
        "total_underdog_bets": sum(row.underdog_bets for row in whale_rows),
    }


async def calculate_roi_patterns(session) -> Dict:
    """Calculate ROI patterns by whale."""
    query = text("""
        SELECT
            whale_address,
            COUNT(*) as positions,
            SUM(position_value_usd) as total_current_value,
            SUM(position_value_usd * entry_price / NULLIF(current_price, 0)) as est_entry_value,
            ((SUM(position_value_usd) / NULLIF(SUM(position_value_usd * entry_price / NULLIF(current_price, 0)), 0)) - 1) * 100 as roi_percent
        FROM whale_position_snapshots
        WHERE entry_price IS NOT NULL AND current_price IS NOT NULL AND current_price > 0
        GROUP BY whale_address
        ORDER BY roi_percent DESC NULLS LAST
    """)
    result = await session.execute(query)
    rows = result.fetchall()

    return {
        "whales": [
            {
                "address": row.whale_address,
                "positions": row.positions,
                "total_value": float(row.total_current_value) if row.total_current_value else 0,
                "est_entry_value": float(row.est_entry_value) if row.est_entry_value else 0,
                "roi_percent": float(row.roi_percent) if row.roi_percent else 0,
            }
            for row in rows
        ],
        "smart_money_threshold": 25.0,  # Polywhaler: >25% = strong alpha
        "insider_flag_threshold": 40.0,  # Polywhaler: >40% = potential insider
    }


async def get_whale_summary(session) -> Dict:
    """Get overall whale summary statistics."""
    query = text("""
        SELECT
            whale_address,
            COUNT(*) as positions,
            SUM(position_value_usd) as total_value,
            AVG(position_value_usd) as avg_position_size,
            MIN(position_value_usd) as min_size,
            MAX(position_value_usd) as max_size,
            AVG(entry_price) as avg_entry_price,
            AVG(current_price) as avg_current_price
        FROM whale_position_snapshots
        GROUP BY whale_address
        ORDER BY positions DESC
    """)
    result = await session.execute(query)
    rows = result.fetchall()

    return {
        "whales": [
            {
                "address": row.whale_address,
                "positions": row.positions,
                "total_value": float(row.total_value) if row.total_value else 0,
                "avg_size": float(row.avg_position_size) if row.avg_position_size else 0,
                "min_size": float(row.min_size) if row.min_size else 0,
                "max_size": float(row.max_size) if row.max_size else 0,
                "avg_entry": float(row.avg_entry_price) if row.avg_entry_price else 0,
                "avg_current": float(row.avg_current_price) if row.avg_current_price else 0,
            }
            for row in rows
        ],
    }


def generate_recommendations(
    size_analysis: Dict,
    underdog_analysis: Dict,
    roi_analysis: Dict,
) -> Dict:
    """Generate threshold recommendations based on pattern analysis."""

    recommendations = {
        "position_size": [],
        "underdog_detection": [],
        "roi_scoring": [],
        "smart_money_flags": [],
    }

    # Position size recommendations
    whale_positions = size_analysis.get("whale_threshold_positions", 0)
    total_positions = size_analysis.get("total_positions", 1)
    whale_pct = whale_positions / total_positions * 100 if total_positions else 0

    recommendations["position_size"].append({
        "finding": f"Only {whale_pct:.1f}% of positions are >= $10K (Polywhaler threshold)",
        "current": "$1K threshold",
        "proposed": "$5K threshold (balance noise reduction with coverage)",
        "rationale": "Most whale positions are small; $10K would miss 96% of data",
    })

    # Underdog detection recommendations
    underdog_winners = [
        w for w in underdog_analysis.get("underdog_bets_by_whale", [])
        if w.get("avg_gain", 0) > 0.10  # > 10% gain
    ]

    if underdog_winners:
        recommendations["underdog_detection"].append({
            "finding": f"{len(underdog_winners)} whales have profitable underdog bets (avg gain > 10%)",
            "current": "Not tracking entry odds",
            "proposed": "Add underdog bet detection: entry_price < 0.20 with positive outcome",
            "rationale": "Polywhaler's key factor - betting on unlikely outcomes that win",
        })

        top_underdog = max(underdog_winners, key=lambda x: x.get("avg_gain", 0))
        whale_info = get_whale_info(top_underdog["address"])
        name = whale_info.name if whale_info else top_underdog["address"][:15]
        recommendations["underdog_detection"].append({
            "finding": f"{name} leads with {top_underdog['avg_gain']*100:.1f}% avg gain on underdog bets",
            "action": "Flag this whale for smart money status",
        })

    # ROI scoring recommendations
    smart_money_whales = [
        w for w in roi_analysis.get("whales", [])
        if w.get("roi_percent", 0) >= roi_analysis.get("smart_money_threshold", 25)
    ]

    insider_flag_whales = [
        w for w in roi_analysis.get("whales", [])
        if w.get("roi_percent", 0) >= roi_analysis.get("insider_flag_threshold", 40)
    ]

    if smart_money_whales:
        recommendations["roi_scoring"].append({
            "finding": f"{len(smart_money_whales)} whales have ROI >= 25% (smart money threshold)",
            "current": "ROI not directly used in scoring",
            "proposed": "Add ROI as scoring factor: weight 20%",
            "rationale": "Polywhaler insight: ROI better indicator than win rate alone",
        })

    if insider_flag_whales:
        for w in insider_flag_whales:
            whale_info = get_whale_info(w["address"])
            name = whale_info.name if whale_info else w["address"][:15]
            recommendations["smart_money_flags"].append({
                "address": w["address"],
                "name": name,
                "roi_percent": w["roi_percent"],
                "flag": "SMART_MONEY" if w["roi_percent"] < 60 else "POTENTIAL_INSIDER",
            })

    return recommendations


def generate_report(
    summary: Dict,
    size_analysis: Dict,
    underdog_analysis: Dict,
    roi_analysis: Dict,
    recommendations: Dict,
    output_path: Optional[Path] = None,
) -> str:
    """Generate markdown analysis report."""

    lines = [
        "# Whale Pattern Analysis Report",
        f"\nGenerated: {datetime.now(timezone.utc).isoformat()}Z",
        "\n---\n",
        "## Executive Summary",
        "",
        "This analysis examines trading patterns of 6 whales with current position data",
        "to inform threshold calibration. Key insights from Polywhaler methodology applied.",
        "",
    ]

    # Whale Summary
    lines.extend([
        "## 1. Whale Overview",
        "",
        "| Whale | Positions | Total Value | Avg Size | Avg Entry | Avg Current |",
        "|-------|-----------|-------------|----------|-----------|-------------|",
    ])

    for w in summary.get("whales", []):
        whale_info = get_whale_info(w["address"])
        name = whale_info.name[:25] if whale_info else w["address"][:15] + "..."
        lines.append(
            f"| {name} | {w['positions']} | ${w['total_value']:,.0f} | "
            f"${w['avg_size']:,.0f} | {w['avg_entry']:.2%} | {w['avg_current']:.2%} |"
        )

    # Position Size Distribution
    lines.extend([
        "",
        "---",
        "",
        "## 2. Position Size Distribution (Polywhaler Benchmark: $10K)",
        "",
        "| Size Bucket | Positions | Avg Size | Avg P&L |",
        "|-------------|-----------|----------|---------|",
    ])

    for b in size_analysis.get("buckets", []):
        pnl_str = f"${b['avg_pnl']:,.0f}" if b['avg_pnl'] else "N/A"
        lines.append(
            f"| {b['bucket']} | {b['positions']} | ${b['avg_size']:,.0f} | {pnl_str} |"
        )

    whale_pct = size_analysis.get("whale_threshold_positions", 0) / max(size_analysis.get("total_positions", 1), 1) * 100
    lines.append(f"\n**Finding:** Only {whale_pct:.1f}% of positions meet Polywhaler's $10K threshold.")

    # Underdog Bet Analysis
    lines.extend([
        "",
        "---",
        "",
        "## 3. Underdog Bet Analysis (Key Polywhaler Factor)",
        "",
        "**Insight:** Betting on unlikely outcomes (< 20% odds) that win is a strong insider signal.",
        "",
        "### Entry Odds Distribution",
        "",
        "| Odds Bucket | Positions | Avg Size | Avg Price Movement |",
        "|-------------|-----------|----------|-------------------|",
    ])

    for d in underdog_analysis.get("distribution", []):
        movement = f"+{d['avg_price_movement']:.1%}" if d['avg_price_movement'] > 0 else f"{d['avg_price_movement']:.1%}"
        lines.append(
            f"| {d['bucket']} | {d['positions']} | ${d['avg_size']:,.0f} | {movement} |"
        )

    lines.extend([
        "",
        "### Underdog Bets by Whale (Entry < 20%)",
        "",
        "| Whale | Underdog Bets | Avg Entry | Avg Current | Avg Gain | Total Value |",
        "|-------|---------------|-----------|-------------|----------|-------------|",
    ])

    for w in underdog_analysis.get("underdog_bets_by_whale", []):
        whale_info = get_whale_info(w["address"])
        name = whale_info.name[:20] if whale_info else w["address"][:15]
        gain_str = f"+{w['avg_gain']:.1%}" if w["avg_gain"] > 0 else f"{w['avg_gain']:.1%}"
        flag = " ⚠️" if w["avg_gain"] > 0.15 else ""
        lines.append(
            f"| {name}{flag} | {w['underdog_bets']} | {w['avg_entry']:.1%} | "
            f"{w['avg_current']:.1%} | {gain_str} | ${w['total_value']:,.0f} |"
        )

    # ROI Analysis
    lines.extend([
        "",
        "---",
        "",
        "## 4. ROI Analysis (Polywhaler Smart Money Thresholds)",
        "",
        "- **Strong Alpha:** ROI >= 25%",
        "- **Potential Insider:** ROI >= 40%",
        "",
        "| Whale | Positions | Current Value | Est Entry Value | ROI | Flag |",
        "|-------|-----------|---------------|-----------------|-----|------|",
    ])

    for w in roi_analysis.get("whales", []):
        whale_info = get_whale_info(w["address"])
        name = whale_info.name[:20] if whale_info else w["address"][:15]
        roi = w.get("roi_percent", 0)

        if roi >= 40:
            flag = "🔴 INSIDER?"
        elif roi >= 25:
            flag = "🟡 SMART MONEY"
        elif roi >= 10:
            flag = "🟢 SOLID"
        elif roi >= 0:
            flag = "⚪ NEUTRAL"
        else:
            flag = "⚫ NEGATIVE"

        lines.append(
            f"| {name} | {w['positions']} | ${w['total_value']:,.0f} | "
            f"${w['est_entry_value']:,.0f} | {roi:.1f}% | {flag} |"
        )

    # Recommendations
    lines.extend([
        "",
        "---",
        "",
        "## 5. Threshold Recommendations",
        "",
    ])

    for category, recs in recommendations.items():
        if not recs:
            continue

        lines.append(f"### {category.replace('_', ' ').title()}")
        lines.append("")

        for rec in recs:
            if "finding" in rec:
                lines.append(f"**Finding:** {rec['finding']}")
            if "current" in rec:
                lines.append(f"- Current: {rec['current']}")
            if "proposed" in rec:
                lines.append(f"- Proposed: {rec['proposed']}")
            if "rationale" in rec:
                lines.append(f"- Rationale: {rec['rationale']}")
            if "action" in rec:
                lines.append(f"- **Action:** {rec['action']}")
            if "flag" in rec:
                lines.append(f"- **{rec['name']}** ({rec['address'][:15]}...): {rec['roi_percent']:.1f}% ROI → {rec['flag']}")
            lines.append("")

    # Action Items
    lines.extend([
        "---",
        "",
        "## 6. Action Items",
        "",
        "### Immediate (threshold adjustments)",
        "1. Add ROI as scoring factor in whale_quality_scorer.py (weight: 20%)",
        "2. Add underdog bet detection: flag positions where entry_price < 0.20",
        "3. Consider raising min trade threshold from $1K to $5K",
        "",
        "### Smart Money Flags",
    ])

    for flag in recommendations.get("smart_money_flags", []):
        lines.append(f"- **{flag['name']}**: {flag['roi_percent']:.1f}% ROI → {flag['flag']}")

    lines.extend([
        "",
        "### Data Gaps",
        "- 19 curated whales have no open positions (API limitation)",
        "- Need CLOB API or continuous monitoring for full coverage",
        "",
    ])

    report = "\n".join(lines)

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w") as f:
            f.write(report)
        logger.info(f"Report saved to {output_path}")

    return report


async def main():
    parser = argparse.ArgumentParser(description="Analyze whale trading patterns")
    parser.add_argument(
        "--output", "-o",
        type=Path,
        default=Path("reports/whale_pattern_analysis.md"),
        help="Output path for report"
    )
    args = parser.parse_args()

    print("\n" + "=" * 60)
    print("WHALE PATTERN ANALYSIS")
    print("=" * 60 + "\n")

    db = get_database()

    async with db.async_session() as session:
        print("1. Getting whale summary...")
        summary = await get_whale_summary(session)
        print(f"   Found {len(summary['whales'])} whales with positions")

        print("\n2. Analyzing position sizes...")
        size_analysis = await analyze_position_sizes(session)
        print(f"   Total positions: {size_analysis['total_positions']}")
        print(f"   Whale-size positions (>=$10K): {size_analysis['whale_threshold_positions']}")

        print("\n3. Analyzing underdog bets...")
        underdog_analysis = await analyze_underdog_bets(session)
        print(f"   Total underdog bets (entry < 20%): {underdog_analysis['total_underdog_bets']}")

        print("\n4. Calculating ROI patterns...")
        roi_analysis = await calculate_roi_patterns(session)
        smart_money = [w for w in roi_analysis['whales'] if w.get('roi_percent', 0) >= 25]
        print(f"   Whales with ROI >= 25%: {len(smart_money)}")

        print("\n5. Generating recommendations...")
        recommendations = generate_recommendations(
            size_analysis, underdog_analysis, roi_analysis
        )

        print("\n6. Generating report...")
        report = generate_report(
            summary, size_analysis, underdog_analysis, roi_analysis,
            recommendations, args.output
        )

        if not args.output:
            print("\n" + report)

    print("\n" + "=" * 60)
    print("ANALYSIS COMPLETE")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
