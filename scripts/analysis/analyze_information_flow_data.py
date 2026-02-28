#!/usr/bin/env python3
"""
Comprehensive data analysis for Information Flow strategies.

Analyzes all required data sources (OHLCV, whale positions, flow metrics, 
trader performance, orderbooks, market resolutions) and identifies gaps
before backtesting.

NOTE: Uses breadth-only analysis (table existence + samples) to avoid
expensive COUNT queries on large tables. For detailed counts, use database
statistics or run targeted queries.
"""

from __future__ import annotations

import sys
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Dict, List, Any
from decimal import Decimal

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.core.types import Timeframe
from sqlalchemy import func, text, and_, or_
from sqlalchemy.orm import Session

setup_logging()
logger = get_logger(__name__)


def check_table_exists(session: Session, table_name: str) -> bool:
    """Check if a table exists in the database."""
    try:
        if session.bind.dialect.name == 'postgresql':
            result = session.execute(
                text("""
                    SELECT EXISTS (
                        SELECT FROM information_schema.tables 
                        WHERE table_schema = 'public' 
                        AND table_name = :table_name
                    )
                """),
                {"table_name": table_name}
            ).scalar()
            return bool(result)
        else:  # SQLite
            result = session.execute(
                text("""
                    SELECT name FROM sqlite_master 
                    WHERE type='table' AND name=:table_name
                """),
                {"table_name": table_name}
            ).fetchone()
            return result is not None
    except Exception as e:
        logger.warning(f"Error checking table {table_name}: {e}")
        return False


def analyze_ohlcv_data_quick(session: Session) -> Dict[str, Any]:
    """Quick OHLCV analysis - just check existence and sample."""
    logger.info("Analyzing OHLCV data (quick check)...")
    stats = {}
    
    for tf in ['1m', '5m', '1h', '1d']:
        try:
            has_data = session.execute(
                text("SELECT EXISTS (SELECT 1 FROM ohlcv_bars WHERE timeframe = :tf LIMIT 1)"),
                {"tf": tf}
            ).scalar()
            stats[tf] = {"has_data": has_data, "days_span": "unknown"}  # Skip date range for speed
        except Exception as e:
            stats[tf] = {"has_data": False, "error": str(e)}
    
    return stats


def analyze_ohlcv_data(session: Session) -> Dict[str, Any]:
    """Analyze OHLCV data availability.
    
    Returns:
        Dictionary with OHLCV statistics by timeframe.
    """
    logger.info("Analyzing OHLCV data...")
    
    from polytrader.data.storage.models import OHLCVBarModel
    
    stats = {}
    
    for timeframe in [Timeframe.MINUTE_1, Timeframe.MINUTE_5, Timeframe.HOUR_1, Timeframe.DAY_1]:
        tf_value = timeframe.value
        
        try:
            # First check if any data exists (very fast)
            has_data = session.execute(
                text("SELECT EXISTS (SELECT 1 FROM ohlcv_bars WHERE timeframe = :tf LIMIT 1)"),
                {"tf": tf_value}
            ).scalar()
            
            if not has_data:
                stats[tf_value] = {
                    "count": 0,
                    "earliest": None,
                    "latest": None,
                    "days_span": 0,
                    "markets_with_data": 0,
                    "unique_markets": 0,
                    "unique_outcomes": 0,
                }
                continue
            
            # Get date range (fast with indexes)
            date_range = session.execute(
                text("""
                    SELECT MIN(timestamp) as earliest, MAX(timestamp) as latest
                    FROM ohlcv_bars
                    WHERE timeframe = :tf
                """),
                {"tf": tf_value}
            ).fetchone()
            
            earliest = date_range[0] if date_range else None
            latest = date_range[1] if date_range else None
            days_span = (latest - earliest).days if (earliest and latest) else 0
            
            # Skip count - just verify data exists and get date range
            # Count is too expensive on large tables, we'll use "has_data" flag instead
            total_bars = "present" if has_data else 0
            
            # Skip expensive COUNT(DISTINCT) - just note that data exists
            # We can estimate from date range and total bars if needed
            unique_markets = "unknown"  # Skip expensive query
            unique_outcomes = "unknown"  # Skip expensive query
        
            stats[tf_value] = {
                "has_data": has_data,
                "earliest": earliest.isoformat() if earliest else None,
                "latest": latest.isoformat() if latest else None,
                "days_span": days_span,
                "markets_with_data": unique_markets,
                "unique_markets": unique_markets,
                "unique_outcomes": unique_outcomes,
            }
        except Exception as e:
            logger.warning(f"Error analyzing OHLCV for {tf_value}: {e}")
            stats[tf_value] = {
                "count": 0,
                "earliest": None,
                "latest": None,
                "days_span": 0,
                "markets_with_data": 0,
                "unique_markets": 0,
                "unique_outcomes": 0,
                "error": str(e),
            }
    
    return stats


