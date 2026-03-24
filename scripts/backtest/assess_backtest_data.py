#!/usr/bin/env python3
"""
Backtesting Data Assessment Script.

Evaluates current data coverage and identifies gaps for backtesting needs.
Generates recommendations for data quality improvement.

Usage:
    python scripts/backtest/assess_backtest_data.py [--output-json]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from sqlalchemy import text

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database

setup_logging()
logger = get_logger(__name__)


@dataclass
class MarketDataQuality:
    """Data quality metrics for a single market."""
    market_id: str
    market_title: str
    category: str
    total_bars: int
    timeframes: list[str]
    earliest_timestamp: Optional[datetime]
    latest_timestamp: Optional[datetime]
    coverage_hours: float
    gap_count: int
    avg_gap_minutes: float
    quality_score: float  # 0-100
    backtest_ready: bool
    issues: list[str] = field(default_factory=list)


@dataclass
class BacktestDataAssessment:
    """Complete backtest data assessment report."""
    assessment_date: str
    total_markets: int
    markets_with_data: int
    markets_backtest_ready: int
    total_bars: int
    
    # Coverage metrics
    coverage_by_timeframe: dict[str, dict]
    coverage_by_category: dict[str, dict]
    
    # Quality metrics
    avg_bars_per_market: float
    avg_coverage_hours: float
    avg_quality_score: float
    
    # Data range
    earliest_data: Optional[str]
    latest_data: Optional[str]
    total_data_hours: float
    
    # Top markets for backtesting
    top_markets: list[dict]
    
    # Gaps and issues
    markets_with_gaps: int
    total_gaps: int
    
    # Recommendations
    recommendations: list[str]
    
    # Detailed market quality (optional)
    market_details: list[dict] = field(default_factory=list)


def assess_market_data_quality(
    session,
    market_id: str,
    market_title: str,
    category: str,
    min_bars_for_backtest: int = 50,
) -> MarketDataQuality:
    """Assess data quality for a single market."""
    
    result = session.execute(text("""
        SELECT 
            timeframe,
            COUNT(*) as bar_count,
            MIN(timestamp) as earliest,
            MAX(timestamp) as latest
        FROM ohlcv_bars
        WHERE market_id = :market_id
        GROUP BY timeframe
        ORDER BY timeframe
    """), {"market_id": market_id})
    
    rows = result.fetchall()
    
    if not rows:
        return MarketDataQuality(
            market_id=market_id,
            market_title=market_title[:50] if market_title else "",
            category=category or "unknown",
            total_bars=0,
            timeframes=[],
            earliest_timestamp=None,
            latest_timestamp=None,
            coverage_hours=0.0,
            gap_count=0,
            avg_gap_minutes=0.0,
            quality_score=0.0,
            backtest_ready=False,
            issues=["No OHLCV data available"]
        )
    
    total_bars = sum(row[1] for row in rows)
    timeframes = [row[0] for row in rows]
    earliest = min(row[2] for row in rows)
    latest = max(row[3] for row in rows)
    coverage_hours = (latest - earliest).total_seconds() / 3600 if earliest and latest else 0.0
    
    # Analyze gaps for the primary timeframe (5-minute)
    gap_result = session.execute(text("""
        WITH ordered_bars AS (
            SELECT 
                timestamp,
                LAG(timestamp) OVER (ORDER BY timestamp) as prev_timestamp
            FROM ohlcv_bars
            WHERE market_id = :market_id AND timeframe = '5m'
        )
        SELECT 
            COUNT(*) as gap_count,
            AVG(EXTRACT(EPOCH FROM (timestamp - prev_timestamp)) / 60) as avg_gap
        FROM ordered_bars
        WHERE prev_timestamp IS NOT NULL
          AND EXTRACT(EPOCH FROM (timestamp - prev_timestamp)) > 360  -- >6 min gap
    """), {"market_id": market_id})
    
    gap_row = gap_result.fetchone()
    gap_count = gap_row[0] if gap_row and gap_row[0] else 0
    avg_gap = gap_row[1] if gap_row and gap_row[1] else 0.0
    
    # Calculate quality score (0-100)
    issues = []
    score = 100.0
    
    # Penalize for low bar count
    if total_bars < min_bars_for_backtest:
        score -= 30
        issues.append(f"Insufficient bars: {total_bars} < {min_bars_for_backtest}")
    elif total_bars < min_bars_for_backtest * 2:
        score -= 15
        issues.append(f"Limited bars: {total_bars}")
    
    # Penalize for short coverage
    if coverage_hours < 24:
        score -= 25
        issues.append(f"Short coverage: {coverage_hours:.1f}h < 24h")
    elif coverage_hours < 48:
        score -= 10
        issues.append(f"Limited coverage: {coverage_hours:.1f}h")
    
    # Penalize for gaps
    if gap_count > 10:
        score -= 20
        issues.append(f"Many gaps: {gap_count}")
    elif gap_count > 5:
        score -= 10
        issues.append(f"Some gaps: {gap_count}")
    
    # Penalize for missing timeframes
    if '5m' not in timeframes:
        score -= 15
        issues.append("Missing 5-minute data")
    
    score = max(0.0, score)
    
    backtest_ready = (
        total_bars >= min_bars_for_backtest
        and coverage_hours >= 12
        and score >= 50
    )
    
    return MarketDataQuality(
        market_id=market_id,
        market_title=market_title[:50] if market_title else "",
        category=category or "unknown",
        total_bars=total_bars,
        timeframes=timeframes,
        earliest_timestamp=earliest,
        latest_timestamp=latest,
        coverage_hours=coverage_hours,
        gap_count=gap_count,
        avg_gap_minutes=avg_gap,
        quality_score=score,
        backtest_ready=backtest_ready,
        issues=issues
    )


def run_assessment(include_details: bool = False) -> BacktestDataAssessment:
    """Run complete backtesting data assessment."""
    
    db = get_database()
    
    with db.session() as session:
        # Get overall statistics
        stats_result = session.execute(text("""
            SELECT 
                (SELECT COUNT(*) FROM markets) as total_markets,
                (SELECT COUNT(DISTINCT market_id) FROM ohlcv_bars) as markets_with_data,
                (SELECT COUNT(*) FROM ohlcv_bars) as total_bars,
                (SELECT MIN(timestamp) FROM ohlcv_bars) as earliest,
                (SELECT MAX(timestamp) FROM ohlcv_bars) as latest
        """))
        stats = stats_result.fetchone()
        
        total_markets = stats[0] or 0
        markets_with_data = stats[1] or 0
        total_bars = stats[2] or 0
        earliest_data = stats[3]
        latest_data = stats[4]
        
        total_data_hours = 0.0
        if earliest_data and latest_data:
            total_data_hours = (latest_data - earliest_data).total_seconds() / 3600
        
        # Coverage by timeframe
        tf_result = session.execute(text("""
            SELECT 
                timeframe,
                COUNT(DISTINCT market_id) as markets,
                COUNT(*) as bars,
                MIN(timestamp) as earliest,
                MAX(timestamp) as latest
            FROM ohlcv_bars
            GROUP BY timeframe
            ORDER BY timeframe
        """))
        
        coverage_by_timeframe = {}
        for row in tf_result:
            coverage_by_timeframe[row[0]] = {
                "markets": row[1],
                "bars": row[2],
                "earliest": row[3].isoformat() if row[3] else None,
                "latest": row[4].isoformat() if row[4] else None,
            }
        
        # Coverage by category
        cat_result = session.execute(text("""
            SELECT 
                COALESCE(m.category, 'unknown') as category,
                COUNT(DISTINCT o.market_id) as markets_with_data,
                COUNT(*) as total_bars
            FROM ohlcv_bars o
            JOIN markets m ON o.market_id = m.id
            GROUP BY COALESCE(m.category, 'unknown')
            ORDER BY total_bars DESC
            LIMIT 20
        """))
        
        coverage_by_category = {}
        for row in cat_result:
            coverage_by_category[row[0]] = {
                "markets": row[1],
                "bars": row[2],
            }
        
        # Assess individual market quality
        market_list_result = session.execute(text("""
            SELECT DISTINCT 
                o.market_id,
                m.question,
                m.category
            FROM ohlcv_bars o
            JOIN markets m ON o.market_id = m.id
            ORDER BY o.market_id
            LIMIT 500
        """))
        
        market_qualities = []
        for row in market_list_result:
            quality = assess_market_data_quality(
                session,
                market_id=row[0],
                market_title=row[1],
                category=row[2],
            )
            market_qualities.append(quality)
        
        # Calculate aggregate metrics
        if market_qualities:
            avg_bars = sum(m.total_bars for m in market_qualities) / len(market_qualities)
            avg_hours = sum(m.coverage_hours for m in market_qualities) / len(market_qualities)
            avg_score = sum(m.quality_score for m in market_qualities) / len(market_qualities)
            backtest_ready_count = sum(1 for m in market_qualities if m.backtest_ready)
            markets_with_gaps = sum(1 for m in market_qualities if m.gap_count > 0)
            total_gaps = sum(m.gap_count for m in market_qualities)
        else:
            avg_bars = 0.0
            avg_hours = 0.0
            avg_score = 0.0
            backtest_ready_count = 0
            markets_with_gaps = 0
            total_gaps = 0
        
        # Sort by quality score for top markets
        sorted_markets = sorted(market_qualities, key=lambda m: m.quality_score, reverse=True)
        top_markets = [
            {
                "market_id": m.market_id,
                "title": m.market_title,
                "category": m.category,
                "bars": m.total_bars,
                "coverage_hours": round(m.coverage_hours, 1),
                "quality_score": round(m.quality_score, 1),
            }
            for m in sorted_markets[:20]
        ]
        
        # Generate recommendations
        recommendations = []
        
        if total_data_hours < 168:  # Less than 1 week
            recommendations.append(
                f"CRITICAL: Only {total_data_hours:.0f} hours of data. "
                "Continue daily backfill to accumulate 7+ days for meaningful backtests."
            )
        
        if backtest_ready_count < 50:
            recommendations.append(
                f"Limited backtest-ready markets ({backtest_ready_count}). "
                "Focus on high-liquidity markets for deeper history."
            )
        
        if "1h" not in coverage_by_timeframe:
            recommendations.append(
                "No 1-hour aggregated data. Add hourly rollups for multi-timeframe strategies."
            )
        
        if avg_score < 60:
            recommendations.append(
                f"Average data quality score is low ({avg_score:.0f}/100). "
                "Investigate gaps and data collection issues."
            )
        
        if total_gaps > 100:
            recommendations.append(
                f"High gap count ({total_gaps} total). "
                "Implement gap-filling during backfill process."
            )
        
        if not recommendations:
            recommendations.append("Data coverage is adequate for backtesting.")
        
        # Build market details if requested
        market_details = []
        if include_details:
            for m in sorted_markets[:100]:
                market_details.append({
                    "market_id": m.market_id,
                    "title": m.market_title,
                    "category": m.category,
                    "total_bars": m.total_bars,
                    "timeframes": m.timeframes,
                    "coverage_hours": round(m.coverage_hours, 2),
                    "gap_count": m.gap_count,
                    "quality_score": round(m.quality_score, 1),
                    "backtest_ready": m.backtest_ready,
                    "issues": m.issues,
                })
        
        return BacktestDataAssessment(
            assessment_date=datetime.now(timezone.utc).isoformat(),
            total_markets=total_markets,
            markets_with_data=markets_with_data,
            markets_backtest_ready=backtest_ready_count,
            total_bars=total_bars,
            coverage_by_timeframe=coverage_by_timeframe,
            coverage_by_category=coverage_by_category,
            avg_bars_per_market=round(avg_bars, 1),
            avg_coverage_hours=round(avg_hours, 1),
            avg_quality_score=round(avg_score, 1),
            earliest_data=earliest_data.isoformat() if earliest_data else None,
            latest_data=latest_data.isoformat() if latest_data else None,
            total_data_hours=round(total_data_hours, 1),
            top_markets=top_markets,
            markets_with_gaps=markets_with_gaps,
            total_gaps=total_gaps,
            recommendations=recommendations,
            market_details=market_details,
        )


def print_assessment(assessment: BacktestDataAssessment) -> None:
    """Print assessment report to console."""
    
    print("\n" + "=" * 80)
    print("BACKTESTING DATA ASSESSMENT REPORT")
    print(f"Generated: {assessment.assessment_date}")
    print("=" * 80)
    
    # Overall Summary
    print("\n📊 OVERALL DATA COVERAGE")
    print("-" * 40)
    print(f"  Total Markets in DB:        {assessment.total_markets:,}")
    print(f"  Markets with OHLCV Data:    {assessment.markets_with_data:,}")
    print(f"  Markets Backtest-Ready:     {assessment.markets_backtest_ready:,}")
    print(f"  Total OHLCV Bars:           {assessment.total_bars:,}")
    print(f"  Total Data Time Span:       {assessment.total_data_hours:.1f} hours")
    
    if assessment.earliest_data and assessment.latest_data:
        print(f"  Date Range:                 {assessment.earliest_data[:10]} to {assessment.latest_data[:10]}")
    
    # Quality Metrics
    print("\n📈 DATA QUALITY METRICS")
    print("-" * 40)
    print(f"  Avg Bars per Market:        {assessment.avg_bars_per_market:.1f}")
    print(f"  Avg Coverage Hours:         {assessment.avg_coverage_hours:.1f}h")
    print(f"  Avg Quality Score:          {assessment.avg_quality_score:.1f}/100")
    print(f"  Markets with Gaps:          {assessment.markets_with_gaps}")
    print(f"  Total Gap Count:            {assessment.total_gaps}")
    
    # Coverage by Timeframe
    print("\n⏱️  COVERAGE BY TIMEFRAME")
    print("-" * 40)
    print(f"  {'Timeframe':<12} {'Markets':>10} {'Bars':>12}")
    print("  " + "-" * 36)
    for tf, data in assessment.coverage_by_timeframe.items():
        print(f"  {tf:<12} {data['markets']:>10,} {data['bars']:>12,}")
    
    # Top Markets
    print("\n🏆 TOP 10 MARKETS FOR BACKTESTING")
    print("-" * 80)
    print(f"  {'Quality':>7} {'Bars':>8} {'Hours':>8}  Title")
    print("  " + "-" * 75)
    for m in assessment.top_markets[:10]:
        title = m['title'][:50] + "..." if len(m['title']) > 50 else m['title']
        print(f"  {m['quality_score']:>6.0f}  {m['bars']:>7,} {m['coverage_hours']:>7.1f}h  {title}")
    
    # Recommendations
    print("\n💡 RECOMMENDATIONS")
    print("-" * 40)
    for i, rec in enumerate(assessment.recommendations, 1):
        print(f"  {i}. {rec}")
    
    # Backtest Readiness
    print("\n✅ BACKTEST READINESS")
    print("-" * 40)
    ready_pct = 100 * assessment.markets_backtest_ready / max(assessment.markets_with_data, 1)
    
    if assessment.markets_backtest_ready >= 50 and assessment.total_data_hours >= 48:
        print(f"  ✓ System is READY for backtesting")
        print(f"    - {assessment.markets_backtest_ready} markets meet quality thresholds")
        print(f"    - {assessment.total_data_hours:.0f} hours of historical data")
    else:
        print(f"  ⚠ System has LIMITED backtest capability")
        print(f"    - Only {assessment.markets_backtest_ready} markets meet thresholds")
        print(f"    - Only {assessment.total_data_hours:.0f} hours of data (need 48+)")
    
    print("\n" + "=" * 80 + "\n")


def main() -> None:
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Assess data coverage for backtesting")
    parser.add_argument(
        "--output-json",
        type=str,
        help="Output assessment to JSON file",
    )
    parser.add_argument(
        "--include-details",
        action="store_true",
        help="Include detailed per-market analysis in output",
    )
    
    args = parser.parse_args()
    
    print("Running backtesting data assessment...")
    assessment = run_assessment(include_details=args.include_details)
    
    print_assessment(assessment)
    
    if args.output_json:
        with open(args.output_json, 'w') as f:
            # Convert to dict, handling datetime serialization
            data = asdict(assessment)
            json.dump(data, f, indent=2, default=str)
        print(f"Assessment saved to: {args.output_json}")


if __name__ == "__main__":
    main()
