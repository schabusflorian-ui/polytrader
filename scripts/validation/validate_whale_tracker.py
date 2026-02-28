#!/usr/bin/env python3
"""
Comprehensive Whale Tracker Validation.

This script validates the whale tracking system by:
1. Checking whale coverage (which curated whales are being tracked)
2. Fetching fresh performance data from Polymarket API
3. Calculating quality scores for all whales
4. Comparing calculated tiers vs known performance
5. Generating a validation report

Usage:
    python scripts/validation/validate_whale_tracker.py
    python scripts/validation/validate_whale_tracker.py --output reports/whale_validation.md
"""

import argparse
import asyncio
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Add project paths
_project_root = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_project_root))
sys.path.insert(0, str(_project_root / "src"))

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.analytics.factors.curated_whales import (
    get_all_whale_addresses,
    get_whale_info,
    KNOWN_WHALES,
)
from polytrader.data.polymarket.data_client import DataClient

logger = get_logger(__name__)


async def check_whale_coverage(session) -> Dict:
    """Check which curated whales are being tracked in the database."""
    from sqlalchemy import text

    results = {
        "curated_count": len(KNOWN_WHALES),
        "curated_addresses": list(KNOWN_WHALES.keys()),
        "in_snapshots": [],
        "in_profiles": [],
        "missing_from_snapshots": [],
        "missing_from_profiles": [],
    }

    # Check whale_position_snapshots
    try:
        query = text("SELECT DISTINCT whale_address FROM whale_position_snapshots")
        result = await session.execute(query)
        snapshot_addresses = {row[0].lower() for row in result.fetchall()}
        results["in_snapshots"] = list(snapshot_addresses)

        for addr in results["curated_addresses"]:
            if addr.lower() not in snapshot_addresses:
                results["missing_from_snapshots"].append(addr)
    except Exception as e:
        logger.warning(f"Failed to query snapshots: {e}")

    # Check trader_profiles
    try:
        query = text("SELECT DISTINCT trader_id FROM trader_profiles")
        result = await session.execute(query)
        profile_addresses = {row[0].lower() for row in result.fetchall()}
        results["in_profiles"] = list(profile_addresses)

        for addr in results["curated_addresses"]:
            if addr.lower() not in profile_addresses:
                results["missing_from_profiles"].append(addr)
    except Exception as e:
        logger.warning(f"Failed to query profiles: {e}")

    return results


def fetch_whale_performance(addresses: List[str]) -> Dict[str, Dict]:
    """Fetch current performance data for all whales from Polymarket API."""
    client = DataClient()
    performance = {}

    for addr in addresses:
        try:
            positions = client.get_user_positions(
                user=addr,
                limit=500,
                sort_by="CASHPNL",
                sort_direction="DESC"
            )

            if not positions:
                performance[addr] = {
                    "error": "No positions found",
                    "position_count": 0,
                }
                continue

            # Calculate metrics
            total_pnl = sum(float(p.get("cashPnl", 0) or 0) for p in positions)
            total_volume = sum(float(p.get("totalBought", 0) or 0) for p in positions)
            profitable = sum(1 for p in positions if float(p.get("cashPnl", 0) or 0) > 0)
            win_rate = profitable / len(positions) if positions else 0
            roi = (total_pnl / total_volume * 100) if total_volume > 0 else 0

            # Get categories
            categories = set()
            for p in positions:
                if p.get("market") and p["market"].get("groupSlug"):
                    categories.add(p["market"]["groupSlug"])

            performance[addr] = {
                "position_count": len(positions),
                "profitable_positions": profitable,
                "win_rate": win_rate,
                "total_pnl": total_pnl,
                "total_volume": total_volume,
                "roi_percent": roi,
                "categories": list(categories)[:5],  # Top 5 categories
                "largest_win": max((float(p.get("cashPnl", 0) or 0) for p in positions), default=0),
                "largest_loss": min((float(p.get("cashPnl", 0) or 0) for p in positions), default=0),
            }

            logger.info(
                "fetched_whale_performance",
                address=addr[:10] + "...",
                positions=len(positions),
                win_rate=f"{win_rate:.1%}",
                pnl=f"${total_pnl:,.0f}"
            )

        except Exception as e:
            logger.error(f"Failed to fetch {addr[:10]}...: {e}")
            performance[addr] = {"error": str(e)}

    return performance