def analyze_whale_data(session: Session) -> Dict[str, Any]:
    """Analyze whale position snapshot data.
    
    Returns:
        Dictionary with whale data statistics.
    """
    logger.info("Analyzing whale position data...")
    
    table_name = "whale_position_snapshots"
    
    if not check_table_exists(session, table_name):
        return {
            "table_exists": False,
            "count": 0,
            "earliest": None,
            "latest": None,
            "days_span": 0,
            "unique_whales": 0,
            "unique_markets": 0,
            "tier_distribution": {},
        }
    
    try:
        # Check if data exists (fast)
        has_data = session.execute(
            text(f"SELECT EXISTS (SELECT 1 FROM {table_name} LIMIT 1)")
        ).scalar()
        
        if not has_data:
            return {
                "table_exists": True,
                "has_data": False,
                "count": 0,
                "earliest": None,
                "latest": None,
                "days_span": 0,
                "unique_whales": 0,
                "unique_markets": 0,
                "tier_distribution": {},
            }
        
        # Get date range (fast with indexes)
        date_range = session.execute(
            text(f"SELECT MIN(snapshot_timestamp), MAX(snapshot_timestamp) FROM {table_name}")
        ).fetchone()
        
        earliest = date_range[0] if date_range else None
        latest = date_range[1] if date_range else None
        days_span = (latest - earliest).days if (earliest and latest) else 0
        
        # Sample records to verify structure (skip expensive counts)
        try:
            sample = session.execute(
                text(f"SELECT trader_address, market_id, trader_tier FROM {table_name} LIMIT 5")
            ).fetchall()
            has_sample = len(sample) > 0
            
            # Get tier distribution from sample
            tier_dist = {}
            if sample:
                for row in sample:
                    tier = row[2] if len(row) > 2 else None
                    if tier:
                        tier_dist[tier] = tier_dist.get(tier, 0) + 1
        except Exception as e:
            logger.warning(f"Could not sample whale data: {e}")
            has_sample = False
            tier_dist = {}
        
        unique_whales = "present" if has_sample else 0
        unique_markets = "present" if has_sample else 0
        avg_snapshots_per_day = "unknown"  # Skip calculation
        
        return {
            "table_exists": True,
            "has_data": has_data,
            "earliest": earliest.isoformat() if earliest else None,
            "latest": latest.isoformat() if latest else None,
            "days_span": days_span,
            "unique_whales": unique_whales,
            "unique_markets": unique_markets,
            "tier_distribution": tier_dist,
        }
    except Exception as e:
        logger.error(f"Error analyzing whale data: {e}", exc_info=True)
        return {
            "table_exists": True,
            "error": str(e),
            "count": 0,
        }


def analyze_flow_metrics(session: Session) -> Dict[str, Any]:
    """Analyze market flow metrics data.
    
    Returns:
        Dictionary with flow metrics statistics.
    """
    logger.info("Analyzing market flow metrics...")
    
    from polytrader.data.storage.trader_models import MarketFlowMetricsModel
    
    try:
        # Set timeout for large queries
        if session.bind.dialect.name == 'postgresql':
            session.execute(text("SET statement_timeout = '30s'"))
        
        # Use single efficient query
        result = session.execute(
            text("""
                SELECT 
                    COUNT(*) as total_count,
                    MIN(timestamp) as earliest,
                    MAX(timestamp) as latest,
                    COUNT(DISTINCT market_id) as unique_markets,
                    COUNT(DISTINCT outcome_id) as unique_outcomes
                FROM market_flow_metrics
            """)
        ).fetchone()
        
        if not result or result[0] == 0:
            return {
                "table_exists": True,
                "count": 0,
                "earliest": None,
                "latest": None,
                "days_span": 0,
                "unique_markets": 0,
                "unique_outcomes": 0,
                "interval_distribution": {},
            }
        
        total_count = result[0] or 0
        earliest = result[1]
        latest = result[2]
        unique_markets = result[3] or 0
        unique_outcomes = result[4] or 0
        
        days_span = (latest - earliest).days if (earliest and latest) else 0
        
        # Interval distribution (sample - limit to avoid timeout)
        interval_dist = {}
        try:
            interval_results = session.execute(
                text("""
                    SELECT interval_minutes, COUNT(*) as count
                    FROM market_flow_metrics
                    GROUP BY interval_minutes
                    LIMIT 10
                """)
            ).fetchall()
            interval_dist = {str(row[0]): row[1] for row in interval_results}
        except Exception as e:
            logger.warning(f"Could not get interval distribution: {e}")
        
        # Calculate expected vs actual records (for 5-minute intervals)
        expected_5min_records = 0
        if days_span > 0:
            # 288 5-minute intervals per day
            expected_5min_records = days_span * unique_markets * unique_outcomes * 288
        actual_5min_records = interval_dist.get("5", 0)
        completeness_pct = (actual_5min_records / expected_5min_records * 100) if expected_5min_records > 0 else 0
        
        return {
            "table_exists": True,
            "has_data": has_data,
            "earliest": earliest.isoformat() if earliest else None,
            "latest": latest.isoformat() if latest else None,
            "days_span": days_span,
            "unique_markets": unique_markets,
            "unique_outcomes": unique_outcomes,
            "interval_distribution": interval_dist,
        }
    except Exception as e:
        logger.error(f"Error analyzing flow metrics: {e}", exc_info=True)
        return {
            "table_exists": False,
            "error": str(e),
            "count": 0,
        }


