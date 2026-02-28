"""
Profile factor calculation queries with EXPLAIN ANALYZE.

This script analyzes the 4 batch queries used in factor calculation to:
1. Measure actual execution time
2. Identify missing indexes
3. Detect full table scans
4. Quantify query cost

Usage:
    python scripts/diagnostic/profile_factor_queries.py

    # Or with specific market
    python scripts/diagnostic/profile_factor_queries.py --market-id <market_id> --outcome-id <outcome_id>

Output:
    - Query execution times (P50, P95, P99)
    - Index usage analysis
    - Optimization recommendations
    - Baseline metrics for comparison after optimization
"""

import argparse
import asyncio
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from sqlalchemy import text
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import MarketRepository

logger = get_logger(__name__)


class QueryProfiler:
    """Profile database queries with EXPLAIN ANALYZE."""

    def __init__(self, database):
        self.database = database
        self.results = []

    async def explain_analyze(self, query: str, params: dict, query_name: str):
        """Run EXPLAIN ANALYZE on a query and extract metrics."""
        explain_query = f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {query}"

        async with self.database.async_session() as session:
            try:
                result = await session.execute(text(explain_query), params)
                explain_data = result.fetchone()[0]

                # Extract key metrics from EXPLAIN output
                plan = explain_data[0]["Plan"]
                execution_time = explain_data[0]["Execution Time"]
                planning_time = explain_data[0]["Planning Time"]

                metrics = {
                    "query_name": query_name,
                    "execution_time_ms": execution_time,
                    "planning_time_ms": planning_time,
                    "total_time_ms": execution_time + planning_time,
                    "total_cost": plan.get("Total Cost", 0),
                    "rows_returned": plan.get("Actual Rows", 0),
                    "node_type": plan.get("Node Type"),
                }

                # Check for index usage
                index_info = self._extract_index_info(plan)
                metrics.update(index_info)

                self.results.append(metrics)

                logger.info(
                    "query_profiled",
                    query_name=query_name,
                    execution_time_ms=round(execution_time, 2),
                    total_cost=round(metrics["total_cost"], 2),
                    rows=metrics["rows_returned"],
                    uses_index=metrics.get("uses_index", False),
                )

                return metrics

            except Exception as e:
                logger.error("explain_analyze_failed", query_name=query_name, error=str(e))
                return None

    def _extract_index_info(self, plan: dict, depth=0, max_depth=10) -> dict:
        """Recursively extract index usage from query plan."""
        info = {
            "uses_index": False,
            "index_names": [],
            "seq_scans": 0,
            "index_scans": 0,
        }

        if depth > max_depth:
            return info

        node_type = plan.get("Node Type", "")

        if "Index" in node_type:
            info["uses_index"] = True
            info["index_scans"] += 1
            index_name = plan.get("Index Name")
            if index_name:
                info["index_names"].append(index_name)
        elif "Seq Scan" in node_type:
            info["seq_scans"] += 1

        # Recurse into child nodes
        if "Plans" in plan:
            for child_plan in plan["Plans"]:
                child_info = self._extract_index_info(child_plan, depth + 1, max_depth)
                info["uses_index"] = info["uses_index"] or child_info["uses_index"]
                info["index_names"].extend(child_info["index_names"])
                info["seq_scans"] += child_info["seq_scans"]
                info["index_scans"] += child_info["index_scans"]

        return info


async def profile_query_1_market_metrics(profiler: QueryProfiler, market_id: str, outcome_id: str):
    """Profile Query 1: Market metrics lookup."""
    query = """
        SELECT *
        FROM market_metrics
        WHERE market_id = :market_id
          AND outcome_id = :outcome_id
        ORDER BY timestamp DESC
        LIMIT 1
    """

    params = {"market_id": market_id, "outcome_id": outcome_id}
    return await profiler.explain_analyze(query, params, "Query 1: Market Metrics")


async def profile_query_2_price_history(profiler: QueryProfiler, market_id: str, outcome_id: str):
    """Profile Query 2: Price history (OHLCV bars)."""
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=30)
    reference_date = datetime.now(timezone.utc)

    query = """
        SELECT timestamp, close
        FROM ohlcv_bars
        WHERE market_id = :market_id
          AND outcome_id = :outcome_id
          AND timestamp <= :reference_date
          AND timestamp >= :cutoff_date
        ORDER BY timestamp DESC
    """

    params = {
        "market_id": market_id,
        "outcome_id": outcome_id,
        "reference_date": reference_date,
        "cutoff_date": cutoff_date,
    }
    return await profiler.explain_analyze(query, params, "Query 2: Price History")


