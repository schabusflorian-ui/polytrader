#!/usr/bin/env python3
"""
Analyze data requirements for Market Efficiency Strategy Agent.

This script comprehensively analyzes the database to assess readiness
for all 8 backtesting tasks required by the Market Efficiency Strategy Agent:
1. Market Efficiency Assessment
2. Temporal Pattern Analysis
3. Time Decay (Theta) Analysis
4. Optimal Entry Timing
5. Optimal Exit Timing
6. New Market Inefficiency
7. Liquidity Timing
8. Market Efficiency Regime Analysis
"""

from __future__ import annotations

import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import os
# Get database URL from settings if not in environment
if "DATABASE_URL" not in os.environ:
    from polytrader.core.config import get_settings
    settings = get_settings()
    os.environ["DATABASE_URL"] = settings.database_url

import yaml
from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.types import Timeframe
from polytrader.data.storage import get_database
from polytrader.data.storage.models import (
    MarketModel,
    OHLCVBarModel,
    OutcomeModel,
    OrderbookSnapshotModel,
)
from sqlalchemy import and_, func, or_

setup_logging()
logger = get_logger(__name__)


def analyze_market_efficiency_data(database=None) -> dict:
    """Comprehensive data analysis for Market Efficiency Strategy Agent.
    
    Args:
        database: Database instance (will create if None).
    
    Returns:
        Dictionary with analysis results for all 8 backtesting tasks.
    """
    if database is None:
        # Try to get database, with fallback for SQLite without aiosqlite
        try:
            database = get_database()
        except (ModuleNotFoundError, ImportError) as e:
            if "aiosqlite" in str(e) or "aiosqlite" in str(e).lower():
                # Create sync-only database connection
                from sqlalchemy import create_engine
                from sqlalchemy.orm import sessionmaker
                from polytrader.core.config import get_settings
                from polytrader.data.storage.models import Base
                
                settings = get_settings()
                db_url = settings.database_url
                
                sync_engine = create_engine(
                    db_url,
                    connect_args={"check_same_thread": False} if "sqlite" in db_url else {},
                    echo=False,
                )
                SessionLocal = sessionmaker(bind=sync_engine)
                
                class SyncOnlyDatabase:
                    def __init__(self, session_factory, engine):
                        self.SessionLocal = session_factory
                        self.engine = engine
                    
                    def session(self):
                        return self.SessionLocal()
                    
                    def create_tables(self):
                        Base.metadata.create_all(bind=self.engine)
                
                database = SyncOnlyDatabase(SessionLocal, sync_engine)
            else:
                raise
    
    results = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "market_efficiency_assessment": {},
        "temporal_patterns": {},
        "time_decay": {},
        "entry_timing": {},
        "exit_timing": {},
        "new_markets": {},
        "liquidity_timing": {},
        "regime_analysis": {},
        "data_quality": {},
        "gaps": [],
        "recommendations": [],
    }
    
    with database.session() as session:
        # Basic market counts
        total_markets = session.query(func.count(MarketModel.id)).scalar()
        
        if total_markets == 0:
            results["gaps"].append({
                "priority": "CRITICAL",
                "task": "All",
                "issue": "No markets in database",
                "impact": "Cannot perform any backtesting tasks",
            })
            results["recommendations"].append(
                "Run: python scripts/discover_and_backfill_current.py --target-markets 200"
            )
            return results
        
        # ============================================================
        # 1. MARKET EFFICIENCY ASSESSMENT
        # ============================================================
        logger.info("analyzing_market_efficiency_requirements")
        
        # Check OHLCV coverage
        ohlcv_stats = session.query(
            OHLCVBarModel.timeframe,
            func.count(OHLCVBarModel.id).label("count"),
            func.count(func.distinct(OHLCVBarModel.market_id)).label("markets"),
            func.min(OHLCVBarModel.timestamp).label("earliest"),
            func.max(OHLCVBarModel.timestamp).label("latest"),
        ).group_by(OHLCVBarModel.timeframe).all()
        
        results["market_efficiency_assessment"]["ohlcv_by_timeframe"] = {}
        total_bars = 0
        markets_with_bars = set()
        
        for row in ohlcv_stats:
            timeframe = row.timeframe
            count = row.count or 0
            markets = row.markets or 0
            earliest = row.earliest
            latest = row.latest
            
            days_span = 0
            if earliest and latest:
                days_span = (latest - earliest).days
            
            results["market_efficiency_assessment"]["ohlcv_by_timeframe"][timeframe] = {
                "total_bars": count,
                "markets_with_data": markets,
                "earliest": earliest.isoformat() if earliest else None,
                "latest": latest.isoformat() if latest else None,
                "days_span": days_span,
            }
            
            total_bars += count
            
            # Get markets with this timeframe
            if count > 0:
                market_ids = session.query(func.distinct(OHLCVBarModel.market_id)).filter(
                    OHLCVBarModel.timeframe == timeframe
                ).all()
                markets_with_bars.update([m[0] for m in market_ids])
        
        results["market_efficiency_assessment"]["total_bars"] = total_bars
        results["market_efficiency_assessment"]["markets_with_ohlcv"] = len(markets_with_bars)
        
        # Check for markets with sufficient bars (50+ for efficiency tests)
        markets_with_sufficient_bars = 0
        if markets_with_bars:
            for market_id in list(markets_with_bars)[:100]:  # Sample first 100
                bar_count = session.query(func.count(OHLCVBarModel.id)).filter(
                    OHLCVBarModel.market_id == market_id
                ).scalar()
                if bar_count >= 50:
                    markets_with_sufficient_bars += 1
        
        results["market_efficiency_assessment"]["markets_with_sufficient_bars"] = markets_with_sufficient_bars
        
        # Check timeframes available
        available_timeframes = list(results["market_efficiency_assessment"]["ohlcv_by_timeframe"].keys())
        required_timeframes = ["1h", "4h", "1d"]
        missing_timeframes = [tf for tf in required_timeframes if tf not in available_timeframes]
        
        results["market_efficiency_assessment"]["available_timeframes"] = available_timeframes
        results["market_efficiency_assessment"]["missing_timeframes"] = missing_timeframes
        
        # Check time span
        max_span = 0
        if results["market_efficiency_assessment"]["ohlcv_by_timeframe"]:
            max_span = max(
                (stats.get("days_span", 0) for stats in results["market_efficiency_assessment"]["ohlcv_by_timeframe"].values()),
                default=0
            )
        
        results["market_efficiency_assessment"]["max_time_span_days"] = max_span
        
        # Gap analysis for efficiency assessment
        if total_bars == 0:
            results["gaps"].append({
                "priority": "CRITICAL",
                "task": "Market Efficiency Assessment",
                "issue": "No OHLCV bars in database",
                "impact": "Cannot run serial correlation, runs test, variance ratio test",
            })
        elif markets_with_sufficient_bars < 20:
            results["gaps"].append({
                "priority": "HIGH",
                "task": "Market Efficiency Assessment",
                "issue": f"Only {markets_with_sufficient_bars} markets with 50+ bars (need 20+)",
                "impact": "Limited statistical power for efficiency tests",
            })
        
        if max_span < 90:
            results["gaps"].append({
                "priority": "HIGH",
                "task": "Market Efficiency Assessment",
                "issue": f"Only {max_span} days of data (need 90+ days)",
                "impact": "Insufficient time span for robust efficiency tests",
            })
        
        if missing_timeframes:
            results["gaps"].append({
                "priority": "MEDIUM",
                "task": "Market Efficiency Assessment",
                "issue": f"Missing timeframes: {', '.join(missing_timeframes)}",
                "impact": "Cannot perform multi-timeframe analysis",
            })
        
        # ============================================================
        # 2. TEMPORAL PATTERN ANALYSIS
        # ============================================================
        logger.info("analyzing_temporal_pattern_requirements")
        
        # Check timestamp quality
        bars_with_timestamps = session.query(func.count(OHLCVBarModel.id)).filter(
            OHLCVBarModel.timestamp.isnot(None)
        ).scalar()
        
        # Check market date fields
        markets_with_end_date = session.query(func.count(MarketModel.id)).filter(
            MarketModel.end_date.isnot(None)
        ).scalar()
        
        markets_with_resolution_date = session.query(func.count(MarketModel.id)).filter(
            MarketModel.resolution_date.isnot(None)
        ).scalar()
        
        # Check markets with sufficient history (30+ days)
        markets_with_history = 0
        if bars_with_timestamps > 0:
            # Sample markets to check history
            sample_markets = session.query(MarketModel.id).limit(100).all()
            for (market_id,) in sample_markets:
                earliest_bar = session.query(func.min(OHLCVBarModel.timestamp)).filter(
                    OHLCVBarModel.market_id == market_id
                ).scalar()
                latest_bar = session.query(func.max(OHLCVBarModel.timestamp)).filter(
                    OHLCVBarModel.market_id == market_id
                ).scalar()
                
                if earliest_bar and latest_bar:
                    days_history = (latest_bar - earliest_bar).days
                    if days_history >= 30:
                        markets_with_history += 1
        
        results["temporal_patterns"]["bars_with_timestamps"] = bars_with_timestamps
        results["temporal_patterns"]["markets_with_end_date"] = markets_with_end_date
        results["temporal_patterns"]["markets_with_resolution_date"] = markets_with_resolution_date
        results["temporal_patterns"]["markets_with_30plus_days_history"] = markets_with_history
        results["temporal_patterns"]["end_date_coverage_pct"] = (
            (markets_with_end_date / total_markets * 100) if total_markets > 0 else 0
        )
        
        # Gap analysis for temporal patterns
        if markets_with_end_date < total_markets * 0.5:
            results["gaps"].append({
                "priority": "HIGH",
                "task": "Temporal Pattern Analysis",
                "issue": f"Only {markets_with_end_date}/{total_markets} markets have end_date ({markets_with_end_date/total_markets*100:.1f}%)",
                "impact": "Cannot analyze resolution timing effects",
            })
        
        if markets_with_history < 20:
            results["gaps"].append({
                "priority": "MEDIUM",
                "task": "Temporal Pattern Analysis",
                "issue": f"Only {markets_with_history} markets with 30+ days history (need 20+)",
                "impact": "Limited sample size for temporal pattern detection",
            })
        
        # ============================================================
        # 3. TIME DECAY (THETA) ANALYSIS
        # ============================================================
        logger.info("analyzing_time_decay_requirements")
        
        # Markets with end_date and OHLCV data
        markets_with_end_and_data = session.query(func.count(func.distinct(MarketModel.id))).join(
            OHLCVBarModel, MarketModel.id == OHLCVBarModel.market_id
        ).filter(
            MarketModel.end_date.isnot(None)
        ).scalar()
        
        # Markets approaching resolution (within 7 days)
        now = datetime.now(timezone.utc)
        markets_approaching_resolution = session.query(func.count(MarketModel.id)).filter(
            and_(
                MarketModel.end_date.isnot(None),
                MarketModel.end_date >= now,
                MarketModel.end_date <= now + timedelta(days=7)
            )
        ).scalar()
        
        # Resolved markets with outcome data
        resolved_markets = session.query(func.count(MarketModel.id)).filter(
            MarketModel.resolved_outcome_id.isnot(None)
        ).scalar()
        
        # Check for price data in final 7 days before resolution
        markets_with_final_week_data = 0
        if resolved_markets > 0:
            resolved_market_ids = session.query(MarketModel.id).filter(
                and_(
                    MarketModel.resolved_outcome_id.isnot(None),
                    MarketModel.end_date.isnot(None)
                )
            ).limit(50).all()
            
            for (market_id,) in resolved_market_ids:
                market = session.query(MarketModel).filter(MarketModel.id == market_id).first()
                if market and market.end_date:
                    final_week_start = market.end_date - timedelta(days=7)
                    bars_in_final_week = session.query(func.count(OHLCVBarModel.id)).filter(
                        and_(
                            OHLCVBarModel.market_id == market_id,
                            OHLCVBarModel.timestamp >= final_week_start,
                            OHLCVBarModel.timestamp <= market.end_date
                        )
                    ).scalar()
                    if bars_in_final_week > 0:
                        markets_with_final_week_data += 1
        
        results["time_decay"]["markets_with_end_date_and_data"] = markets_with_end_and_data
        results["time_decay"]["markets_approaching_resolution"] = markets_approaching_resolution
        results["time_decay"]["resolved_markets"] = resolved_markets
        results["time_decay"]["markets_with_final_week_data"] = markets_with_final_week_data
        
        # Gap analysis for time decay
        if markets_with_end_and_data < 50:
            results["gaps"].append({
                "priority": "HIGH",
                "task": "Time Decay Analysis",
                "issue": f"Only {markets_with_end_and_data} markets with end_date and OHLCV data (need 50+)",
                "impact": "Cannot analyze theta decay patterns",
            })
        
        if resolved_markets < 20:
            results["gaps"].append({
                "priority": "MEDIUM",
                "task": "Time Decay Analysis",
                "issue": f"Only {resolved_markets} resolved markets (need 20+ for validation)",
                "impact": "Limited validation of resolution convergence patterns",
            })
        
        # ============================================================
        # 4. OPTIMAL ENTRY TIMING
        # ============================================================
        logger.info("analyzing_entry_timing_requirements")
        
        # Check for historical signals (if signals table exists)
        signals_count = 0
        try:
            from polytrader.data.storage.models import SignalModel
            signals_count = session.query(func.count(SignalModel.id)).scalar()
        except Exception:
            pass  # Signals table may not exist
        
        # Check for trade execution records (if trades table exists)
        trades_count = 0
        try:
            from polytrader.data.storage.models import TradeModel
            trades_count = session.query(func.count(TradeModel.id)).scalar()
        except Exception:
            pass  # Trades table may not exist
        
        # Check OHLCV bars with volume data
        bars_with_volume = session.query(func.count(OHLCVBarModel.id)).filter(
            OHLCVBarModel.volume > 0
        ).scalar()
        
        # Check orderbook snapshots
        orderbook_snapshots = session.query(func.count(OrderbookSnapshotModel.id)).scalar()
        
        results["entry_timing"]["historical_signals"] = signals_count
        results["entry_timing"]["historical_trades"] = trades_count
        results["entry_timing"]["ohlcv_bars_with_volume"] = bars_with_volume
        results["entry_timing"]["orderbook_snapshots"] = orderbook_snapshots
        results["entry_timing"]["volume_coverage_pct"] = (
            (bars_with_volume / total_bars * 100) if total_bars > 0 else 0
        )
        
        # Gap analysis for entry timing
        if signals_count == 0 and trades_count == 0:
            results["gaps"].append({
                "priority": "MEDIUM",
                "task": "Optimal Entry Timing",
                "issue": "No historical signals or trades in database",
                "impact": "Cannot analyze signal-to-entry delay or execution quality",
                "note": "This is expected for new deployments - can still analyze time-of-day patterns from OHLCV",
            })
        
        if bars_with_volume < total_bars * 0.5:
            results["gaps"].append({
                "priority": "MEDIUM",
                "task": "Optimal Entry Timing",
                "issue": f"Only {bars_with_volume}/{total_bars} bars have volume data ({bars_with_volume/total_bars*100:.1f}%)",
                "impact": "Cannot analyze liquidity timing patterns",
            })
        
        # ============================================================
        # 5. OPTIMAL EXIT TIMING
        # ============================================================
        logger.info("analyzing_exit_timing_requirements")
        
        # Check for trade outcomes and P&L data
        trades_with_outcomes = 0
        if trades_count > 0:
            try:
                from polytrader.data.storage.models import TradeModel
                trades_with_outcomes = session.query(func.count(TradeModel.id)).filter(
                    TradeModel.pnl.isnot(None)
                ).scalar()
            except Exception:
                pass
        
        results["exit_timing"]["historical_trades"] = trades_count
        results["exit_timing"]["trades_with_pnl"] = trades_with_outcomes
        results["exit_timing"]["resolved_markets"] = resolved_markets
        
        # Gap analysis for exit timing
        if trades_count == 0:
            results["gaps"].append({
                "priority": "MEDIUM",
                "task": "Optimal Exit Timing",
                "issue": "No historical trades in database",
                "impact": "Cannot analyze holding period performance or target exit rates",
                "note": "This is expected for new deployments - can still analyze time-based exits from market end_date",
            })
        
        # ============================================================
        # 6. NEW MARKET INEFFICIENCY
        # ============================================================
        logger.info("analyzing_new_market_requirements")
        
        # Markets with created_at timestamps
        markets_with_created_at = session.query(func.count(MarketModel.id)).filter(
            MarketModel.created_at.isnot(None)
        ).scalar()
        
        # Markets with OHLCV data in first 7 days
        markets_with_early_data = 0
        if markets_with_created_at > 0:
            sample_markets = session.query(MarketModel.id, MarketModel.created_at).filter(
                MarketModel.created_at.isnot(None)
            ).limit(100).all()
            
            for market_id, created_at in sample_markets:
                if created_at:
                    first_week_end = created_at + timedelta(days=7)
                    bars_in_first_week = session.query(func.count(OHLCVBarModel.id)).filter(
                        and_(
                            OHLCVBarModel.market_id == market_id,
                            OHLCVBarModel.timestamp >= created_at,
                            OHLCVBarModel.timestamp <= first_week_end
                        )
                    ).scalar()
                    if bars_in_first_week > 0:
                        markets_with_early_data += 1
        
        # Market age distribution
        new_markets_24h = session.query(func.count(MarketModel.id)).filter(
            and_(
                MarketModel.created_at.isnot(None),
                MarketModel.created_at >= now - timedelta(days=1)
            )
        ).scalar()
        
        new_markets_7d = session.query(func.count(MarketModel.id)).filter(
            and_(
                MarketModel.created_at.isnot(None),
                MarketModel.created_at >= now - timedelta(days=7)
            )
        ).scalar()
        
        results["new_markets"]["markets_with_created_at"] = markets_with_created_at
        results["new_markets"]["markets_with_early_data"] = markets_with_early_data
        results["new_markets"]["new_markets_24h"] = new_markets_24h
        results["new_markets"]["new_markets_7d"] = new_markets_7d
        results["new_markets"]["created_at_coverage_pct"] = (
            (markets_with_created_at / total_markets * 100) if total_markets > 0 else 0
        )
        
        # Gap analysis for new markets
        if markets_with_created_at < total_markets * 0.5:
            results["gaps"].append({
                "priority": "MEDIUM",
                "task": "New Market Inefficiency",
                "issue": f"Only {markets_with_created_at}/{total_markets} markets have created_at ({markets_with_created_at/total_markets*100:.1f}%)",
                "impact": "Cannot analyze market age effects",
            })
        
        if markets_with_early_data < 20:
            results["gaps"].append({
                "priority": "LOW",
                "task": "New Market Inefficiency",
                "issue": f"Only {markets_with_early_data} markets with data in first 7 days (need 20+)",
                "impact": "Limited sample for new market inefficiency analysis",
            })
        
        # ============================================================
        # 7. LIQUIDITY TIMING
        # ============================================================
        logger.info("analyzing_liquidity_timing_requirements")
        
        # Volume distribution check
        total_volume = session.query(func.sum(OHLCVBarModel.volume)).scalar() or Decimal(0)
        avg_volume_per_bar = float(total_volume / total_bars) if total_bars > 0 else 0
        
        # Check for volume patterns by time-of-day (sample)
        bars_by_hour = defaultdict(int)
        if bars_with_volume > 0:
            sample_bars = session.query(
                func.extract("hour", OHLCVBarModel.timestamp).label("hour"),
                func.sum(OHLCVBarModel.volume).label("volume")
            ).filter(
                OHLCVBarModel.volume > 0
            ).group_by("hour").limit(24).all()
            
            for row in sample_bars:
                bars_by_hour[int(row.hour)] = float(row.volume or 0)
        
        results["liquidity_timing"]["total_volume"] = float(total_volume)
        results["liquidity_timing"]["avg_volume_per_bar"] = avg_volume_per_bar
        results["liquidity_timing"]["bars_with_volume"] = bars_with_volume
        results["liquidity_timing"]["orderbook_snapshots"] = orderbook_snapshots
        results["liquidity_timing"]["volume_by_hour_sample"] = dict(bars_by_hour)
        
        # Gap analysis for liquidity timing
        if bars_with_volume < total_bars * 0.3:
            results["gaps"].append({
                "priority": "MEDIUM",
                "task": "Liquidity Timing",
                "issue": f"Only {bars_with_volume}/{total_bars} bars have volume ({bars_with_volume/total_bars*100:.1f}%)",
                "impact": "Cannot analyze liquidity patterns by time-of-day",
            })
        
        # ============================================================
        # 8. MARKET EFFICIENCY REGIME ANALYSIS
        # ============================================================
        logger.info("analyzing_regime_analysis_requirements")
        
        # Long time spans (180+ days)
        long_span_markets = 0
        if markets_with_bars:
            for market_id in list(markets_with_bars)[:100]:  # Sample
                earliest = session.query(func.min(OHLCVBarModel.timestamp)).filter(
                    OHLCVBarModel.market_id == market_id
                ).scalar()
                latest = session.query(func.max(OHLCVBarModel.timestamp)).filter(
                    OHLCVBarModel.market_id == market_id
                ).scalar()
                
                if earliest and latest:
                    days_span = (latest - earliest).days
                    if days_span >= 180:
                        long_span_markets += 1
        
        results["regime_analysis"]["max_time_span_days"] = max_span
        results["regime_analysis"]["markets_with_180plus_days"] = long_span_markets
        results["regime_analysis"]["total_markets_for_comparison"] = len(markets_with_bars)
        
        # Gap analysis for regime analysis
        if max_span < 180:
            results["gaps"].append({
                "priority": "MEDIUM",
                "task": "Market Efficiency Regime Analysis",
                "issue": f"Maximum time span is {max_span} days (ideal: 180+ days)",
                "impact": "Limited ability to detect regime transitions and long-term patterns",
            })
        
        if long_span_markets < 10:
            results["gaps"].append({
                "priority": "LOW",
                "task": "Market Efficiency Regime Analysis",
                "issue": f"Only {long_span_markets} markets with 180+ days of data (ideal: 10+)",
                "impact": "Limited sample for regime analysis",
            })
        
        # ============================================================
        # DATA QUALITY VALIDATION
        # ============================================================
        logger.info("validating_data_quality")
        
        # Check price validity (0-1 range)
        invalid_prices = session.query(func.count(OHLCVBarModel.id)).filter(
            or_(
                OHLCVBarModel.close < 0,
                OHLCVBarModel.close > 1,
                OHLCVBarModel.open < 0,
                OHLCVBarModel.open > 1,
            )
        ).scalar()
        
        # Check for missing timestamps
        bars_without_timestamps = session.query(func.count(OHLCVBarModel.id)).filter(
            OHLCVBarModel.timestamp.is_(None)
        ).scalar()
        
        # Check market category diversity
        categories = session.query(
            MarketModel.category,
            func.count(MarketModel.id)
        ).group_by(MarketModel.category).all()
        
        results["data_quality"]["invalid_prices"] = invalid_prices
        results["data_quality"]["bars_without_timestamps"] = bars_without_timestamps
        results["data_quality"]["categories"] = {cat: count for cat, count in categories if cat}
        results["data_quality"]["category_count"] = len([c for c in categories if c[0]])
        
        # Gap analysis for data quality
        if invalid_prices > 0:
            results["gaps"].append({
                "priority": "CRITICAL",
                "task": "Data Quality",
                "issue": f"{invalid_prices} bars with invalid prices (outside 0-1 range)",
                "impact": "Data corruption - prices must be between 0 and 1",
            })
        
        if bars_without_timestamps > 0:
            results["gaps"].append({
                "priority": "CRITICAL",
                "task": "Data Quality",
                "issue": f"{bars_without_timestamps} bars without timestamps",
                "impact": "Cannot perform temporal analysis",
            })
        
        # ============================================================
        # GENERATE RECOMMENDATIONS
        # ============================================================
        logger.info("generating_recommendations")
        
        # Prioritize gaps
        critical_gaps = [g for g in results["gaps"] if g["priority"] == "CRITICAL"]
        high_gaps = [g for g in results["gaps"] if g["priority"] == "HIGH"]
        medium_gaps = [g for g in results["gaps"] if g["priority"] == "MEDIUM"]
        low_gaps = [g for g in results["gaps"] if g["priority"] == "LOW"]
        
        if critical_gaps:
            results["recommendations"].append("🔴 CRITICAL ISSUES FOUND - Must fix before backtesting")
            for gap in critical_gaps:
                results["recommendations"].append(f"  - {gap['issue']}")
        
        if high_gaps:
            results["recommendations"].append("\n🟠 HIGH PRIORITY GAPS - Should fix for robust backtesting")
            for gap in high_gaps:
                results["recommendations"].append(f"  - {gap['task']}: {gap['issue']}")
        
        # Data collection recommendations
        if total_bars == 0:
            results["recommendations"].append(
                "\n📊 DATA COLLECTION: Run backfill script to populate OHLCV data"
            )
            results["recommendations"].append(
                "   python scripts/backfill_historical.py --all --days 180 --timeframe 1h"
            )
            results["recommendations"].append(
                "   python scripts/backfill_historical.py --all --days 180 --timeframe 1d"
            )
        elif max_span < 90:
            results["recommendations"].append(
                f"\n📊 DATA COLLECTION: Extend backfill to get 90+ days (currently {max_span} days)"
            )
            results["recommendations"].append(
                f"   python scripts/backfill_historical.py --all --days {90 - max_span + 30}"
            )
        
        if markets_with_sufficient_bars < 20:
            results["recommendations"].append(
                "\n📊 DATA COLLECTION: Backfill more markets to get 20+ with 50+ bars"
            )
        
        if markets_with_end_date < total_markets * 0.8:
            results["recommendations"].append(
                "\n📊 DATA COLLECTION: Update market metadata to include end_date"
            )
            results["recommendations"].append(
                "   python scripts/discover_and_backfill_current.py --update-metadata"
            )
        
        # Overall readiness assessment
        can_proceed = (
            total_bars > 0 and
            markets_with_sufficient_bars >= 10 and
            max_span >= 30 and
            invalid_prices == 0 and
            bars_without_timestamps == 0
        )
        
        results["readiness"] = {
            "can_proceed_with_backtesting": can_proceed,
            "readiness_level": (
                "READY" if can_proceed and len(critical_gaps) == 0 and len(high_gaps) == 0
                else "PARTIAL" if can_proceed
                else "NOT_READY"
            ),
            "critical_gaps_count": len(critical_gaps),
            "high_gaps_count": len(high_gaps),
            "medium_gaps_count": len(medium_gaps),
            "low_gaps_count": len(low_gaps),
        }
    
    return results