def analyze_trader_performance(session: Session) -> Dict[str, Any]:
    """Analyze trader performance history data.
    
    Returns:
        Dictionary with trader performance statistics.
    """
    logger.info("Analyzing trader performance history...")
    
    table_name = "trader_performance_history"
    
    if not check_table_exists(session, table_name):
        return {
            "table_exists": False,
            "count": 0,
            "earliest": None,
            "latest": None,
            "days_span": 0,
            "unique_traders": 0,
            "daily_coverage": {},
        }
    
    try:
        # Check if data exists (fast)
        has_data = session.execute(
            text(f"SELECT EXISTS (SELECT 1 FROM {table_name} LIMIT 1)")
        ).scalar()
        
        if not has_data:
            return {
                "table_exists": True,
                "has_data": False,
                "count": 0,
                "earliest": None,
                "latest": None,
                "days_span": 0,
                "unique_traders": 0,
                "daily_coverage": {},
            }
        
        # Get date range (fast)
        date_range = session.execute(
            text(f"SELECT MIN(recorded_date), MAX(recorded_date) FROM {table_name}")
        ).fetchone()
        
        earliest = date_range[0] if date_range else None
        latest = date_range[1] if date_range else None
        days_span = (latest - earliest).days if (earliest and latest) else 0
        
        # Sample records to verify structure
        try:
            sample = session.execute(
                text(f"SELECT trader_address, win_rate, composite_score FROM {table_name} LIMIT 5")
            ).fetchall()
            has_sample = len(sample) > 0
            
            # Check metrics from sample
            metrics_complete = {}
            if sample:
                has_win_rate = any(row[1] is not None for row in sample if len(row) > 1)
                has_composite = any(row[2] is not None for row in sample if len(row) > 2)
                metrics_complete = {
                    "win_rate_present": has_win_rate,
                    "composite_present": has_composite,
                }
        except Exception as e:
            logger.warning(f"Could not sample trader performance: {e}")
            has_sample = False
            metrics_complete = {}
        
        # Sample daily coverage (last 10 days only)
        daily_coverage = {}
        try:
            coverage_results = session.execute(
                text(f"""
                    SELECT recorded_date, COUNT(*) as record_count
                    FROM {table_name}
                    GROUP BY recorded_date
                    ORDER BY recorded_date DESC
                    LIMIT 10
                """)
            ).fetchall()
            daily_coverage = {
                str(row[0]): row[1] for row in coverage_results
            }
        except Exception as e:
            logger.warning(f"Could not get daily coverage sample: {e}")
        
        unique_traders = "present" if has_sample else 0
        
        return {
            "table_exists": True,
            "has_data": has_data,
            "earliest": earliest.isoformat() if earliest else None,
            "latest": latest.isoformat() if latest else None,
            "days_span": days_span,
            "unique_traders": unique_traders,
            "daily_coverage": daily_coverage,
            "metrics_completeness": metrics_complete,
        }
    except Exception as e:
        logger.error(f"Error analyzing trader performance: {e}", exc_info=True)
        return {
            "table_exists": True,
            "error": str(e),
            "count": 0,
        }


def analyze_orderbook_data(session: Session) -> Dict[str, Any]:
    """Analyze orderbook snapshot data.
    
    Returns:
        Dictionary with orderbook statistics.
    """
    logger.info("Analyzing orderbook snapshot data...")
    
    from polytrader.data.storage.models import OrderbookSnapshotModel
    
    try:
        # Set timeout for large queries
        if session.bind.dialect.name == 'postgresql':
            session.execute(text("SET statement_timeout = '30s'"))
        
        # Use single efficient query
        result = session.execute(
            text("""
                SELECT 
                    COUNT(*) as total_count,
                    MIN(timestamp) as earliest,
                    MAX(timestamp) as latest,
                    COUNT(DISTINCT market_id) as unique_markets,
                    COUNT(DISTINCT outcome_id) as unique_outcomes
                FROM orderbook_snapshots
            """)
        ).fetchone()
        
        if not result or result[0] == 0:
            return {
                "table_exists": True,
                "count": 0,
                "earliest": None,
                "latest": None,
                "days_span": 0,
                "unique_markets": 0,
                "unique_outcomes": 0,
                "note": "Historical orderbooks may be limited - API doesn't provide historical data",
            }
        
        total_count = result[0] or 0
        earliest = result[1]
        latest = result[2]
        unique_markets = result[3] or 0
        unique_outcomes = result[4] or 0
        
        days_span = (latest - earliest).days if (earliest and latest) else 0
        
        return {
            "table_exists": True,
            "has_data": has_data,
            "earliest": earliest.isoformat() if earliest else None,
            "latest": latest.isoformat() if latest else None,
            "days_span": days_span,
            "unique_markets": unique_markets,
            "unique_outcomes": unique_outcomes,
            "note": "Historical orderbooks may be limited - API doesn't provide historical data",
        }
    except Exception as e:
        logger.error(f"Error analyzing orderbook data: {e}", exc_info=True)
        return {
            "table_exists": False,
            "error": str(e),
            "count": 0,
        }