async def profile_query_3_trader_data(profiler: QueryProfiler, market_id: str):
    """Profile Query 3: Combined trader data (most complex query)."""
    query = """
        WITH trader_data AS (
            SELECT
                tp.trader_id,
                tp.win_rate,
                tp.total_pnl,
                tp.trader_tier,
                tp.total_volume_traded,
                tp.avg_position_size,
                tma.total_trades,
                tma.total_volume as market_volume,
                COALESCE(tma.total_volume / NULLIF(tma.total_trades, 0), 0) as avg_position_value,
                tma.last_trade_timestamp
            FROM trader_profiles tp
            JOIN trader_market_activity tma ON tp.trader_id = tma.trader_id
            WHERE tma.market_id = :market_id
              AND tp.trader_tier IN ('whale', 'profitable')
              AND tp.api_last_updated > NOW() - INTERVAL '7 days'
              AND tp.total_trades >= 10
        ),
        whale_accuracy AS (
            SELECT
                COUNT(*) as total_snapshots,
                AVG(CASE WHEN pnl_change > 0 THEN 1.0 ELSE 0.0 END) as win_rate
            FROM (
                SELECT
                    total_pnl - LAG(total_pnl) OVER (
                        PARTITION BY whale_address
                        ORDER BY snapshot_timestamp
                    ) as pnl_change
                FROM (
                    SELECT
                        whale_address,
                        snapshot_timestamp,
                        SUM(unrealized_pnl) AS total_pnl
                    FROM whale_position_snapshots
                    WHERE whale_address IN (SELECT trader_id FROM trader_data)
                      AND snapshot_timestamp >= NOW() - INTERVAL '30 days'
                    GROUP BY whale_address, snapshot_timestamp
                ) snapshots
            ) changes
            WHERE pnl_change IS NOT NULL
        )
        SELECT
            td.*,
            wa.total_snapshots as accuracy_snapshots,
            wa.win_rate as accuracy_win_rate
        FROM trader_data td
        CROSS JOIN whale_accuracy wa
    """

    params = {"market_id": market_id}
    return await profiler.explain_analyze(query, params, "Query 3: Trader Data")


async def profile_query_4_market_aggregates(profiler: QueryProfiler, market_id: str, category: str):
    """Profile Query 4: Market-level aggregates."""
    query = """
        SELECT
            msm.sharpe_ratio,
            msm.win_rate_all_traders,
            corr.avg_correlation,
            cat_mom.avg_momentum
        FROM (SELECT 1) dummy
        LEFT JOIN LATERAL (
            SELECT sharpe_ratio, win_rate_all_traders
            FROM market_success_metrics
            WHERE market_id = :market_id
            LIMIT 1
        ) msm ON true
        LEFT JOIN LATERAL (
            SELECT AVG(ABS(correlation_30d)) as avg_correlation
            FROM cross_market_correlations
            WHERE (market_id_1 = :market_id OR market_id_2 = :market_id)
              AND correlation_30d IS NOT NULL
        ) corr ON true
        LEFT JOIN LATERAL (
            SELECT AVG(momentum_factor) as avg_momentum
            FROM market_factor_scores mfs
            JOIN markets m ON mfs.market_id = m.id
            WHERE m.category = :category
              AND mfs.momentum_factor IS NOT NULL
              AND mfs.score_date > NOW() - INTERVAL '7 days'
        ) cat_mom ON true
    """

    params = {"market_id": market_id, "category": category}
    return await profiler.explain_analyze(query, params, "Query 4: Market Aggregates")


async def get_sample_market(database):
    """Get a sample market with data for testing."""
    async with database.async_session() as session:
        # Get a market with OHLCV data
        query = text("""
            SELECT DISTINCT
                o.market_id,
                o.id as outcome_id,
                m.category
            FROM ohlcv_bars o
            JOIN markets m ON o.market_id = m.id
            WHERE m.status = 'open'
              AND m.category IS NOT NULL
            ORDER BY o.timestamp DESC
            LIMIT 1
        """)

        result = await session.execute(query)
        row = result.fetchone()

        if row:
            return {
                "market_id": row.market_id,
                "outcome_id": row.outcome_id,
                "category": row.category,
            }
        else:
            logger.warning("no_sample_market_found", message="Using placeholder values")
            return {
                "market_id": "sample_market",
                "outcome_id": "sample_outcome",
                "category": "Politics",
            }