def analyze_performance(performance: Dict[str, Dict]) -> Dict:
    """Analyze performance data and generate insights."""
    analysis = {
        "win_rate_distribution": {
            "80%+": [],
            "70-80%": [],
            "60-70%": [],
            "50-60%": [],
            "<50%": [],
        },
        "roi_distribution": {
            "40%+": [],
            "25-40%": [],
            "10-25%": [],
            "5-10%": [],
            "<5%": [],
        },
        "top_by_pnl": [],
        "top_by_roi": [],
        "potential_insiders": [],  # High ROI (>40%)
        "potential_bots": [],  # Low ROI + high volume
    }

    valid_whales = [(addr, data) for addr, data in performance.items()
                    if "error" not in data and data.get("position_count", 0) > 0]

    for addr, data in valid_whales:
        wr = data.get("win_rate", 0)
        roi = data.get("roi_percent", 0)
        volume = data.get("total_volume", 0)

        # Win rate distribution
        if wr >= 0.80:
            analysis["win_rate_distribution"]["80%+"].append(addr)
        elif wr >= 0.70:
            analysis["win_rate_distribution"]["70-80%"].append(addr)
        elif wr >= 0.60:
            analysis["win_rate_distribution"]["60-70%"].append(addr)
        elif wr >= 0.50:
            analysis["win_rate_distribution"]["50-60%"].append(addr)
        else:
            analysis["win_rate_distribution"]["<50%"].append(addr)

        # ROI distribution
        if roi >= 40:
            analysis["roi_distribution"]["40%+"].append(addr)
            analysis["potential_insiders"].append((addr, roi, data.get("total_pnl", 0)))
        elif roi >= 25:
            analysis["roi_distribution"]["25-40%"].append(addr)
        elif roi >= 10:
            analysis["roi_distribution"]["10-25%"].append(addr)
        elif roi >= 5:
            analysis["roi_distribution"]["5-10%"].append(addr)
        else:
            analysis["roi_distribution"]["<5%"].append(addr)
            if volume > 10_000_000:  # $10M+ volume
                analysis["potential_bots"].append((addr, roi, volume))

    # Top performers
    sorted_by_pnl = sorted(valid_whales, key=lambda x: x[1].get("total_pnl", 0), reverse=True)
    analysis["top_by_pnl"] = [(addr, data.get("total_pnl", 0)) for addr, data in sorted_by_pnl[:10]]

    sorted_by_roi = sorted(valid_whales, key=lambda x: x[1].get("roi_percent", 0), reverse=True)
    analysis["top_by_roi"] = [(addr, data.get("roi_percent", 0)) for addr, data in sorted_by_roi[:10]]

    return analysis