def analyze_market_resolutions(session: Session) -> Dict[str, Any]:
    """Analyze resolved markets data.
    
    Returns:
        Dictionary with market resolution statistics.
    """
    logger.info("Analyzing market resolution data...")
    
    from polytrader.data.storage.models import MarketModel
    
    try:
        # Count resolved markets
        resolved_count = session.query(func.count(MarketModel.id)).filter(
            MarketModel.resolved_outcome_id.isnot(None)
        ).scalar() or 0
        
        # Get date range of resolutions
        earliest_resolution = session.query(func.min(MarketModel.resolution_date)).filter(
            MarketModel.resolution_date.isnot(None)
        ).scalar()
        latest_resolution = session.query(func.max(MarketModel.resolution_date)).filter(
            MarketModel.resolution_date.isnot(None)
        ).scalar()
        
        # Count total markets
        total_markets = session.query(func.count(MarketModel.id)).scalar() or 0
        
        # Count open markets
        open_markets = session.query(func.count(MarketModel.id)).filter(
            MarketModel.status == "open"
        ).scalar() or 0
        
        resolution_pct = (resolved_count / total_markets * 100) if total_markets > 0 else 0
        
        return {
            "total_markets": total_markets,
            "resolved_markets": resolved_count,
            "open_markets": open_markets,
            "resolution_pct": round(resolution_pct, 2),
            "earliest_resolution": earliest_resolution.isoformat() if earliest_resolution else None,
            "latest_resolution": latest_resolution.isoformat() if latest_resolution else None,
        }
    except Exception as e:
        logger.error(f"Error analyzing market resolutions: {e}", exc_info=True)
        return {
            "error": str(e),
            "total_markets": 0,
            "resolved_markets": 0,
        }


