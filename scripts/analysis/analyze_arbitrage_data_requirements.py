#!/usr/bin/env python3
"""
Comprehensive data requirements analysis for arbitrage strategies.

Analyzes current backfill data to identify:
1. OHLCV data completeness (all outcomes)
2. Outcome data completeness
3. Orderbook data availability
4. Cross-market data potential
5. Correlation data availability
6. Data quality and gaps

Before running backtests, this script identifies what data exists and what's missing.
"""

import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from collections import defaultdict
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage.database import get_database
from polytrader.data.storage.repositories import (
    MarketRepository,
    OutcomeRepository,
    OHLCVBarRepository,
    OrderbookSnapshotRepository,
)
from polytrader.core.types import Timeframe
from sqlalchemy import func, text

setup_logging()
logger = get_logger(__name__)


def analyze_arbitrage_data_requirements() -> dict:
    """Comprehensive analysis of data requirements for arbitrage strategies.
    
    Returns:
        Dictionary with all analysis results.
    """
    database = get_database()
    results = {
        "analysis_date": datetime.now(timezone.utc).isoformat(),
        "ohlcv_analysis": {},
        "outcome_analysis": {},
        "orderbook_analysis": {},
        "cross_market_analysis": {},
        "correlation_analysis": {},
        "data_quality": {},
        "gaps": [],
        "recommendations": [],
    }
    
    with database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        ohlcv_repo = OHLCVBarRepository(session)
        
        # Import models
        from polytrader.data.storage.models import (
            MarketModel,
            OutcomeModel,
            OHLCVBarModel,
            OrderbookSnapshotModel,
        )
        orderbook_repo = OrderbookSnapshotRepository(session)
        
        # ============================================================
        # TASK 1: OHLCV Data Completeness Analysis
        # ============================================================
        print("=" * 80)
        print("TASK 1: OHLCV Data Completeness Analysis")
        print("=" * 80)
        print()
        
        ohlcv_results = {}
        
        # Get total markets
        from polytrader.data.storage.models import MarketModel
        total_markets = session.query(func.count(MarketModel.id)).scalar() or 0
        print(f"Total Markets: {total_markets:,}")
        
        # Get OHLCV stats by timeframe
        for timeframe in [Timeframe.MINUTE_1, Timeframe.MINUTE_5, Timeframe.HOUR_1, Timeframe.DAY_1]:
            bars_query = session.query(
                func.count(OHLCVBarModel.id).label('count'),
                func.min(OHLCVBarModel.timestamp).label('earliest'),
                func.max(OHLCVBarModel.timestamp).label('latest'),
            ).filter(OHLCVBarModel.timeframe == timeframe.value)
            
            stats = bars_query.first()
            
            if stats and stats.count > 0:
                days_span = (stats.latest - stats.earliest).days if stats.earliest and stats.latest else 0
                ohlcv_results[timeframe.value] = {
                    "total_bars": stats.count,
                    "earliest": stats.earliest.isoformat() if stats.earliest else None,
                    "latest": stats.latest.isoformat() if stats.latest else None,
                    "days_span": days_span,
                }
                print(f"{timeframe.value.upper()}:")
                print(f"  Total Bars: {stats.count:,}")
                print(f"  Earliest: {stats.earliest}")
                print(f"  Latest: {stats.latest}")
                print(f"  Time Span: {days_span} days")
            else:
                ohlcv_results[timeframe.value] = {
                    "total_bars": 0,
                    "earliest": None,
                    "latest": None,
                    "days_span": 0,
                }
                print(f"{timeframe.value.upper()}: No data")
        
        print()
        
        # CRITICAL: Markets where ALL outcomes have OHLCV data
        print("Markets with Complete Outcome Coverage (ALL outcomes have OHLCV data):")
        print("-" * 80)
        
        # Get markets with 2+ outcomes (with limit for performance)
        markets_with_multiple_outcomes = session.execute(text("""
            SELECT market_id, COUNT(*) as outcome_count
            FROM outcomes
            GROUP BY market_id
            HAVING COUNT(*) >= 2
            LIMIT 1000
        """)).fetchall()
        
        print(f"Markets with 2+ outcomes (sampled): {len(markets_with_multiple_outcomes)}")
        
        # Use SQL to efficiently check outcome coverage
        # Sample markets for detailed analysis (check first 200 for performance)
        sample_markets = [m[0] for m in markets_with_multiple_outcomes[:200]]
        
        if sample_markets:
            # Efficient SQL query to check outcome coverage (using array for PostgreSQL)
            # Convert to list of strings for PostgreSQL ANY
            market_ids_list = list(sample_markets)
            
            coverage_query = text("""
                WITH market_outcomes AS (
                    SELECT market_id, COUNT(*) as total_outcomes
                    FROM outcomes
                    WHERE market_id = ANY(CAST(:market_ids AS text[]))
                    GROUP BY market_id
                ),
                outcome_ohlcv AS (
                    SELECT market_id, COUNT(DISTINCT outcome_id) as outcomes_with_data
                    FROM ohlcv_bars
                    WHERE market_id = ANY(CAST(:market_ids AS text[]))
                    GROUP BY market_id
                )
                SELECT 
                    mo.market_id,
                    mo.total_outcomes,
                    COALESCE(oh.outcomes_with_data, 0) as outcomes_with_data
                FROM market_outcomes mo
                LEFT JOIN outcome_ohlcv oh ON mo.market_id = oh.market_id
            """)
            
                # Use efficient SQL query with proper PostgreSQL array handling
            # Convert market IDs to array format for PostgreSQL
            market_ids_str = "{" + ",".join([f'"{mid}"' for mid in market_ids_list[:100]]) + "}"
            
            coverage_query = text(f"""
                WITH market_outcomes AS (
                    SELECT market_id, COUNT(*) as total_outcomes
                    FROM outcomes
                    WHERE market_id = ANY(ARRAY[{market_ids_str}]::text[])
                    GROUP BY market_id
                ),
                outcome_ohlcv AS (
                    SELECT market_id, COUNT(DISTINCT outcome_id) as outcomes_with_data
                    FROM ohlcv_bars
                    WHERE market_id = ANY(ARRAY[{market_ids_str}]::text[])
                    GROUP BY market_id
                )
                SELECT 
                    mo.market_id,
                    mo.total_outcomes,
                    COALESCE(oh.outcomes_with_data, 0) as outcomes_with_data
                FROM market_outcomes mo
                LEFT JOIN outcome_ohlcv oh ON mo.market_id = oh.market_id
            """)
            
            coverage_results = session.execute(coverage_query).fetchall()
            
            markets_complete = []
            markets_partial = []
            markets_no_data = []
            
            for market_id, total_outcomes, outcomes_with_data in coverage_results:
                if outcomes_with_data == total_outcomes:
                    markets_complete.append(market_id)
                elif outcomes_with_data > 0:
                    markets_partial.append((market_id, outcomes_with_data, total_outcomes))
                else:
                    markets_no_data.append(market_id)
        else:
            markets_complete = []
            markets_partial = []
            markets_no_data = []
        
        ohlcv_results["markets_complete_coverage"] = len(markets_complete)
        ohlcv_results["markets_partial_coverage"] = len(markets_partial)
        ohlcv_results["markets_no_data"] = len(markets_no_data)
        
        print(f"  Complete Coverage: {len(markets_complete)} markets")
        print(f"  Partial Coverage: {len(markets_partial)} markets")
        print(f"  No Data: {len(markets_no_data)} markets")
        
        if markets_partial:
            print(f"\n  Example Partial Coverage Markets:")
            for market_id, with_data, total in markets_partial[:5]:
                print(f"    {market_id[:20]}...: {with_data}/{total} outcomes have data")
        
        # Check outcome-level OHLCV coverage
        print("\nOutcome-Level OHLCV Coverage:")
        print("-" * 80)
        
        outcome_coverage = session.execute(text("""
            SELECT 
                COUNT(DISTINCT outcome_id) as outcomes_with_ohlcv,
                COUNT(DISTINCT market_id) as markets_with_ohlcv
            FROM ohlcv_bars
        """)).first()
        
        # Get total outcomes
        from polytrader.data.storage.models import OutcomeModel
        total_outcomes_query = session.query(func.count(OutcomeModel.id)).scalar() or 0
        
        ohlcv_results["outcomes_with_ohlcv"] = outcome_coverage.outcomes_with_ohlcv if outcome_coverage else 0
        ohlcv_results["markets_with_ohlcv"] = outcome_coverage.markets_with_ohlcv if outcome_coverage else 0
        ohlcv_results["total_outcomes"] = total_outcomes_query
        
        print(f"  Outcomes with OHLCV data: {ohlcv_results['outcomes_with_ohlcv']:,} / {ohlcv_results['total_outcomes']:,}")
        print(f"  Markets with OHLCV data: {ohlcv_results['markets_with_ohlcv']:,} / {total_markets:,}")
        
        results["ohlcv_analysis"] = ohlcv_results
        
        # ============================================================
        # TASK 2: Outcome Data Completeness
        # ============================================================
        print("\n" + "=" * 80)
        print("TASK 2: Outcome Data Completeness")
        print("=" * 80)
        print()
        
        outcome_results = {}
        
        # Markets with 2+ outcomes (required for probability sum arbitrage)
        # Use COUNT for performance instead of fetching all
        markets_2plus_count = session.execute(text("""
            SELECT COUNT(DISTINCT market_id)
            FROM (
                SELECT market_id
                FROM outcomes
                GROUP BY market_id
                HAVING COUNT(*) >= 2
            ) subq
        """)).scalar() or 0
        
        outcome_results["markets_with_2plus_outcomes"] = markets_2plus_count
        outcome_results["total_markets"] = total_markets
        
        print(f"Markets with 2+ outcomes: {markets_2plus_count:,} / {total_markets:,}")
        print(f"  (Required for probability sum arbitrage)")
        
        # Binary markets with single outcome (simplified query)
        binary_markets = session.execute(text("""
            SELECT COUNT(*)
            FROM (
                SELECT m.id
                FROM markets m
                INNER JOIN outcomes o ON m.id = o.market_id
                WHERE m.market_type = 'binary'
                GROUP BY m.id
                HAVING COUNT(o.id) = 1
            ) subq
        """)).scalar() or 0
        
        outcome_results["binary_markets_single_outcome"] = binary_markets
        print(f"Binary markets with 1 explicit outcome: {binary_markets:,}")
        print(f"  (Can use implied outcomes via helpers_binary.py)")
        
        # Markets with valid prices
        markets_with_prices = session.execute(text("""
            SELECT COUNT(DISTINCT market_id)
            FROM outcomes
            WHERE price > 0 AND price <= 1
        """)).scalar() or 0
        
        outcome_results["markets_with_valid_prices"] = markets_with_prices
        print(f"Markets with valid outcome prices: {markets_with_prices:,}")
        
        # Outcome price freshness
        stale_threshold = datetime.now(timezone.utc) - timedelta(days=7)
        stale_outcomes = session.execute(text("""
            SELECT COUNT(*)
            FROM outcomes
            WHERE updated_at < :threshold
        """), {"threshold": stale_threshold}).scalar() or 0
        
        outcome_results["stale_outcomes"] = stale_outcomes
        print(f"Outcomes with stale prices (>7 days old): {stale_outcomes:,}")
        
        results["outcome_analysis"] = outcome_results
        
        # ============================================================
        # TASK 3: Orderbook Data Availability
        # ============================================================
        print("\n" + "=" * 80)
        print("TASK 3: Orderbook Data Availability")
        print("=" * 80)
        print()
        
        orderbook_results = {}
        
        # Total orderbook snapshots
        total_snapshots = session.query(func.count(OrderbookSnapshotModel.id)).scalar() or 0
        orderbook_results["total_snapshots"] = total_snapshots
        
        print(f"Total Orderbook Snapshots: {total_snapshots:,}")
        
        if total_snapshots > 0:
            # Markets with orderbook data
            markets_with_orderbook = session.query(
                func.count(func.distinct(OrderbookSnapshotModel.market_id))
            ).scalar() or 0
            
            # Outcomes with orderbook data
            outcomes_with_orderbook = session.query(
                func.count(func.distinct(OrderbookSnapshotModel.outcome_id))
            ).scalar() or 0
            
            # Time range
            time_range = session.query(
                func.min(OrderbookSnapshotModel.timestamp),
                func.max(OrderbookSnapshotModel.timestamp)
            ).first()
            
            orderbook_results["markets_with_orderbook"] = markets_with_orderbook
            orderbook_results["outcomes_with_orderbook"] = outcomes_with_orderbook
            orderbook_results["earliest_snapshot"] = time_range[0].isoformat() if time_range[0] else None
            orderbook_results["latest_snapshot"] = time_range[1].isoformat() if time_range[1] else None
            
            if time_range[0] and time_range[1]:
                days_span = (time_range[1] - time_range[0]).days
                orderbook_results["days_span"] = days_span
                print(f"  Markets with orderbook data: {markets_with_orderbook:,}")
                print(f"  Outcomes with orderbook data: {outcomes_with_orderbook:,}")
                print(f"  Earliest: {time_range[0]}")
                print(f"  Latest: {time_range[1]}")
                print(f"  Time Span: {days_span} days")
            else:
                orderbook_results["days_span"] = 0
        else:
            orderbook_results["markets_with_orderbook"] = 0
            orderbook_results["outcomes_with_orderbook"] = 0
            orderbook_results["days_span"] = 0
            print("  No orderbook data available")
        
        results["orderbook_analysis"] = orderbook_results
        
        # ============================================================
        # TASK 4: Cross-Market Data Analysis
        # ============================================================
        print("\n" + "=" * 80)
        print("TASK 4: Cross-Market Data Analysis")
        print("=" * 80)
        print()
        
        cross_market_results = {}
        
        # Find markets with similar questions (potential related markets)
        # Simple keyword-based approach - sample for performance
        markets = market_repo.list_open(limit=500)  # Sample for performance
        market_questions = {m.id: m.question.lower() if m.question else "" for m in markets}
        
        # Group by category
        markets_by_category = defaultdict(list)
        for market in markets:
            if market.category:
                markets_by_category[market.category].append(market.id)
        
        cross_market_results["markets_by_category"] = {
            cat: len(mids) for cat, mids in markets_by_category.items()
        }
        
        print(f"Markets by Category (potential related markets):")
        for category, count in sorted(cross_market_results["markets_by_category"].items(), key=lambda x: x[1], reverse=True)[:10]:
            print(f"  {category}: {count} markets")
        
        # Markets with same keywords (simple heuristic)
        # This is a simplified check - full analysis would use MarketRelationshipGraph
        print(f"\nNote: Full cross-market analysis requires MarketRelationshipGraph")
        print(f"  (checks logical relationships: subset, mutex, etc.)")
        
        cross_market_results["total_open_markets"] = len(markets)
        results["cross_market_analysis"] = cross_market_results
        
        # ============================================================
        # TASK 5: Correlation Data Availability
        # ============================================================
        print("\n" + "=" * 80)
        print("TASK 5: Correlation Data Availability")
        print("=" * 80)
        print()
        
        correlation_results = {}
        
        # Check if we have sufficient data for correlation calculation
        # Need: At least 30 data points per market pair
        
        # Get markets with sufficient OHLCV data (30+ bars)
        markets_with_sufficient_data = session.execute(text("""
            SELECT market_id, COUNT(*) as bar_count
            FROM ohlcv_bars
            WHERE timeframe = '1h'
            GROUP BY market_id
            HAVING COUNT(*) >= 30
        """)).fetchall()
        
        correlation_results["markets_with_sufficient_data"] = len(markets_with_sufficient_data)
        correlation_results["min_data_points_required"] = 30
        
        print(f"Markets with 30+ hourly bars (minimum for correlation): {len(markets_with_sufficient_data):,}")
        
        # Estimate potential market pairs
        if len(markets_with_sufficient_data) >= 2:
            potential_pairs = len(markets_with_sufficient_data) * (len(markets_with_sufficient_data) - 1) // 2
            correlation_results["potential_market_pairs"] = potential_pairs
            print(f"Potential market pairs for correlation: {potential_pairs:,}")
        else:
            correlation_results["potential_market_pairs"] = 0
            print("Insufficient markets for correlation analysis")
        
        # Check for existing correlation data
        # (Would check correlation_matrix table if it exists)
        correlation_results["correlation_matrix_available"] = False
        print("Correlation matrix: Not checked (requires correlation service)")
        
        results["correlation_analysis"] = correlation_results
        
        # ============================================================
        # TASK 6: Data Time Range Analysis
        # ============================================================
        print("\n" + "=" * 80)
        print("TASK 6: Data Time Range Analysis")
        print("=" * 80)
        print()
        
        time_range_results = {}
        
        # OHLCV time range
        ohlcv_range = session.query(
            func.min(OHLCVBarModel.timestamp),
            func.max(OHLCVBarModel.timestamp)
        ).first()
        
        if ohlcv_range[0] and ohlcv_range[1]:
            ohlcv_span = (ohlcv_range[1] - ohlcv_range[0]).days
            time_range_results["ohlcv_earliest"] = ohlcv_range[0].isoformat()
            time_range_results["ohlcv_latest"] = ohlcv_range[1].isoformat()
            time_range_results["ohlcv_days_span"] = ohlcv_span
            print(f"OHLCV Data:")
            print(f"  Earliest: {ohlcv_range[0]}")
            print(f"  Latest: {ohlcv_range[1]}")
            print(f"  Span: {ohlcv_span} days")
            
            if ohlcv_span >= 90:
                print(f"  Status: Sufficient for backtesting (90+ days)")
            elif ohlcv_span >= 30:
                print(f"  Status: Limited backtesting (30-90 days)")
            else:
                print(f"  Status: Insufficient for backtesting (<30 days)")
        else:
            time_range_results["ohlcv_earliest"] = None
            time_range_results["ohlcv_latest"] = None
            time_range_results["ohlcv_days_span"] = 0
            print("OHLCV Data: No data available")
        
        # Orderbook time range (if available)
        if total_snapshots > 0:
            ob_range = session.query(
                func.min(OrderbookSnapshotModel.timestamp),
                func.max(OrderbookSnapshotModel.timestamp)
            ).first()
            
            if ob_range[0] and ob_range[1]:
                ob_span = (ob_range[1] - ob_range[0]).days
                time_range_results["orderbook_earliest"] = ob_range[0].isoformat()
                time_range_results["orderbook_latest"] = ob_range[1].isoformat()
                time_range_results["orderbook_days_span"] = ob_span
                print(f"\nOrderbook Data:")
                print(f"  Earliest: {ob_range[0]}")
                print(f"  Latest: {ob_range[1]}")
                print(f"  Span: {ob_span} days")
        
        results["time_range_analysis"] = time_range_results
        
        # ============================================================
        # TASK 7: Data Quality Assessment
        # ============================================================
        print("\n" + "=" * 80)
        print("TASK 7: Data Quality Assessment")
        print("=" * 80)
        print()
        
        quality_results = {}
        
        # Check for invalid prices
        invalid_prices = session.execute(text("""
            SELECT COUNT(*)
            FROM outcomes
            WHERE price < 0 OR price > 1
        """)).scalar() or 0
        
        total_outcomes_with_prices = session.execute(text("""
            SELECT COUNT(*)
            FROM outcomes
            WHERE price IS NOT NULL
        """)).scalar() or 0
        
        quality_results["invalid_prices"] = invalid_prices
        quality_results["total_outcomes_with_prices"] = total_outcomes_with_prices
        
        if total_outcomes_with_prices > 0:
            invalid_pct = (invalid_prices / total_outcomes_with_prices) * 100
            quality_results["invalid_price_percentage"] = invalid_pct
            print(f"Invalid Prices (outside 0.0-1.0): {invalid_prices:,} / {total_outcomes_with_prices:,} ({invalid_pct:.2f}%)")
        else:
            quality_results["invalid_price_percentage"] = 0
            print("No outcome prices to validate")
        
        # Check for stale data (prices not updated recently)
        recent_threshold = datetime.now(timezone.utc) - timedelta(hours=24)
        stale_prices = session.execute(text("""
            SELECT COUNT(*)
            FROM outcomes
            WHERE updated_at < :threshold
        """), {"threshold": recent_threshold}).scalar() or 0
        
        quality_results["stale_prices_24h"] = stale_prices
        print(f"Stale Prices (>24 hours old): {stale_prices:,}")
        
        # Check OHLCV data quality (null values, invalid prices)
        invalid_ohlcv = session.execute(text("""
            SELECT COUNT(*)
            FROM ohlcv_bars
            WHERE close < 0 OR close > 1 OR close IS NULL
        """)).scalar() or 0
        
        total_ohlcv = session.query(func.count(OHLCVBarModel.id)).scalar() or 0
        
        quality_results["invalid_ohlcv_bars"] = invalid_ohlcv
        quality_results["total_ohlcv_bars"] = total_ohlcv
        
        if total_ohlcv > 0:
            invalid_ohlcv_pct = (invalid_ohlcv / total_ohlcv) * 100
            quality_results["invalid_ohlcv_percentage"] = invalid_ohlcv_pct
            print(f"Invalid OHLCV Bars: {invalid_ohlcv:,} / {total_ohlcv:,} ({invalid_ohlcv_pct:.2f}%)")
        else:
            quality_results["invalid_ohlcv_percentage"] = 0
        
        results["data_quality"] = quality_results
        
        # ============================================================
        # Gap Identification
        # ============================================================
        print("\n" + "=" * 80)
        print("GAP IDENTIFICATION")
        print("=" * 80)
        print()
        
        gaps = []
        
        # Gap 1: Markets without complete outcome OHLCV coverage
        if ohlcv_results["markets_complete_coverage"] == 0:
            gaps.append({
                "type": "critical",
                "description": "No markets have complete OHLCV coverage for all outcomes",
                "impact": "Cannot backtest probability sum arbitrage (requires all outcomes to have price data)",
                "required_for": "StatisticalArbitrageStrategy",
            })
        
        # Gap 2: Insufficient time range
        if time_range_results.get("ohlcv_days_span", 0) < 90:
            gaps.append({
                "type": "high",
                "description": f"Insufficient time range: {time_range_results.get('ohlcv_days_span', 0)} days (need 90+ days)",
                "impact": "Limited backtesting capability",
                "required_for": "All arbitrage strategies",
            })
        
        # Gap 3: No orderbook data
        if orderbook_results["total_snapshots"] == 0:
            gaps.append({
                "type": "high",
                "description": "No orderbook snapshot data available",
                "impact": "Cannot backtest spread capture strategy",
                "required_for": "SpreadCaptureStrategy",
            })
        
        # Gap 4: Insufficient markets for correlation
        if correlation_results["markets_with_sufficient_data"] < 10:
            gaps.append({
                "type": "medium",
                "description": f"Only {correlation_results['markets_with_sufficient_data']} markets with sufficient data for correlation",
                "impact": "Limited correlation arbitrage opportunities",
                "required_for": "CorrelationArbitrageStrategy",
            })
        
        # Gap 5: Markets with partial outcome coverage
        if ohlcv_results["markets_partial_coverage"] > 0:
            gaps.append({
                "type": "medium",
                "description": f"{ohlcv_results['markets_partial_coverage']} markets have partial outcome coverage",
                "impact": "Cannot calculate probability sum for these markets",
                "required_for": "StatisticalArbitrageStrategy",
            })
        
        results["gaps"] = gaps
        
        for i, gap in enumerate(gaps, 1):
            print(f"{i}. [{gap['type'].upper()}] {gap['description']}")
            print(f"   Impact: {gap['impact']}")
            print(f"   Required for: {gap['required_for']}")
            print()
        
        # ============================================================
        # Viability Assessment
        # ============================================================
        print("=" * 80)
        print("VIABILITY ASSESSMENT BY STRATEGY")
        print("=" * 80)
        print()
        
        viability = {}
        
        # Statistical Arbitrage
        can_stat_arb = (
            ohlcv_results["markets_complete_coverage"] > 0 and
            time_range_results.get("ohlcv_days_span", 0) >= 30
        )
        viability["statistical_arbitrage"] = {
            "viable": can_stat_arb,
            "reason": "Complete outcome coverage required" if not can_stat_arb else "Data sufficient",
            "markets_available": ohlcv_results["markets_complete_coverage"],
        }
        
        # Spread Capture
        can_spread = orderbook_results["total_snapshots"] > 0
        viability["spread_capture"] = {
            "viable": can_spread,
            "reason": "Orderbook data required" if not can_spread else "Data sufficient",
            "snapshots_available": orderbook_results["total_snapshots"],
        }
        
        # Correlation Arbitrage
        can_correlation = correlation_results["markets_with_sufficient_data"] >= 10
        viability["correlation_arbitrage"] = {
            "viable": can_correlation,
            "reason": "Need 10+ markets with 30+ bars" if not can_correlation else "Data sufficient",
            "markets_available": correlation_results["markets_with_sufficient_data"],
        }
        
        # Cross-Market Arbitrage
        can_cross_market = len(markets) >= 10
        viability["cross_market_arbitrage"] = {
            "viable": can_cross_market,
            "reason": "Need multiple markets" if not can_cross_market else "Data sufficient",
            "markets_available": len(markets),
        }
        
        results["viability"] = viability
        
        for strategy, assessment in viability.items():
            status = "VIABLE" if assessment["viable"] else "NOT VIABLE"
            print(f"{strategy.replace('_', ' ').title()}: {status}")
            print(f"  Reason: {assessment['reason']}")
            if "markets_available" in assessment:
                print(f"  Markets Available: {assessment['markets_available']}")
            if "snapshots_available" in assessment:
                print(f"  Snapshots Available: {assessment['snapshots_available']:,}")
            print()
        
        # ============================================================
        # Recommendations
        # ============================================================
        print("=" * 80)
        print("RECOMMENDATIONS")
        print("=" * 80)
        print()
        
        recommendations = []
        
        if ohlcv_results["markets_complete_coverage"] == 0:
            recommendations.append({
                "priority": "CRITICAL",
                "action": "Backfill OHLCV data for ALL outcomes (not just primary)",
                "command": "python scripts/backfill_historical.py --all --multi-outcome --days 180",
                "reason": "Required for probability sum arbitrage backtesting",
            })
        
        if time_range_results.get("ohlcv_days_span", 0) < 90:
            recommendations.append({
                "priority": "HIGH",
                "action": f"Backfill additional historical data (currently {time_range_results.get('ohlcv_days_span', 0)} days, need 90+)",
                "command": "python scripts/backfill_historical.py --all --days 180",
                "reason": "Minimum 90 days required for robust backtesting",
            })
        
        if orderbook_results["total_snapshots"] == 0:
            recommendations.append({
                "priority": "HIGH",
                "action": "Collect orderbook snapshot data",
                "command": "Set up orderbook streaming service or periodic collection",
                "reason": "Required for spread capture strategy backtesting",
            })
        
        if ohlcv_results["markets_partial_coverage"] > 0:
            recommendations.append({
                "priority": "MEDIUM",
                "action": f"Backfill missing outcome OHLCV data for {ohlcv_results['markets_partial_coverage']} markets",
                "command": "Identify markets with partial coverage and backfill missing outcomes",
                "reason": "Enables more markets for probability sum arbitrage",
            })
        
        results["recommendations"] = recommendations
        
        for i, rec in enumerate(recommendations, 1):
            print(f"{i}. [{rec['priority']}] {rec['action']}")
            print(f"   Command: {rec['command']}")
            print(f"   Reason: {rec['reason']}")
            print()
    
    return results