def print_analysis(results: dict) -> None:
    """Print analysis results in readable format.
    
    Args:
        results: Analysis results dictionary.
    """
    print("\n" + "=" * 80)
    print("MARKET EFFICIENCY STRATEGY AGENT - DATA ANALYSIS")
    print("=" * 80)
    print(f"\nAnalysis Date: {results['timestamp']}")
    
    readiness = results.get("readiness", {})
    print(f"\n📊 OVERALL READINESS: {readiness.get('readiness_level', 'UNKNOWN')}")
    print(f"   Can proceed with backtesting: {'✅ YES' if readiness.get('can_proceed_with_backtesting') else '❌ NO'}")
    print(f"   Critical gaps: {readiness.get('critical_gaps_count', 0)}")
    print(f"   High priority gaps: {readiness.get('high_gaps_count', 0)}")
    
    # Market Efficiency Assessment
    print("\n" + "-" * 80)
    print("1. MARKET EFFICIENCY ASSESSMENT")
    print("-" * 80)
    eff = results.get("market_efficiency_assessment", {})
    print(f"   Total OHLCV Bars: {eff.get('total_bars', 0):,}")
    print(f"   Markets with OHLCV Data: {eff.get('markets_with_ohlcv', 0)}")
    print(f"   Markets with 50+ Bars: {eff.get('markets_with_sufficient_bars', 0)}")
    print(f"   Max Time Span: {eff.get('max_time_span_days', 0)} days")
    print(f"   Available Timeframes: {', '.join(eff.get('available_timeframes', []))}")
    if eff.get('missing_timeframes'):
        print(f"   Missing Timeframes: {', '.join(eff.get('missing_timeframes', []))}")
    
    # Temporal Patterns
    print("\n" + "-" * 80)
    print("2. TEMPORAL PATTERN ANALYSIS")
    print("-" * 80)
    temp = results.get("temporal_patterns", {})
    print(f"   Bars with Timestamps: {temp.get('bars_with_timestamps', 0):,}")
    print(f"   Markets with end_date: {temp.get('markets_with_end_date', 0)} ({temp.get('end_date_coverage_pct', 0):.1f}%)")
    print(f"   Markets with resolution_date: {temp.get('markets_with_resolution_date', 0)}")
    print(f"   Markets with 30+ Days History: {temp.get('markets_with_30plus_days_history', 0)}")
    
    # Time Decay
    print("\n" + "-" * 80)
    print("3. TIME DECAY (THETA) ANALYSIS")
    print("-" * 80)
    decay = results.get("time_decay", {})
    print(f"   Markets with end_date + Data: {decay.get('markets_with_end_date_and_data', 0)}")
    print(f"   Markets Approaching Resolution: {decay.get('markets_approaching_resolution', 0)}")
    print(f"   Resolved Markets: {decay.get('resolved_markets', 0)}")
    print(f"   Markets with Final Week Data: {decay.get('markets_with_final_week_data', 0)}")
    
    # Entry Timing
    print("\n" + "-" * 80)
    print("4. OPTIMAL ENTRY TIMING")
    print("-" * 80)
    entry = results.get("entry_timing", {})
    print(f"   Historical Signals: {entry.get('historical_signals', 0)}")
    print(f"   Historical Trades: {entry.get('historical_trades', 0)}")
    print(f"   OHLCV Bars with Volume: {entry.get('ohlcv_bars_with_volume', 0)} ({entry.get('volume_coverage_pct', 0):.1f}%)")
    print(f"   Orderbook Snapshots: {entry.get('orderbook_snapshots', 0)}")
    
    # Exit Timing
    print("\n" + "-" * 80)
    print("5. OPTIMAL EXIT TIMING")
    print("-" * 80)
    exit_timing = results.get("exit_timing", {})
    print(f"   Historical Trades: {exit_timing.get('historical_trades', 0)}")
    print(f"   Trades with P&L: {exit_timing.get('trades_with_pnl', 0)}")
    print(f"   Resolved Markets: {exit_timing.get('resolved_markets', 0)}")
    
    # New Markets
    print("\n" + "-" * 80)
    print("6. NEW MARKET INEFFICIENCY")
    print("-" * 80)
    new = results.get("new_markets", {})
    print(f"   Markets with created_at: {new.get('markets_with_created_at', 0)} ({new.get('created_at_coverage_pct', 0):.1f}%)")
    print(f"   Markets with Early Data: {new.get('markets_with_early_data', 0)}")
    print(f"   New Markets (24h): {new.get('new_markets_24h', 0)}")
    print(f"   New Markets (7d): {new.get('new_markets_7d', 0)}")
    
    # Liquidity Timing
    print("\n" + "-" * 80)
    print("7. LIQUIDITY TIMING")
    print("-" * 80)
    liq = results.get("liquidity_timing", {})
    print(f"   Total Volume: {liq.get('total_volume', 0):,.0f}")
    print(f"   Avg Volume per Bar: {liq.get('avg_volume_per_bar', 0):,.2f}")
    print(f"   Bars with Volume: {liq.get('bars_with_volume', 0):,}")
    print(f"   Orderbook Snapshots: {liq.get('orderbook_snapshots', 0)}")
    
    # Regime Analysis
    print("\n" + "-" * 80)
    print("8. MARKET EFFICIENCY REGIME ANALYSIS")
    print("-" * 80)
    regime = results.get("regime_analysis", {})
    print(f"   Max Time Span: {regime.get('max_time_span_days', 0)} days")
    print(f"   Markets with 180+ Days: {regime.get('markets_with_180plus_days', 0)}")
    print(f"   Total Markets for Comparison: {regime.get('total_markets_for_comparison', 0)}")
    
    # Data Quality
    print("\n" + "-" * 80)
    print("DATA QUALITY")
    print("-" * 80)
    quality = results.get("data_quality", {})
    print(f"   Invalid Prices: {quality.get('invalid_prices', 0)}")
    print(f"   Bars without Timestamps: {quality.get('bars_without_timestamps', 0)}")
    print(f"   Categories: {quality.get('category_count', 0)}")
    
    # Gaps
    if results.get("gaps"):
        print("\n" + "=" * 80)
        print("IDENTIFIED GAPS")
        print("=" * 80)
        for gap in results["gaps"]:
            priority_emoji = {
                "CRITICAL": "🔴",
                "HIGH": "🟠",
                "MEDIUM": "🟡",
                "LOW": "🟢",
            }.get(gap["priority"], "⚪")
            print(f"\n{priority_emoji} [{gap['priority']}] {gap['task']}")
            print(f"   Issue: {gap['issue']}")
            print(f"   Impact: {gap['impact']}")
            if "note" in gap:
                print(f"   Note: {gap['note']}")
    
    # Recommendations
    if results.get("recommendations"):
        print("\n" + "=" * 80)
        print("RECOMMENDATIONS")
        print("=" * 80)
        for rec in results["recommendations"]:
            print(f"\n{rec}")
    
    print("\n" + "=" * 80 + "\n")