def calculate_coverage(all_data: Dict[str, Any]) -> Dict[str, Any]:
    """Calculate overall data coverage and completeness scores.
    
    Args:
        all_data: Dictionary with all data source analyses.
    
    Returns:
        Coverage metrics and scores.
    """
    logger.info("Calculating data coverage...")
    
    coverage = {
        "data_sources": {},
        "market_coverage": {},
        "time_coverage": {},
        "completeness_score": 0.0,
        "backtestable_markets": 0,
    }
    
    # Check each data source
    required_sources = {
        "ohlcv": all_data.get("ohlcv", {}),
        "whale_positions": all_data.get("whale_positions", {}),
        "flow_metrics": all_data.get("flow_metrics", {}),
        "trader_performance": all_data.get("trader_performance", {}),
        "orderbooks": all_data.get("orderbooks", {}),
        "resolutions": all_data.get("resolutions", {}),
    }
    
    source_scores = {}
    for source_name, source_data in required_sources.items():
        score = 0.0
        
        if source_name == "ohlcv":
            # Check if we have sufficient OHLCV data
            ohlcv_stats = source_data
            best_timeframe = None
            best_span = 0
            for tf, stats in ohlcv_stats.items():
                if stats.get("days_span", 0) > best_span:
                    best_span = stats["days_span"]
                    best_timeframe = tf
            
            if best_span >= 180:
                score = 1.0
            elif best_span >= 90:
                score = 0.7
            elif best_span >= 30:
                score = 0.4
            else:
                score = 0.1 if best_span > 0 else 0.0
            
            source_scores[source_name] = {
                "score": score,
                "days_span": best_span,
                "best_timeframe": best_timeframe,
            }
        
        elif source_name == "whale_positions":
            # Check whale data availability
            if not source_data.get("table_exists", False):
                score = 0.0
            elif source_data.get("count", 0) == 0:
                score = 0.0
            elif source_data.get("days_span", 0) >= 90:
                score = 1.0
            elif source_data.get("days_span", 0) >= 30:
                score = 0.6
            else:
                score = 0.3
            
            source_scores[source_name] = {
                "score": score,
                "days_span": source_data.get("days_span", 0),
                "unique_whales": source_data.get("unique_whales", 0),
            }
        
        elif source_name == "flow_metrics":
            # Check flow metrics availability
            if not source_data.get("table_exists", False):
                score = 0.0
            elif source_data.get("count", 0) == 0:
                score = 0.0
            elif source_data.get("days_span", 0) >= 90:
                score = 1.0
            elif source_data.get("days_span", 0) >= 30:
                score = 0.6
            else:
                score = 0.3
            
            source_scores[source_name] = {
                "score": score,
                "days_span": source_data.get("days_span", 0),
                "completeness_pct": source_data.get("completeness_pct", 0),
            }
        
        elif source_name == "trader_performance":
            # Check trader performance availability
            if not source_data.get("table_exists", False):
                score = 0.0
            elif source_data.get("count", 0) == 0:
                score = 0.0
            elif source_data.get("days_span", 0) >= 90:
                score = 1.0
            elif source_data.get("days_span", 0) >= 30:
                score = 0.6
            else:
                score = 0.3
            
            source_scores[source_name] = {
                "score": score,
                "days_span": source_data.get("days_span", 0),
                "unique_traders": source_data.get("unique_traders", 0),
            }
        
        elif source_name == "orderbooks":
            # Orderbooks are optional but helpful
            if not source_data.get("table_exists", False):
                score = 0.0
            elif source_data.get("count", 0) == 0:
                score = 0.0
            else:
                score = 0.5  # Partial credit since they're optional
        
        elif source_name == "resolutions":
            # Check if we have resolved markets for validation
            resolved = source_data.get("resolved_markets", 0)
            total = source_data.get("total_markets", 1)
            resolution_pct = (resolved / total * 100) if total > 0 else 0
            
            if resolution_pct >= 30:
                score = 1.0
            elif resolution_pct >= 10:
                score = 0.7
            elif resolution_pct >= 5:
                score = 0.4
            else:
                score = 0.1 if resolved > 0 else 0.0
            
            source_scores[source_name] = {
                "score": score,
                "resolved_markets": resolved,
                "resolution_pct": resolution_pct,
            }
    
    # Calculate overall completeness score (weighted average)
    weights = {
        "ohlcv": 0.30,  # Most important
        "whale_positions": 0.25,  # Critical for info flow
        "flow_metrics": 0.25,  # Critical for info flow
        "trader_performance": 0.15,  # Important for quality scoring
        "orderbooks": 0.05,  # Optional
        "resolutions": 0.10,  # For validation
    }
    
    overall_score = sum(
        source_scores.get(name, {}).get("score", 0.0) * weight
        for name, weight in weights.items()
    )
    
    coverage["data_sources"] = source_scores
    coverage["completeness_score"] = round(overall_score, 3)
    
    return coverage


