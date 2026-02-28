#!/usr/bin/env python3
"""
Data Quality Audit for Strategy Signal Generation.

Comprehensive audit to understand why TimeDecayValueStrategy and ClearWinDetection
produce 0 signals by analyzing data completeness and identifying systematic gaps.

Usage:
    python scripts/data_quality_audit.py [--output path/to/report.yaml]
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import func, text, case, and_, or_

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.models import (
    MarketModel,
    OutcomeModel,
    OHLCVBarModel,
)

setup_logging()
logger = get_logger(__name__)


class DataQualityAuditor:
    """Comprehensive data quality auditor for strategy requirements."""

    def __init__(self) -> None:
        """Initialize the auditor."""
        self.database = get_database()
        self.results: dict[str, Any] = {}

    def run_full_audit(self) -> dict[str, Any]:
        """Run the complete data quality audit.

        Returns:
            Dictionary containing all audit results.
        """
        logger.info("Starting comprehensive data quality audit...")

        with self.database.session() as session:
            # Basic counts
            self.results["audit_timestamp"] = datetime.now(timezone.utc).isoformat()
            self.results["summary"] = self._audit_summary(session)
            self.results["market_counts"] = self._audit_market_counts(session)
            self.results["end_date_analysis"] = self._audit_end_date(session)
            self.results["outcome_analysis"] = self._audit_outcomes(session)
            self.results["ohlcv_analysis"] = self._audit_ohlcv(session)
            self.results["strategy_readiness"] = self._audit_strategy_readiness(session)
            self.results["gap_analysis"] = self._audit_gaps(session)
            self.results["high_value_gaps"] = self._audit_high_value_gaps(session)
            self.results["recommendations"] = self._generate_recommendations()

        logger.info("Audit complete")
        return self.results

    def _audit_summary(self, session) -> dict[str, Any]:
        """Generate high-level summary."""
        # All summary stats in a single query
        summary_query = text("""
            WITH market_stats AS (
                SELECT 
                    m.id,
                    m.status,
                    m.end_date,
                    COUNT(o.id) as outcome_count,
                    SUM(CASE WHEN o.price > 0 AND o.price < 1 THEN 1 ELSE 0 END) as priced_count
                FROM markets m
                LEFT JOIN outcomes o ON o.market_id = m.id
                GROUP BY m.id, m.status, m.end_date
            )
            SELECT 
                COUNT(*) as total_markets,
                SUM(CASE WHEN status = 'open' THEN 1 ELSE 0 END) as open_markets,
                SUM(CASE WHEN status = 'open' AND end_date IS NOT NULL AND outcome_count >= 2 AND priced_count >= 2 THEN 1 ELSE 0 END) as strategy_ready
            FROM market_stats
        """)
        result = session.execute(summary_query).fetchone()
        
        total = result[0] or 0
        open_markets = result[1] or 0
        complete_count = result[2] or 0

        return {
            "total_markets": total,
            "open_markets": open_markets,
            "strategy_ready_markets": complete_count,
            "signal_opportunity_loss_pct": round(
                (1 - complete_count / max(open_markets, 1)) * 100, 2
            ),
        }

    def _audit_market_counts(self, session) -> dict[str, Any]:
        """Audit market counts by status and category."""
        # By status - use raw SQL for speed
        status_query = text("""
            SELECT COALESCE(status, 'null') as status, COUNT(*) as count
            FROM markets
            GROUP BY status
        """)
        by_status = {row[0]: row[1] for row in session.execute(status_query).fetchall()}

        # By category (top 15) - use raw SQL for speed
        category_query = text("""
            SELECT COALESCE(category, 'uncategorized') as category, COUNT(*) as count
            FROM markets
            WHERE status = 'open'
            GROUP BY category
            ORDER BY COUNT(*) DESC
            LIMIT 15
        """)
        by_category = {row[0]: row[1] for row in session.execute(category_query).fetchall()}

        return {
            "by_status": by_status,
            "by_category": by_category,
        }

    def _audit_end_date(self, session) -> dict[str, Any]:
        """Audit end_date completeness for TimeDecayValueStrategy."""
        # All end_date metrics in a single efficient query
        end_date_query = text("""
            SELECT 
                COUNT(*) as total_open,
                SUM(CASE WHEN end_date IS NOT NULL THEN 1 ELSE 0 END) as has_end_date,
                SUM(CASE WHEN end_date IS NULL THEN 1 ELSE 0 END) as missing_end_date,
                SUM(CASE WHEN end_date IS NULL AND created_at IS NOT NULL THEN 1 ELSE 0 END) as has_created_at_fallback,
                SUM(CASE WHEN end_date IS NOT NULL AND end_date > NOW() + INTERVAL '1 hour' AND end_date < NOW() + INTERVAL '24 hours' THEN 1 ELSE 0 END) as in_valid_range
            FROM markets
            WHERE status = 'open'
        """)
        result = session.execute(end_date_query).fetchone()
        
        total_open = result[0] or 0
        has_end_date = result[1] or 0
        missing_end_date = result[2] or 0
        has_created_at = result[3] or 0
        in_valid_range = result[4] or 0

        # End date by category
        end_date_by_category_query = text("""
            SELECT 
                COALESCE(category, 'uncategorized') as category,
                COUNT(*) as total,
                SUM(CASE WHEN end_date IS NOT NULL THEN 1 ELSE 0 END) as has_end_date,
                ROUND(100.0 * SUM(CASE WHEN end_date IS NOT NULL THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 1) as pct
            FROM markets
            WHERE status = 'open'
            GROUP BY category
            ORDER BY COUNT(*) DESC
            LIMIT 10
        """)
        end_date_by_category = [
            {"category": row[0], "total": row[1], "has_end_date": row[2], "pct": float(row[3]) if row[3] else 0}
            for row in session.execute(end_date_by_category_query).fetchall()
        ]

        return {
            "total_open_markets": total_open,
            "has_end_date": {
                "count": has_end_date,
                "percent": round(has_end_date / max(total_open, 1) * 100, 2),
            },
            "missing_end_date": {
                "count": missing_end_date,
                "percent": round(missing_end_date / max(total_open, 1) * 100, 2),
            },
            "missing_but_has_created_at": {
                "count": has_created_at,
                "percent": round(has_created_at / max(missing_end_date, 1) * 100, 2),
            },
            "in_valid_timedecay_range_1_24h": {
                "count": in_valid_range,
                "percent": round(in_valid_range / max(total_open, 1) * 100, 2),
            },
            "by_category": end_date_by_category,
        }

    def _audit_outcomes(self, session) -> dict[str, Any]:
        """Audit outcome completeness for ClearWinDetection."""
        # Combined outcome metrics in a single efficient query
        outcome_metrics_query = text("""
            WITH market_outcome_counts AS (
                SELECT 
                    m.id,
                    COUNT(o.id) as outcome_count,
                    SUM(CASE WHEN o.price > 0 AND o.price < 1 THEN 1 ELSE 0 END) as priced_count
                FROM markets m
                LEFT JOIN outcomes o ON o.market_id = m.id
                WHERE m.status = 'open'
                GROUP BY m.id
            )
            SELECT 
                COUNT(*) as total_open,
                SUM(CASE WHEN outcome_count > 0 THEN 1 ELSE 0 END) as with_outcomes,
                SUM(CASE WHEN outcome_count >= 2 THEN 1 ELSE 0 END) as with_2plus,
                SUM(CASE WHEN priced_count >= 2 THEN 1 ELSE 0 END) as with_2plus_priced
            FROM market_outcome_counts
        """)
        result = session.execute(outcome_metrics_query).fetchone()
        
        total_open = result[0] or 0
        markets_with_outcomes = result[1] or 0
        markets_2plus_outcomes = result[2] or 0
        markets_with_priced_outcomes = result[3] or 0

        # Outcome count distribution
        outcome_distribution_query = text("""
            SELECT 
                CASE 
                    WHEN outcome_count = 0 THEN '0'
                    WHEN outcome_count = 1 THEN '1'
                    WHEN outcome_count = 2 THEN '2'
                    WHEN outcome_count BETWEEN 3 AND 5 THEN '3-5'
                    ELSE '6+'
                END as bucket,
                COUNT(*) as market_count
            FROM (
                SELECT m.id, COUNT(o.id) as outcome_count
                FROM markets m
                LEFT JOIN outcomes o ON o.market_id = m.id
                WHERE m.status = 'open'
                GROUP BY m.id
            ) subq
            GROUP BY bucket
            ORDER BY bucket
        """)
        outcome_distribution = {
            row[0]: row[1]
            for row in session.execute(outcome_distribution_query).fetchall()
        }

        # Price distribution for outcomes
        price_distribution_query = text("""
            SELECT 
                CASE 
                    WHEN price IS NULL THEN 'null'
                    WHEN price = 0 THEN 'zero'
                    WHEN price > 0 AND price < 0.1 THEN '0.01-0.10'
                    WHEN price >= 0.1 AND price < 0.5 THEN '0.10-0.50'
                    WHEN price >= 0.5 AND price < 0.9 THEN '0.50-0.90'
                    WHEN price >= 0.9 AND price < 1 THEN '0.90-0.99'
                    WHEN price = 1 THEN 'one'
                    ELSE 'invalid'
                END as bucket,
                COUNT(*) as outcome_count
            FROM outcomes o
            JOIN markets m ON m.id = o.market_id
            WHERE m.status = 'open'
            GROUP BY bucket
            ORDER BY bucket
        """)
        price_distribution = {
            row[0]: row[1]
            for row in session.execute(price_distribution_query).fetchall()
        }

        return {
            "total_open_markets": total_open,
            "markets_with_any_outcomes": {
                "count": markets_with_outcomes,
                "percent": round(markets_with_outcomes / max(total_open, 1) * 100, 2),
            },
            "markets_with_2plus_outcomes": {
                "count": markets_2plus_outcomes,
                "percent": round(markets_2plus_outcomes / max(total_open, 1) * 100, 2),
            },
            "markets_with_2plus_priced_outcomes": {
                "count": markets_with_priced_outcomes,
                "percent": round(
                    markets_with_priced_outcomes / max(total_open, 1) * 100, 2
                ),
            },
            "outcome_count_distribution": outcome_distribution,
            "price_distribution": price_distribution,
        }

    def _audit_ohlcv(self, session) -> dict[str, Any]:
        """Audit OHLCV data coverage."""
        # Get total open count from earlier result to avoid repeated query
        total_open = self.results.get("summary", {}).get("open_markets", 0)
        if total_open == 0:
            total_open = session.execute(text("SELECT COUNT(*) FROM markets WHERE status = 'open'")).scalar() or 0

        # Combined OHLCV metrics - this avoids multiple scans of the large ohlcv_bars table
        ohlcv_summary_query = text("""
            SELECT 
                COUNT(*) as total_bars,
                COUNT(DISTINCT market_id) as markets_with_ohlcv
            FROM ohlcv_bars
            WHERE market_id IS NOT NULL
        """)
        ohlcv_summary = session.execute(ohlcv_summary_query).fetchone()
        total_bars = ohlcv_summary[0] or 0
        markets_with_ohlcv = ohlcv_summary[1] or 0

        # Open markets with OHLCV
        open_markets_with_ohlcv_query = text("""
            SELECT COUNT(DISTINCT o.market_id)
            FROM ohlcv_bars o
            JOIN markets m ON m.id = o.market_id
            WHERE m.status = 'open'
        """)
        open_markets_with_ohlcv = (
            session.execute(open_markets_with_ohlcv_query).scalar() or 0
        )

        # OHLCV by timeframe
        ohlcv_by_timeframe_query = text("""
            SELECT 
                timeframe,
                COUNT(*) as bar_count,
                COUNT(DISTINCT market_id) as market_count
            FROM ohlcv_bars
            WHERE market_id IS NOT NULL
            GROUP BY timeframe
            ORDER BY bar_count DESC
        """)
        ohlcv_by_timeframe = [
            {"timeframe": row[0], "bar_count": row[1], "market_count": row[2]}
            for row in session.execute(ohlcv_by_timeframe_query).fetchall()
        ]

        # Data freshness - simplified query
        freshness_query = text("""
            WITH market_freshness AS (
                SELECT market_id, MAX(timestamp) as latest_bar
                FROM ohlcv_bars
                WHERE market_id IS NOT NULL
                GROUP BY market_id
            )
            SELECT 
                SUM(CASE WHEN latest_bar > NOW() - INTERVAL '24 hours' THEN 1 ELSE 0 END) as fresh_24h,
                SUM(CASE WHEN latest_bar > NOW() - INTERVAL '7 days' AND latest_bar <= NOW() - INTERVAL '24 hours' THEN 1 ELSE 0 END) as fresh_7d,
                SUM(CASE WHEN latest_bar <= NOW() - INTERVAL '7 days' THEN 1 ELSE 0 END) as stale
            FROM market_freshness
        """)
        freshness = session.execute(freshness_query).fetchone()

        return {
            "total_bars": total_bars,
            "markets_with_ohlcv": {
                "count": markets_with_ohlcv,
                "note": "All markets with any OHLCV data",
            },
            "open_markets_with_ohlcv": {
                "count": open_markets_with_ohlcv,
                "percent": round(
                    open_markets_with_ohlcv / max(total_open, 1) * 100, 2
                ),
            },
            "by_timeframe": ohlcv_by_timeframe,
            "data_freshness": {
                "fresh_24h": freshness[0] if freshness else 0,
                "fresh_7d": freshness[1] if freshness else 0,
                "stale_7d_plus": freshness[2] if freshness else 0,
            },
        }

    def _audit_strategy_readiness(self, session) -> dict[str, Any]:
        """Audit readiness for specific strategies."""
        # Get total from cached results
        total_open = self.results.get("summary", {}).get("open_markets", 0)
        if total_open == 0:
            total_open = session.execute(text("SELECT COUNT(*) FROM markets WHERE status = 'open'")).scalar() or 0

        # TimeDecayValueStrategy - basic requirements
        timedecay_ready_query = text("""
            SELECT COUNT(DISTINCT m.id)
            FROM markets m
            JOIN outcomes o ON o.market_id = m.id
            WHERE m.status = 'open'
              AND (
                  (m.end_date IS NOT NULL AND m.end_date > NOW() + INTERVAL '1 hour' AND m.end_date < NOW() + INTERVAL '24 hours')
                  OR
                  (m.end_date IS NULL AND m.created_at IS NOT NULL AND m.created_at > NOW() - INTERVAL '7 days')
              )
              AND o.price > 0 AND o.price < 1
        """)
        timedecay_ready = session.execute(timedecay_ready_query).scalar() or 0

        # TimeDecay with OHLCV - optimized with smaller subquery
        timedecay_with_ohlcv_query = text("""
            WITH ohlcv_markets AS (
                SELECT market_id
                FROM ohlcv_bars
                WHERE market_id IS NOT NULL
                GROUP BY market_id
                HAVING COUNT(*) >= 15
            )
            SELECT COUNT(DISTINCT m.id)
            FROM markets m
            JOIN outcomes o ON o.market_id = m.id
            JOIN ohlcv_markets om ON om.market_id = m.id
            WHERE m.status = 'open'
              AND (
                  (m.end_date IS NOT NULL AND m.end_date > NOW() + INTERVAL '1 hour' AND m.end_date < NOW() + INTERVAL '24 hours')
                  OR
                  (m.end_date IS NULL AND m.created_at IS NOT NULL AND m.created_at > NOW() - INTERVAL '7 days')
              )
              AND o.price > 0 AND o.price < 1
        """)
        timedecay_with_ohlcv = session.execute(timedecay_with_ohlcv_query).scalar() or 0

        # ClearWinDetection - basic requirements
        clearwin_ready_query = text("""
            SELECT COUNT(*)
            FROM (
                SELECT m.id
                FROM markets m
                JOIN outcomes o ON o.market_id = m.id
                WHERE m.status = 'open'
                  AND o.price > 0 AND o.price < 1
                GROUP BY m.id
                HAVING COUNT(o.id) >= 2
            ) subq
        """)
        clearwin_ready = session.execute(clearwin_ready_query).scalar() or 0

        # ClearWin with OHLCV fallback - optimized
        clearwin_with_fallback_query = text("""
            WITH priced_markets AS (
                SELECT m.id
                FROM markets m
                JOIN outcomes o ON o.market_id = m.id
                WHERE m.status = 'open' AND o.price > 0 AND o.price < 1
                GROUP BY m.id
                HAVING COUNT(o.id) >= 2
            ),
            binary_with_ohlcv AS (
                SELECT DISTINCT m.id
                FROM markets m
                JOIN outcomes o ON o.market_id = m.id
                WHERE m.status = 'open'
                  AND EXISTS (SELECT 1 FROM ohlcv_bars b WHERE b.market_id = m.id)
                GROUP BY m.id
                HAVING COUNT(DISTINCT o.id) = 2
            )
            SELECT COUNT(*) FROM (
                SELECT id FROM priced_markets
                UNION
                SELECT id FROM binary_with_ohlcv
            ) combined
        """)
        clearwin_with_fallback = (
            session.execute(clearwin_with_fallback_query).scalar() or 0
        )

        # Both strategies ready - simplified
        both_ready_query = text("""
            WITH ohlcv_markets AS (
                SELECT market_id
                FROM ohlcv_bars
                WHERE market_id IS NOT NULL
                GROUP BY market_id
                HAVING COUNT(*) >= 15
            )
            SELECT COUNT(*)
            FROM (
                SELECT m.id
                FROM markets m
                JOIN outcomes o ON o.market_id = m.id
                JOIN ohlcv_markets om ON om.market_id = m.id
                WHERE m.status = 'open'
                  AND m.end_date IS NOT NULL
                  AND m.end_date > NOW() + INTERVAL '1 hour'
                  AND m.end_date < NOW() + INTERVAL '24 hours'
                  AND o.price > 0 AND o.price < 1
                GROUP BY m.id
                HAVING COUNT(o.id) >= 2
            ) subq
        """)
        both_ready = session.execute(both_ready_query).scalar() or 0

        return {
            "total_open_markets": total_open,
            "timedecay_value_strategy": {
                "ready_basic": {
                    "count": timedecay_ready,
                    "percent": round(timedecay_ready / max(total_open, 1) * 100, 2),
                    "requirement": "end_date in 1-24h OR created_at fallback + priced outcome",
                },
                "ready_with_ohlcv": {
                    "count": timedecay_with_ohlcv,
                    "percent": round(timedecay_with_ohlcv / max(total_open, 1) * 100, 2),
                    "requirement": "above + 15+ OHLCV bars",
                },
            },
            "clear_win_detection": {
                "ready_basic": {
                    "count": clearwin_ready,
                    "percent": round(clearwin_ready / max(total_open, 1) * 100, 2),
                    "requirement": "2+ outcomes with prices in (0,1)",
                },
                "ready_with_fallback": {
                    "count": clearwin_with_fallback,
                    "percent": round(
                        clearwin_with_fallback / max(total_open, 1) * 100, 2
                    ),
                    "requirement": "above OR binary market with OHLCV",
                },
            },
            "both_strategies_ready": {
                "count": both_ready,
                "percent": round(both_ready / max(total_open, 1) * 100, 2),
                "requirement": "all requirements met for both strategies",
            },
        }

    def _audit_gaps(self, session) -> dict[str, Any]:
        """Analyze systematic gaps in data."""
        # Get total from cached results
        total_open = self.results.get("summary", {}).get("open_markets", 0)
        if total_open == 0:
            total_open = session.execute(text("SELECT COUNT(*) FROM markets WHERE status = 'open'")).scalar() or 0

        # All gap analysis in a single optimized query
        gap_query = text("""
            WITH market_data AS (
                SELECT 
                    m.id,
                    m.end_date IS NOT NULL as has_end_date,
                    COALESCE(priced.priced_count, 0) >= 2 as has_priced_outcomes
                FROM markets m
                LEFT JOIN (
                    SELECT market_id, COUNT(*) as priced_count
                    FROM outcomes
                    WHERE price > 0 AND price < 1
                    GROUP BY market_id
                ) priced ON priced.market_id = m.id
                WHERE m.status = 'open'
            )
            SELECT 
                SUM(CASE WHEN NOT has_end_date AND has_priced_outcomes THEN 1 ELSE 0 END) as only_missing_end_date,
                SUM(CASE WHEN has_end_date AND NOT has_priced_outcomes THEN 1 ELSE 0 END) as only_missing_outcomes,
                SUM(CASE WHEN NOT has_end_date AND NOT has_priced_outcomes THEN 1 ELSE 0 END) as missing_both,
                SUM(CASE WHEN has_end_date AND has_priced_outcomes THEN 1 ELSE 0 END) as complete
            FROM market_data
        """)
        result = session.execute(gap_query).fetchone()
        
        only_missing_end_date = result[0] or 0
        only_missing_outcomes = result[1] or 0
        missing_both = result[2] or 0
        complete = result[3] or 0

        return {
            "venn_diagram": {
                "only_missing_end_date": {
                    "count": only_missing_end_date,
                    "percent": round(
                        only_missing_end_date / max(total_open, 1) * 100, 2
                    ),
                    "fix": "Re-fetch end_date from Gamma API",
                },
                "only_missing_outcomes_or_prices": {
                    "count": only_missing_outcomes,
                    "percent": round(only_missing_outcomes / max(total_open, 1) * 100, 2),
                    "fix": "Re-fetch outcomes and prices from Gamma API",
                },
                "missing_both": {
                    "count": missing_both,
                    "percent": round(missing_both / max(total_open, 1) * 100, 2),
                    "fix": "Full market refresh required",
                },
                "complete": {
                    "count": complete,
                    "percent": round(complete / max(total_open, 1) * 100, 2),
                    "note": "Ready for both strategies",
                },
            },
        }

    def _audit_high_value_gaps(self, session) -> dict[str, Any]:
        """Identify high-value markets with missing data."""
        # High liquidity markets missing end_date
        high_liq_missing_end_date_query = text("""
            SELECT m.id, m.question, m.liquidity, m.category
            FROM markets m
            WHERE m.status = 'open'
              AND m.end_date IS NULL
              AND m.liquidity > 1000
            ORDER BY m.liquidity DESC
            LIMIT 10
        """)
        high_liq_missing_end_date = [
            {
                "market_id": row[0],
                "question": row[1][:100] + "..." if len(row[1]) > 100 else row[1],
                "liquidity": float(row[2]) if row[2] else 0,
                "category": row[3],
            }
            for row in session.execute(high_liq_missing_end_date_query).fetchall()
        ]

        # High liquidity markets missing outcomes
        high_liq_missing_outcomes_query = text("""
            SELECT m.id, m.question, m.liquidity, m.category, COUNT(o.id) as outcome_count
            FROM markets m
            LEFT JOIN outcomes o ON o.market_id = m.id AND o.price > 0 AND o.price < 1
            WHERE m.status = 'open'
              AND m.liquidity > 1000
            GROUP BY m.id, m.question, m.liquidity, m.category
            HAVING COUNT(o.id) < 2
            ORDER BY m.liquidity DESC
            LIMIT 10
        """)
        high_liq_missing_outcomes = [
            {
                "market_id": row[0],
                "question": row[1][:100] + "..." if len(row[1]) > 100 else row[1],
                "liquidity": float(row[2]) if row[2] else 0,
                "category": row[3],
                "current_outcomes": row[4],
            }
            for row in session.execute(high_liq_missing_outcomes_query).fetchall()
        ]

        return {
            "high_liquidity_missing_end_date": high_liq_missing_end_date,
            "high_liquidity_missing_outcomes": high_liq_missing_outcomes,
            "total_high_liq_markets_with_gaps": len(high_liq_missing_end_date)
            + len(high_liq_missing_outcomes),
        }

    def _generate_recommendations(self) -> list[dict[str, Any]]:
        """Generate prioritized recommendations based on audit results."""
        recommendations = []

        # Get gap counts from results
        gaps = self.results.get("gap_analysis", {}).get("venn_diagram", {})
        high_value = self.results.get("high_value_gaps", {})

        only_missing_end_date = gaps.get("only_missing_end_date", {}).get("count", 0)
        only_missing_outcomes = gaps.get("only_missing_outcomes_or_prices", {}).get(
            "count", 0
        )
        missing_both = gaps.get("missing_both", {}).get("count", 0)
        high_liq_gaps = high_value.get("total_high_liq_markets_with_gaps", 0)

        # Priority 1: High liquidity markets with any gap
        if high_liq_gaps > 0:
            recommendations.append(
                {
                    "priority": "critical",
                    "action": f"Re-fetch data for {high_liq_gaps} high-liquidity markets (>$1K) with missing data",
                    "impact": "High-value signal opportunities being missed",
                    "effort": "low",
                    "implementation": "Call GammaClient.get_market_outcomes() for each market_id",
                }
            )

        # Priority 2: Markets only missing end_date
        if only_missing_end_date > 0:
            recommendations.append(
                {
                    "priority": "high",
                    "action": f"Fetch end_date for {only_missing_end_date} markets that already have complete outcome data",
                    "impact": f"Would enable TimeDecayValueStrategy for {only_missing_end_date} additional markets",
                    "effort": "low",
                    "implementation": "Query Gamma API /markets/{id} to get endDate field",
                }
            )

        # Priority 3: Markets only missing outcomes
        if only_missing_outcomes > 0:
            recommendations.append(
                {
                    "priority": "high",
                    "action": f"Fetch outcomes/prices for {only_missing_outcomes} markets that have end_date",
                    "impact": f"Would enable ClearWinDetection for {only_missing_outcomes} additional markets",
                    "effort": "low",
                    "implementation": "Call GammaClient.get_market_outcomes() for each market_id",
                }
            )

        # Priority 4: Markets missing both
        if missing_both > 0:
            recommendations.append(
                {
                    "priority": "medium",
                    "action": f"Full refresh for {missing_both} markets missing both end_date and outcomes",
                    "impact": f"Would enable both strategies for {missing_both} markets",
                    "effort": "medium",
                    "implementation": "Re-sync from Gamma API: market details + outcomes",
                }
            )

        # Priority 5: Improve fallback logic
        strategy_readiness = self.results.get("strategy_readiness", {})
        timedecay_basic = (
            strategy_readiness.get("timedecay_value_strategy", {})
            .get("ready_basic", {})
            .get("count", 0)
        )
        timedecay_ohlcv = (
            strategy_readiness.get("timedecay_value_strategy", {})
            .get("ready_with_ohlcv", {})
            .get("count", 0)
        )

        if timedecay_basic > timedecay_ohlcv * 2:
            recommendations.append(
                {
                    "priority": "medium",
                    "action": "Improve TimeDecayValueStrategy fallback to work without OHLCV",
                    "impact": f"Would enable signals for {timedecay_basic - timedecay_ohlcv} additional markets",
                    "effort": "medium",
                    "implementation": "Modify strategy to use created_at + category-based duration estimation",
                }
            )

        # Priority 6: Parse question text for dates
        end_date_analysis = self.results.get("end_date_analysis", {})
        missing_end_date = end_date_analysis.get("missing_end_date", {}).get("count", 0)
        if missing_end_date > 100:
            recommendations.append(
                {
                    "priority": "low",
                    "action": f"Implement question text parsing to extract dates for {missing_end_date} markets",
                    "impact": "Better end_date coverage for markets with date in question",
                    "effort": "high",
                    "implementation": "Use regex/dateparser to extract dates from market.question text",
                }
            )

        return recommendations

    def save_report(self, output_path: str | Path) -> None:
        """Save audit results to YAML file.

        Args:
            output_path: Path to save the report.
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Convert any non-serializable types
        def make_serializable(obj):
            if isinstance(obj, Decimal):
                return float(obj)
            elif isinstance(obj, datetime):
                return obj.isoformat()
            elif isinstance(obj, dict):
                return {k: make_serializable(v) for k, v in obj.items()}
            elif isinstance(obj, list):
                return [make_serializable(item) for item in obj]
            return obj

        serializable_results = make_serializable(self.results)

        with open(output_path, "w") as f:
            yaml.dump(
                serializable_results,
                f,
                default_flow_style=False,
                sort_keys=False,
                allow_unicode=True,
            )

        logger.info(f"Report saved to {output_path}")

    def print_summary(self) -> None:
        """Print a human-readable summary to console."""
        print("\n" + "=" * 70)
        print("DATA QUALITY AUDIT SUMMARY")
        print("=" * 70)

        summary = self.results.get("summary", {})
        print(f"\n📊 OVERVIEW")
        print(f"   Total Markets: {summary.get('total_markets', 0):,}")
        print(f"   Open Markets: {summary.get('open_markets', 0):,}")
        print(f"   Strategy-Ready: {summary.get('strategy_ready_markets', 0):,}")
        print(
            f"   Signal Opportunity Loss: {summary.get('signal_opportunity_loss_pct', 0):.1f}%"
        )

        end_date = self.results.get("end_date_analysis", {})
        print(f"\n📅 END_DATE (TimeDecayValueStrategy)")
        has_end = end_date.get("has_end_date", {})
        print(f"   Has end_date: {has_end.get('count', 0):,} ({has_end.get('percent', 0):.1f}%)")
        missing_end = end_date.get("missing_end_date", {})
        print(
            f"   Missing end_date: {missing_end.get('count', 0):,} ({missing_end.get('percent', 0):.1f}%)"
        )
        valid_range = end_date.get("in_valid_timedecay_range_1_24h", {})
        print(
            f"   In valid range (1-24h): {valid_range.get('count', 0):,} ({valid_range.get('percent', 0):.1f}%)"
        )

        outcomes = self.results.get("outcome_analysis", {})
        print(f"\n👥 OUTCOMES (ClearWinDetection)")
        has_2plus = outcomes.get("markets_with_2plus_outcomes", {})
        print(f"   Has 2+ outcomes: {has_2plus.get('count', 0):,} ({has_2plus.get('percent', 0):.1f}%)")
        has_priced = outcomes.get("markets_with_2plus_priced_outcomes", {})
        print(
            f"   Has 2+ priced outcomes: {has_priced.get('count', 0):,} ({has_priced.get('percent', 0):.1f}%)"
        )

        ohlcv = self.results.get("ohlcv_analysis", {})
        print(f"\n📈 OHLCV DATA")
        print(f"   Total bars: {ohlcv.get('total_bars', 0):,}")
        open_with_ohlcv = ohlcv.get("open_markets_with_ohlcv", {})
        print(
            f"   Open markets with OHLCV: {open_with_ohlcv.get('count', 0):,} ({open_with_ohlcv.get('percent', 0):.1f}%)"
        )

        readiness = self.results.get("strategy_readiness", {})
        print(f"\n✅ STRATEGY READINESS")
        timedecay = readiness.get("timedecay_value_strategy", {}).get("ready_with_ohlcv", {})
        print(
            f"   TimeDecayValueStrategy: {timedecay.get('count', 0):,} ({timedecay.get('percent', 0):.1f}%)"
        )
        clearwin = readiness.get("clear_win_detection", {}).get("ready_with_fallback", {})
        print(
            f"   ClearWinDetection: {clearwin.get('count', 0):,} ({clearwin.get('percent', 0):.1f}%)"
        )
        both = readiness.get("both_strategies_ready", {})
        print(f"   Both Strategies: {both.get('count', 0):,} ({both.get('percent', 0):.1f}%)")

        gaps = self.results.get("gap_analysis", {}).get("venn_diagram", {})
        print(f"\n🔍 GAP ANALYSIS")
        only_end = gaps.get("only_missing_end_date", {})
        print(f"   Only missing end_date: {only_end.get('count', 0):,}")
        only_outcomes = gaps.get("only_missing_outcomes_or_prices", {})
        print(f"   Only missing outcomes/prices: {only_outcomes.get('count', 0):,}")
        both_missing = gaps.get("missing_both", {})
        print(f"   Missing both: {both_missing.get('count', 0):,}")
        complete = gaps.get("complete", {})
        print(f"   Complete: {complete.get('count', 0):,}")

        print(f"\n📋 TOP RECOMMENDATIONS")
        for i, rec in enumerate(self.results.get("recommendations", [])[:3], 1):
            print(f"   {i}. [{rec.get('priority', 'medium').upper()}] {rec.get('action', '')}")

        print("\n" + "=" * 70 + "\n")


def main() -> None:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Run comprehensive data quality audit for strategy signal generation"
    )
    parser.add_argument(
        "--output",
        "-o",
        type=str,
        default="docs/learnings/agent_01/data_quality_audit.yaml",
        help="Output path for YAML report",
    )

    args = parser.parse_args()

    auditor = DataQualityAuditor()
    auditor.run_full_audit()
    auditor.print_summary()
    auditor.save_report(args.output)


if __name__ == "__main__":
    main()