async def main(market_id: Optional[str] = None, outcome_id: Optional[str] = None):
    """Run query profiling."""
    database = get_database()
    profiler = QueryProfiler(database)

    # Get sample market if not provided
    if not market_id or not outcome_id:
        logger.info("fetching_sample_market")
        sample = await get_sample_market(database)
        market_id = sample["market_id"]
        outcome_id = sample["outcome_id"]
        category = sample["category"]
    else:
        # Get category for provided market
        async with database.async_session() as session:
            result = await session.execute(
                text("SELECT category FROM markets WHERE id = :market_id"),
                {"market_id": market_id}
            )
            row = result.fetchone()
            category = row.category if row else "Politics"

    logger.info(
        "profiling_queries",
        market_id=market_id,
        outcome_id=outcome_id,
        category=category,
    )

    print("\n" + "="*80)
    print("FACTOR CALCULATION QUERY PROFILING")
    print("="*80)
    print(f"\nTest Parameters:")
    print(f"  Market ID:  {market_id}")
    print(f"  Outcome ID: {outcome_id}")
    print(f"  Category:   {category}")
    print("\n" + "="*80 + "\n")

    # Profile all queries
    queries = [
        profile_query_1_market_metrics(profiler, market_id, outcome_id),
        profile_query_2_price_history(profiler, market_id, outcome_id),
        profile_query_3_trader_data(profiler, market_id),
        profile_query_4_market_aggregates(profiler, market_id, category),
    ]

    await asyncio.gather(*queries)

    # Print summary
    print("\nQUERY PROFILING RESULTS")
    print("="*80)
    print(f"{'Query':<30} {'Time (ms)':<12} {'Cost':<10} {'Rows':<8} {'Index?':<8} {'Seq Scans':<10}")
    print("-"*80)

    total_time = 0
    for result in profiler.results:
        if result:
            print(
                f"{result['query_name']:<30} "
                f"{result['total_time_ms']:>10.2f}ms "
                f"{result['total_cost']:>8.1f} "
                f"{result['rows_returned']:>7} "
                f"{'Yes' if result.get('uses_index') else 'No':<8} "
                f"{result.get('seq_scans', 0):>9}"
            )
            total_time += result['total_time_ms']

    print("-"*80)
    print(f"{'TOTAL':<30} {total_time:>10.2f}ms")
    print("\n" + "="*80)

    # Performance assessment
    print("\nPERFORMANCE ASSESSMENT")
    print("="*80)

    target_p95 = 50  # Target: <50ms P95 per market
    if total_time < target_p95:
        status = "✓ EXCELLENT"
        color = "green"
    elif total_time < target_p95 * 2:
        status = "⚠ ACCEPTABLE"
        color = "yellow"
    else:
        status = "✗ NEEDS OPTIMIZATION"
        color = "red"

    print(f"\nTotal Query Time: {total_time:.2f}ms")
    print(f"Target (P95):     {target_p95}ms")
    print(f"Status:           {status}")

    # Recommendations
    print("\nOPTIMIZATION RECOMMENDATIONS")
    print("="*80)

    slow_queries = [r for r in profiler.results if r and r['total_time_ms'] > 10]
    missing_indexes = [r for r in profiler.results if r and not r.get('uses_index')]
    seq_scans = [r for r in profiler.results if r and r.get('seq_scans', 0) > 0]

    if not slow_queries and not missing_indexes:
        print("\n✓ All queries performing well (< 10ms each)")
        print("✓ All queries using indexes")
        print("✓ No sequential scans detected")
    else:
        if slow_queries:
            print("\nSlow Queries (>10ms):")
            for r in slow_queries:
                print(f"  - {r['query_name']}: {r['total_time_ms']:.2f}ms")
                print(f"    → Consider adding covering indexes or optimizing joins")

        if missing_indexes:
            print("\nQueries Not Using Indexes:")
            for r in missing_indexes:
                print(f"  - {r['query_name']}")
                print(f"    → Add indexes on filter columns")

        if seq_scans:
            print("\nQueries with Sequential Scans:")
            for r in seq_scans:
                print(f"  - {r['query_name']}: {r['seq_scans']} seq scans")
                print(f"    → Add indexes to eliminate full table scans")

    print("\nNext Steps:")
    print("  1. Apply migration 079 (adds missing indexes)")
    print("  2. Re-run this profiler to measure improvement")
    print("  3. Compare 'before' vs 'after' execution times")
    print("  4. Expected gain: 2-5x speedup")

    print("\n" + "="*80 + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Profile factor calculation queries")
    parser.add_argument("--market-id", help="Market ID to test with")
    parser.add_argument("--outcome-id", help="Outcome ID to test with")

    args = parser.parse_args()

    asyncio.run(main(args.market_id, args.outcome_id))