def identify_gaps(all_data: Dict[str, Any], coverage: Dict[str, Any]) -> Dict[str, Any]:
    """Identify data gaps and prioritize them.
    
    Args:
        all_data: Dictionary with all data source analyses.
        coverage: Coverage metrics.
    
    Returns:
        Gap analysis with priorities.
    """
    logger.info("Identifying data gaps...")
    
    gaps = {
        "critical": [],
        "significant": [],
        "minor": [],
    }
    
    # Check OHLCV gaps
    ohlcv = all_data.get("ohlcv", {})
    best_span = 0
    for tf, stats in ohlcv.items():
        span = stats.get("days_span", 0)
        if span > best_span:
            best_span = span
    
    if best_span == 0:
        gaps["critical"].append({
            "source": "OHLCV",
            "issue": "No OHLCV data available",
            "impact": "Cannot backtest without price data",
            "recommendation": "Run backfill: python scripts/backfill_historical.py --all --days 180",
        })
    elif best_span < 90:
        gaps["significant"].append({
            "source": "OHLCV",
            "issue": f"Only {best_span} days of OHLCV data (need 90+ for reliable backtesting)",
            "impact": "Limited backtesting period",
            "recommendation": "Backfill more historical data",
        })
    elif best_span < 180:
        gaps["minor"].append({
            "source": "OHLCV",
            "issue": f"Only {best_span} days of data (180+ preferred for walk-forward)",
            "impact": "Limited walk-forward validation options",
        })
    
    # Check whale position gaps
    whale = all_data.get("whale_positions", {})
    if not whale.get("table_exists", False):
        gaps["critical"].append({
            "source": "Whale Positions",
            "issue": "whale_position_snapshots table does not exist",
            "impact": "Cannot run whale following strategies",
            "recommendation": "Run: python scripts/init_trader_tables.py",
        })
    elif not whale.get("has_data", False):
        gaps["critical"].append({
            "source": "Whale Positions",
            "issue": "No whale position snapshots in database",
            "impact": "Cannot run whale following strategies",
            "recommendation": "Run: python scripts/start_whale_tracking.py",
        })
    elif whale.get("days_span", 0) < 90:
        gaps["significant"].append({
            "source": "Whale Positions",
            "issue": f"Only {whale.get('days_span', 0)} days of whale data (need 90+)",
            "impact": "Limited historical whale tracking",
            "recommendation": "Continue collecting whale data",
        })
    
    # Check flow metrics gaps
    flow = all_data.get("flow_metrics", {})
    if not flow.get("table_exists", False):
        gaps["critical"].append({
            "source": "Flow Metrics",
            "issue": "market_flow_metrics table does not exist",
            "impact": "Cannot calculate flow imbalance factors",
            "recommendation": "Run: python scripts/init_trader_tables.py",
        })
    elif not flow.get("has_data", False):
        gaps["critical"].append({
            "source": "Flow Metrics",
            "issue": "No flow metrics in database",
            "impact": "Cannot run information flow strategies",
            "recommendation": "Run: python scripts/calculate_flow_metrics.py",
        })
    elif flow.get("days_span", 0) < 90:
        gaps["significant"].append({
            "source": "Flow Metrics",
            "issue": f"Only {flow.get('days_span', 0)} days of flow data (need 90+)",
            "impact": "Limited flow analysis",
        })
    
    # Check trader performance gaps
    trader_perf = all_data.get("trader_performance", {})
    if not trader_perf.get("table_exists", False):
        gaps["significant"].append({
            "source": "Trader Performance",
            "issue": "trader_performance_history table does not exist",
            "impact": "Cannot filter whales by quality",
            "recommendation": "Run: python scripts/init_trader_tables.py",
        })
    elif not trader_perf.get("has_data", False):
        gaps["significant"].append({
            "source": "Trader Performance",
            "issue": "No trader performance history",
            "impact": "Cannot score whale quality",
            "recommendation": "Run: python scripts/calculate_trader_performance.py",
        })
    elif trader_perf.get("days_span", 0) < 90:
        gaps["minor"].append({
            "source": "Trader Performance",
            "issue": f"Only {trader_perf.get('days_span', 0)} days of performance data",
            "impact": "Less reliable whale quality scores",
        })
    
    # Check orderbook gaps (optional)
    orderbooks = all_data.get("orderbooks", {})
    if not orderbooks.get("has_data", False):
        gaps["minor"].append({
            "source": "Orderbooks",
            "issue": "No historical orderbook snapshots",
            "impact": "Limited order flow analysis (expected - API doesn't provide historical orderbooks)",
            "recommendation": "Collect real-time orderbook data going forward",
        })
    
    # Check resolution gaps
    resolutions = all_data.get("resolutions", {})
    if resolutions.get("resolved_markets", 0) == 0:
        gaps["significant"].append({
            "source": "Market Resolutions",
            "issue": "No resolved markets for validation",
            "impact": "Cannot validate signal accuracy",
            "recommendation": "Wait for markets to resolve or use historical resolved markets",
        })
    elif resolutions.get("resolved_markets", 0) < 50:
        gaps["minor"].append({
            "source": "Market Resolutions",
            "issue": f"Only {resolutions.get('resolved_markets', 0)} resolved markets (50+ preferred)",
            "impact": "Limited validation sample size",
        })
    
    return gaps