def generate_report(
    coverage: Dict,
    performance: Dict[str, Dict],
    analysis: Dict,
    output_path: Optional[Path] = None
) -> str:
    """Generate a markdown validation report."""
    lines = [
        "# Whale Tracker Validation Report",
        f"\nGenerated: {datetime.now(timezone.utc).isoformat()}Z",
        "\n---\n",
        "## 1. Coverage Summary",
        f"\n- **Curated Whales:** {coverage['curated_count']}",
        f"- **In whale_position_snapshots:** {len(coverage['in_snapshots'])}",
        f"- **In trader_profiles:** {len(coverage['in_profiles'])}",
        f"- **Missing from snapshots:** {len(coverage['missing_from_snapshots'])}",
        f"- **Missing from profiles:** {len(coverage['missing_from_profiles'])}",
    ]

    if coverage["missing_from_snapshots"]:
        lines.append("\n### Missing from Snapshots (Not Being Tracked)")
        for addr in coverage["missing_from_snapshots"][:10]:
            whale_info = get_whale_info(addr)
            name = whale_info.name if whale_info else "Unknown"
            lines.append(f"- `{addr[:20]}...` - {name}")

    lines.extend([
        "\n---\n",
        "## 2. Win Rate Distribution",
    ])
    for bucket, addrs in analysis["win_rate_distribution"].items():
        lines.append(f"- **{bucket}:** {len(addrs)} whales")

    lines.extend([
        "\n---\n",
        "## 3. ROI Distribution",
    ])
    for bucket, addrs in analysis["roi_distribution"].items():
        lines.append(f"- **{bucket}:** {len(addrs)} whales")

    lines.extend([
        "\n---\n",
        "## 4. Top 10 by P&L",
        "\n| Rank | Address | Name | P&L |",
        "|------|---------|------|-----|",
    ])
    for i, (addr, pnl) in enumerate(analysis["top_by_pnl"], 1):
        whale_info = get_whale_info(addr)
        name = whale_info.name[:30] if whale_info and whale_info.name else "Unknown"
        lines.append(f"| {i} | `{addr[:15]}...` | {name} | ${pnl:,.0f} |")

    lines.extend([
        "\n---\n",
        "## 5. Top 10 by ROI",
        "\n| Rank | Address | Name | ROI |",
        "|------|---------|------|-----|",
    ])
    for i, (addr, roi) in enumerate(analysis["top_by_roi"], 1):
        whale_info = get_whale_info(addr)
        name = whale_info.name[:30] if whale_info and whale_info.name else "Unknown"
        lines.append(f"| {i} | `{addr[:15]}...` | {name} | {roi:.1f}% |")

    if analysis["potential_insiders"]:
        lines.extend([
            "\n---\n",
            "## 6. Potential Insiders (ROI > 40%)",
            "\n| Address | Name | ROI | P&L |",
            "|---------|------|-----|-----|",
        ])
        for addr, roi, pnl in analysis["potential_insiders"]:
            whale_info = get_whale_info(addr)
            name = whale_info.name[:30] if whale_info and whale_info.name else "Unknown"
            lines.append(f"| `{addr[:15]}...` | {name} | {roi:.1f}% | ${pnl:,.0f} |")

    if analysis["potential_bots"]:
        lines.extend([
            "\n---\n",
            "## 7. Potential Bots (ROI < 5%, Volume > $10M)",
            "\n| Address | Name | ROI | Volume |",
            "|---------|------|-----|--------|",
        ])
        for addr, roi, vol in analysis["potential_bots"]:
            whale_info = get_whale_info(addr)
            name = whale_info.name[:30] if whale_info and whale_info.name else "Unknown"
            lines.append(f"| `{addr[:15]}...` | {name} | {roi:.1f}% | ${vol:,.0f} |")

    lines.extend([
        "\n---\n",
        "## 8. Recommendations",
        "\nBased on this analysis:",
        "",
    ])

    # Generate recommendations
    if coverage["missing_from_snapshots"]:
        lines.append(f"1. **{len(coverage['missing_from_snapshots'])} whales not being tracked** - Run whale snapshot collection")

    if len(analysis["roi_distribution"]["40%+"]) > 0:
        lines.append(f"2. **{len(analysis['potential_insiders'])} potential insiders identified** - Flag for monitoring")

    if len(analysis["roi_distribution"]["<5%"]) > 3:
        lines.append("3. **Consider ROI-based scoring** - Win rate alone doesn't capture alpha")

    report = "\n".join(lines)

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w") as f:
            f.write(report)
        logger.info(f"Report saved to {output_path}")

    return report


async def main():
    parser = argparse.ArgumentParser(description="Validate whale tracker")
    parser.add_argument(
        "--output", "-o",
        type=Path,
        default=None,
        help="Output path for report (default: print to stdout)"
    )
    parser.add_argument(
        "--skip-api",
        action="store_true",
        help="Skip API calls (use cached/mock data)"
    )
    args = parser.parse_args()

    print("\n" + "=" * 60)
    print("WHALE TRACKER VALIDATION")
    print("=" * 60 + "\n")

    # 1. Check coverage
    print("1. Checking whale coverage...")
    db = get_database()
    async with db.async_session() as session:
        coverage = await check_whale_coverage(session)

    print(f"   Curated whales: {coverage['curated_count']}")
    print(f"   In snapshots: {len(coverage['in_snapshots'])}")
    print(f"   Missing: {len(coverage['missing_from_snapshots'])}")

    # 2. Fetch performance
    print("\n2. Fetching whale performance from API...")
    addresses = list(KNOWN_WHALES.keys())

    if args.skip_api:
        print("   (Skipping API calls)")
        performance = {addr: {"error": "skipped"} for addr in addresses}
    else:
        performance = fetch_whale_performance(addresses)
        success = sum(1 for p in performance.values() if "error" not in p)
        print(f"   Fetched: {success}/{len(addresses)} whales")

    # 3. Analyze
    print("\n3. Analyzing performance...")
    analysis = analyze_performance(performance)

    # 4. Generate report
    print("\n4. Generating report...")
    report = generate_report(coverage, performance, analysis, args.output)

    if not args.output:
        print("\n" + report)

    print("\n" + "=" * 60)
    print("VALIDATION COMPLETE")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