def main() -> None:
    """Main entry point."""
    try:
        # Database initialization is now handled in the analyze function call above
        
        print("\n📊 Analyzing data requirements for Market Efficiency Strategy Agent...")
        
        # Get database (with fallback handling)
        try:
            db = get_database()
        except (ModuleNotFoundError, ImportError) as e:
            if "aiosqlite" in str(e) or "aiosqlite" in str(e).lower():
                print("⚠️  aiosqlite not installed. Creating sync-only database connection...")
                print("   (This is fine - we only use synchronous sessions for analysis)\n")
                
                from sqlalchemy import create_engine
                from sqlalchemy.orm import sessionmaker
                from polytrader.core.config import get_settings
                from polytrader.data.storage.models import Base
                
                settings = get_settings()
                db_url = settings.database_url
                
                sync_engine = create_engine(
                    db_url,
                    connect_args={"check_same_thread": False} if "sqlite" in db_url else {},
                    echo=False,
                )
                SessionLocal = sessionmaker(bind=sync_engine)
                
                class SyncOnlyDatabase:
                    def __init__(self, session_factory, engine):
                        self.SessionLocal = session_factory
                        self.engine = engine
                    
                    def session(self):
                        return self.SessionLocal()
                    
                    def create_tables(self):
                        try:
                            Base.metadata.create_all(bind=self.engine)
                        except Exception:
                            pass  # Tables may already exist
                
                db = SyncOnlyDatabase(SessionLocal, sync_engine)
            else:
                raise
        
        results = analyze_market_efficiency_data(database=db)
        print_analysis(results)
        
        # Save results as YAML
        output_file = Path(__file__).parent.parent / "MARKET_EFFICIENCY_DATA_ANALYSIS.yaml"
        with open(output_file, "w") as f:
            yaml.dump(results, f, default_flow_style=False, sort_keys=False, allow_unicode=True)
        print(f"💾 Results saved to: {output_file}\n")
        
        # Exit with appropriate code
        if not results.get("readiness", {}).get("can_proceed_with_backtesting", False):
            print("⚠️  Cannot proceed with backtesting - critical gaps identified")
            sys.exit(1)
        elif results.get("readiness", {}).get("readiness_level") == "READY":
            print("✅ Ready to proceed with backtesting")
            sys.exit(0)
        else:
            print("⚠️  Can proceed but with limitations - review gaps above")
            sys.exit(0)
        
    except Exception as e:
        logger.error("analysis_failed", error=str(e), exc_info=True)
        print(f"\n✗ Error analyzing data: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