def generate_report(all_data: Dict[str, Any], coverage: Dict[str, Any], gaps: Dict[str, Any]) -> str:
    """Generate comprehensive markdown report.
    
    Args:
        all_data: All data source analyses.
        coverage: Coverage metrics.
        gaps: Gap analysis.
    
    Returns:
        Markdown report string.
    """
    report = []
    report.append("# Information Flow Strategy Data Analysis Report")
    report.append("")
    report.append(f"**Generated**: {datetime.now(timezone.utc).isoformat()}")
    report.append("")
    
    # Executive Summary
    report.append("## Executive Summary")
    report.append("")
    completeness = coverage.get("completeness_score", 0.0)
    
    if completeness >= 0.8:
        status = "✅ **READY** - Sufficient data for backtesting"
    elif completeness >= 0.5:
        status = "⚠️ **PARTIAL** - Can proceed with limitations"
    else:
        status = "❌ **NOT READY** - Insufficient data, need to collect more"
    
    report.append(f"**Backtesting Readiness**: {status}")
    report.append(f"**Overall Completeness Score**: {completeness:.1%}")
    report.append("")
    
    critical_gaps = len(gaps.get("critical", []))
    significant_gaps = len(gaps.get("significant", []))
    
    if critical_gaps > 0:
        report.append(f"⚠️ **{critical_gaps} critical gap(s)** - Must fix before backtesting")
    if significant_gaps > 0:
        report.append(f"⚠️ **{significant_gaps} significant gap(s)** - Will reduce backtesting quality")
    report.append("")
    
    # Data Availability by Source
    report.append("## Data Availability by Source")
    report.append("")
    
    # OHLCV
    report.append("### 1. OHLCV Price Data")
    ohlcv = all_data.get("ohlcv", {})
    best_tf = None
    best_span = 0
    for tf, stats in ohlcv.items():
        span = stats.get("days_span", 0)
        if span > best_span:
            best_span = span
            best_tf = tf
    
    if best_span > 0:
        report.append(f"- **Status**: ✅ Available")
        report.append(f"- **Best Timeframe**: {best_tf}")
        report.append(f"- **Date Range**: {best_span} days")
        report.append(f"- **Markets with Data**: {ohlcv.get(best_tf, {}).get('unique_markets', 0)}")
    else:
        report.append("- **Status**: ❌ No data")
    report.append("")
    
    # Whale Positions
    report.append("### 2. Whale Position Snapshots")
    whale = all_data.get("whale_positions", {})
    if whale.get("table_exists", False):
        if whale.get("has_data", False):
            report.append("- **Status**: ✅ Available")
            report.append(f"- **Date Range**: {whale.get('days_span', 0)} days")
            report.append(f"- **Unique Whales**: {whale.get('unique_whales', 'present' if whale.get('unique_whales') == 'present' else 'unknown')}")
            report.append(f"- **Unique Markets**: {whale.get('unique_markets', 'present' if whale.get('unique_markets') == 'present' else 'unknown')}")
        else:
            report.append("- **Status**: ❌ Table exists but empty")
    else:
        report.append("- **Status**: ❌ Table does not exist")
    report.append("")
    
    # Flow Metrics
    report.append("### 3. Market Flow Metrics")
    flow = all_data.get("flow_metrics", {})
    if flow.get("table_exists", False):
        if flow.get("has_data", False):
            report.append("- **Status**: ✅ Available")
            report.append(f"- **Date Range**: {flow.get('days_span', 0)} days")
            report.append(f"- **Unique Markets**: {flow.get('unique_markets', 'present' if flow.get('unique_markets') == 'present' else 'unknown')}")
        else:
            report.append("- **Status**: ❌ Table exists but empty")
    else:
        report.append("- **Status**: ❌ Table does not exist")
    report.append("")
    
    # Trader Performance
    report.append("### 4. Trader Performance History")
    trader_perf = all_data.get("trader_performance", {})
    if trader_perf.get("table_exists", False):
        if trader_perf.get("has_data", False):
            report.append("- **Status**: ✅ Available")
            report.append(f"- **Date Range**: {trader_perf.get('days_span', 0)} days")
            report.append(f"- **Unique Traders**: {trader_perf.get('unique_traders', 'present' if trader_perf.get('unique_traders') == 'present' else 'unknown')}")
        else:
            report.append("- **Status**: ❌ Table exists but empty")
    else:
        report.append("- **Status**: ❌ Table does not exist")
    report.append("")
    
    # Orderbooks
    report.append("### 5. Orderbook Snapshots")
    orderbooks = all_data.get("orderbooks", {})
    if orderbooks.get("has_data", False):
        report.append("- **Status**: ⚠️ Limited (data present)")
        report.append(f"- **Note**: {orderbooks.get('note', 'Historical orderbooks may be limited')}")
    else:
        report.append("- **Status**: ❌ No data (expected - API doesn't provide historical orderbooks)")
    report.append("")
    
    # Market Resolutions
    report.append("### 6. Market Resolutions")
    resolutions = all_data.get("resolutions", {})
    report.append(f"- **Total Markets**: {resolutions.get('total_markets', 0)}")
    report.append(f"- **Resolved Markets**: {resolutions.get('resolved_markets', 0)} ({resolutions.get('resolution_pct', 0):.1f}%)")
    report.append("")
    
    # Gap Analysis
    report.append("## Gap Analysis")
    report.append("")
    
    if gaps.get("critical"):
        report.append("### Critical Gaps (Blockers)")
        for i, gap in enumerate(gaps["critical"], 1):
            report.append(f"{i}. **{gap['source']}**: {gap['issue']}")
            report.append(f"   - Impact: {gap['impact']}")
            report.append(f"   - Recommendation: {gap['recommendation']}")
        report.append("")
    
    if gaps.get("significant"):
        report.append("### Significant Gaps (Quality Issues)")
        for i, gap in enumerate(gaps["significant"], 1):
            report.append(f"{i}. **{gap['source']}**: {gap['issue']}")
            report.append(f"   - Impact: {gap['impact']}")
            if "recommendation" in gap:
                report.append(f"   - Recommendation: {gap['recommendation']}")
        report.append("")
    
    if gaps.get("minor"):
        report.append("### Minor Gaps (Workarounds Available)")
        for i, gap in enumerate(gaps["minor"], 1):
            report.append(f"{i}. **{gap['source']}**: {gap['issue']}")
            report.append(f"   - Impact: {gap['impact']}")
            if "recommendation" in gap:
                report.append(f"   - Recommendation: {gap['recommendation']}")
        report.append("")
    
    # Backtesting Readiness Assessment
    report.append("## Backtesting Readiness Assessment")
    report.append("")
    
    can_baseline = completeness >= 0.5 and not gaps.get("critical")
    can_whale_analysis = whale.get("has_data", False) and trader_perf.get("has_data", False)
    can_cascade = flow.get("has_data", False)
    can_orderflow = flow.get("has_data", False)
    
    report.append(f"- **Baseline Performance Assessment**: {'✅ Yes' if can_baseline else '❌ No'}")
    report.append(f"- **Whale Signal Quality Analysis**: {'✅ Yes' if can_whale_analysis else '❌ No'}")
    report.append(f"- **Cascade Detection Validation**: {'✅ Yes' if can_cascade else '❌ No'}")
    report.append(f"- **Order Flow Analysis**: {'✅ Yes' if can_orderflow else '❌ No'}")
    report.append("")
    
    # Recommendations
    report.append("## Recommendations")
    report.append("")
    
    if critical_gaps > 0:
        report.append("### Immediate Actions Required")
        report.append("")
        report.append("**Cannot proceed with backtesting until critical gaps are resolved:**")
        for gap in gaps["critical"]:
            report.append(f"- {gap['recommendation']}")
        report.append("")
    
    if completeness >= 0.8:
        report.append("### ✅ Proceed with Backtesting")
        report.append("")
        report.append("Data is sufficient for comprehensive backtesting. Proceed with:")
        report.append("1. Baseline performance assessment")
        report.append("2. Whale signal quality analysis")
        report.append("3. Cascade detection validation")
        report.append("4. Order flow analysis")
    elif completeness >= 0.5:
        report.append("### ⚠️ Proceed with Limitations")
        report.append("")
        report.append("Can proceed with backtesting but note limitations:")
        report.append("- Some analyses may have reduced sample sizes")
        report.append("- Results may be less reliable")
        report.append("- Consider collecting more data for better validation")
    else:
        report.append("### ❌ Collect Data First")
        report.append("")
        report.append("Insufficient data for reliable backtesting. Priority actions:")
        for gap in gaps["critical"]:
            report.append(f"- {gap['recommendation']}")
    
    report.append("")
    report.append("---")
    report.append("")
    report.append("*Report generated by analyze_information_flow_data.py*")
    
    return "\n".join(report)