def print_summary(results: dict) -> None:
    """Print executive summary of analysis results."""
    print("\n" + "=" * 80)
    print("EXECUTIVE SUMMARY")
    print("=" * 80)
    print()
    
    print("Data Availability:")
    print(f"  OHLCV Bars: {sum(r.get('total_bars', 0) for r in results['ohlcv_analysis'].values() if isinstance(r, dict)):,}")
    print(f"  Markets with Complete Coverage: {results['ohlcv_analysis'].get('markets_complete_coverage', 0)}")
    print(f"  Orderbook Snapshots: {results['orderbook_analysis'].get('total_snapshots', 0):,}")
    print(f"  Time Span: {results['time_range_analysis'].get('ohlcv_days_span', 0)} days")
    print()
    
    print("Viability:")
    for strategy, assessment in results['viability'].items():
        status = "YES" if assessment["viable"] else "NO"
        print(f"  {strategy.replace('_', ' ').title()}: {status}")
    print()
    
    print(f"Critical Gaps: {len([g for g in results['gaps'] if g['type'] == 'critical'])}")
    print(f"High Priority Gaps: {len([g for g in results['gaps'] if g['type'] == 'high'])}")
    print(f"Medium Priority Gaps: {len([g for g in results['gaps'] if g['type'] == 'medium'])}")
    print()


def main() -> None:
    """Main entry point."""
    try:
        print("=" * 80)
        print("ARBITRAGE STRATEGY DATA REQUIREMENTS ANALYSIS")
        print("=" * 80)
        print()
        print("Analyzing current backfill data to identify gaps before backtesting...")
        print()
        
        results = analyze_arbitrage_data_requirements()
        print_summary(results)
        
        # Save results to JSON for report generation
        import json
        output_file = Path(__file__).parent.parent / "ARBITRAGE_DATA_ANALYSIS_RAW.json"
        with open(output_file, "w") as f:
            json.dump(results, f, indent=2, default=str)
        
        print(f"\nDetailed results saved to: {output_file}")
        print("\nNext: Generate analysis report from these results")
        
    except Exception as e:
        logger.error("analysis_failed", error=str(e), exc_info=True)
        print(f"\nError during analysis: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