def main() -> None:
    """Main entry point."""
    logger.info("Starting Information Flow data analysis (using simple breadth-only approach)...")
    logger.info("Note: Using breadth-only analysis (table existence + samples) to avoid expensive COUNT queries")
    
    database = get_database()
    
    all_data = {}
    
    # Use separate sessions for each analysis to avoid transaction issues
    logger.info("Analyzing data sources (breadth only - no expensive queries)...")
    
    with database.session() as session:
        all_data["ohlcv"] = analyze_ohlcv_data_quick(session)
    
    with database.session() as session:
        all_data["whale_positions"] = analyze_whale_data(session)
    
    with database.session() as session:
        all_data["flow_metrics"] = analyze_flow_metrics(session)
    
    with database.session() as session:
        all_data["trader_performance"] = analyze_trader_performance(session)
    
    with database.session() as session:
        all_data["orderbooks"] = analyze_orderbook_data(session)
    
    with database.session() as session:
        all_data["resolutions"] = analyze_market_resolutions(session)
    
    # Calculate coverage
    logger.info("Calculating coverage...")
    coverage = calculate_coverage(all_data)
    
    # Identify gaps
    logger.info("Identifying gaps...")
    gaps = identify_gaps(all_data, coverage)
    
    # Generate report
    logger.info("Generating report...")
    report = generate_report(all_data, coverage, gaps)
    
    # Print summary to console
    print("\n" + "=" * 80)
    print("INFORMATION FLOW DATA ANALYSIS SUMMARY")
    print("=" * 80)
    print(f"\nOverall Completeness Score: {coverage['completeness_score']:.1%}")
    print(f"Critical Gaps: {len(gaps.get('critical', []))}")
    print(f"Significant Gaps: {len(gaps.get('significant', []))}")
    print(f"Minor Gaps: {len(gaps.get('minor', []))}")
    print("\n" + "=" * 80)
    
    # Save report
    report_path = Path(__file__).parent.parent / "INFORMATION_FLOW_DATA_ANALYSIS_REPORT.md"
    with open(report_path, "w") as f:
        f.write(report)
    
    logger.info(f"Report saved to: {report_path}")
    print(f"\n✅ Full report saved to: {report_path}")
    
    # Save JSON summary
    json_path = Path(__file__).parent.parent / "INFORMATION_FLOW_DATA_ANALYSIS.json"
    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "completeness_score": coverage["completeness_score"],
        "data_sources": all_data,
        "coverage": coverage,
        "gaps": gaps,
    }
    with open(json_path, "w") as f:
        json.dump(summary, f, indent=2, default=str)
    
    logger.info(f"JSON summary saved to: {json_path}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        logger.error("Analysis failed", error=str(e), exc_info=True)
        print(f"\n❌ Error: {e}")
        sys.exit(1)
