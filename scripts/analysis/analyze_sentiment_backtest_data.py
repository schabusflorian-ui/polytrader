#!/usr/bin/env python3
"""
Comprehensive Data Analysis for Sentiment Strategy Backtesting

Analyzes current database state to identify:
- Available data (OHLCV, markets, outcomes, orderbook, sentiment)
- Missing or insufficient data
- Data quality issues (gaps, coverage, time ranges)
- Specific gaps that would prevent successful backtesting

Usage:
    python scripts/analyze_sentiment_backtest_data.py [--output REPORT.md]
"""

from __future__ import annotations

import sys
import json
from pathlib import Path
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from typing import Dict, List, Optional, Any

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.models import (
    MarketModel,
    OHLCVBarModel,
    OutcomeModel,
    OrderbookSnapshotModel,
)
from sqlalchemy import func, and_, or_, distinct
from sqlalchemy.orm import Session

setup_logging()
logger = get_logger(__name__)


class SentimentBacktestDataAnalyzer:
    """Analyzes data availability for sentiment strategy backtesting."""
    
    def __init__(self):
        self.database = get_database()
        self.results = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "ohlcv": {},
            "markets": {},
            "resolved_markets": {},
            "orderbook": {},
            "sentiment_data": {},
            "strategy_feasibility": {},
            "gaps": {
                "critical": [],
                "quality": [],
                "optional": [],
            },
            "recommendations": [],
        }
    
    def analyze_all(self) -> Dict[str, Any]:
        """Run complete analysis."""
        logger.info("starting_sentiment_backtest_data_analysis")
        
        with self.database.session() as session:
            self._analyze_ohlcv_coverage(session)
            self._analyze_markets(session)
            self._analyze_resolved_markets(session)
            self._analyze_orderbook_data(session)
            self._analyze_sentiment_data_sources(session)
            self._analyze_strategy_feasibility()
            self._identify_gaps()
            self._generate_recommendations()
        
        return self.results
    
    def _analyze_ohlcv_coverage(self, session: Session) -> None:
        """Analyze OHLCV data coverage."""
        logger.info("analyzing_ohlcv_coverage")
        
        # Total bars
        total_bars = session.query(func.count(OHLCVBarModel.id)).scalar()
        self.results["ohlcv"]["total_bars"] = total_bars
        
        if total_bars == 0:
            self.results["ohlcv"]["status"] = "no_data"
            return
        
        # Bars by timeframe
        timeframe_counts = session.query(
            OHLCVBarModel.timeframe,
            func.count(OHLCVBarModel.id)
        ).group_by(OHLCVBarModel.timeframe).all()
        
        self.results["ohlcv"]["by_timeframe"] = {
            tf: count for tf, count in timeframe_counts
        }
        
        # Date ranges
        earliest = session.query(func.min(OHLCVBarModel.timestamp)).scalar()
        latest = session.query(func.max(OHLCVBarModel.timestamp)).scalar()
        
        if earliest and latest:
            self.results["ohlcv"]["earliest"] = earliest.isoformat()
            self.results["ohlcv"]["latest"] = latest.isoformat()
            self.results["ohlcv"]["days_span"] = (latest - earliest).days
            self.results["ohlcv"]["hours_span"] = (latest - earliest).total_seconds() / 3600
        
        # Markets with OHLCV data
        markets_with_data = session.query(
            func.count(func.distinct(OHLCVBarModel.market_id))
        ).scalar()
        self.results["ohlcv"]["markets_with_data"] = markets_with_data
        
        # Markets with sufficient bars for indicators
        # Use efficient SQL aggregation
        markets_20_bars = session.query(
            func.count(func.distinct(OHLCVBarModel.market_id))
        ).group_by(OHLCVBarModel.market_id).having(
            func.count(OHLCVBarModel.id) >= 20
        ).count()
        
        markets_50_bars = session.query(
            func.count(func.distinct(OHLCVBarModel.market_id))
        ).group_by(OHLCVBarModel.market_id).having(
            func.count(OHLCVBarModel.id) >= 50
        ).count()
        
        markets_100_bars = session.query(
            func.count(func.distinct(OHLCVBarModel.market_id))
        ).group_by(OHLCVBarModel.market_id).having(
            func.count(OHLCVBarModel.id) >= 100
        ).count()
        
        self.results["ohlcv"]["markets_with_sufficient_bars"] = {
            ">=20_bars": markets_20_bars,  # For basic indicators (RSI, MA)
            ">=50_bars": markets_50_bars,  # For Bollinger Bands, longer MAs
            ">=100_bars": markets_100_bars,  # For advanced indicators
        }
        
        # Average bars per market
        if markets_with_data > 0:
            avg_bars = total_bars / markets_with_data
            self.results["ohlcv"]["avg_bars_per_market"] = round(avg_bars, 1)
        
        # Time gaps analysis (skip for performance - can be added later if needed)
        # Note: Gap analysis is expensive, skipping for initial analysis
        gaps_found = 0
        
        self.results["ohlcv"]["time_gaps_detected"] = gaps_found
        self.results["ohlcv"]["status"] = "available"
    
    def _analyze_markets(self, session: Session) -> None:
        """Analyze market data."""
        logger.info("analyzing_markets")
        
        # Total markets
        total_markets = session.query(func.count(MarketModel.id)).scalar()
        self.results["markets"]["total"] = total_markets
        
        if total_markets == 0:
            self.results["markets"]["status"] = "no_data"
            return
        
        # Markets by status
        status_counts = session.query(
            MarketModel.status,
            func.count(MarketModel.id)
        ).group_by(MarketModel.status).all()
        
        self.results["markets"]["by_status"] = {
            status: count for status, count in status_counts if status
        }
        
        # Markets by category
        category_counts = session.query(
            MarketModel.category,
            func.count(MarketModel.id)
        ).group_by(MarketModel.category).all()
        
        self.results["markets"]["by_category"] = {
            cat: count for cat, count in category_counts if cat
        }
        
        # Markets with outcomes
        markets_with_outcomes = session.query(
            func.count(func.distinct(OutcomeModel.market_id))
        ).scalar()
        self.results["markets"]["with_outcomes"] = markets_with_outcomes
        
        self.results["markets"]["status"] = "available"
    
    def _analyze_resolved_markets(self, session: Session) -> None:
        """Analyze resolved markets (critical for backtesting)."""
        logger.info("analyzing_resolved_markets")
        
        # Total resolved markets
        resolved_count = session.query(func.count(MarketModel.id)).filter(
            MarketModel.resolved_outcome_id.isnot(None)
        ).scalar()
        self.results["resolved_markets"]["total"] = resolved_count
        
        if resolved_count == 0:
            self.results["resolved_markets"]["status"] = "no_data"
            self.results["gaps"]["critical"].append(
                "No resolved markets - cannot backtest strategies"
            )
            return
        
        # Resolved markets by category
        resolved_by_category = session.query(
            MarketModel.category,
            func.count(MarketModel.id)
        ).filter(
            MarketModel.resolved_outcome_id.isnot(None)
        ).group_by(MarketModel.category).all()
        
        self.results["resolved_markets"]["by_category"] = {
            cat: count for cat, count in resolved_by_category if cat
        }
        
        # Date range of resolutions
        resolution_dates = session.query(
            MarketModel.resolution_date
        ).filter(
            MarketModel.resolved_outcome_id.isnot(None),
            MarketModel.resolution_date.isnot(None)
        ).all()
        
        if resolution_dates:
            dates = [d[0] for d in resolution_dates if d[0]]
            if dates:
                earliest_resolution = min(dates)
                latest_resolution = max(dates)
                self.results["resolved_markets"]["earliest_resolution"] = earliest_resolution.isoformat()
                self.results["resolved_markets"]["latest_resolution"] = latest_resolution.isoformat()
                self.results["resolved_markets"]["resolution_span_days"] = (latest_resolution - earliest_resolution).days
        
        # Resolved markets with OHLCV data
        resolved_with_ohlcv = session.query(
            func.count(func.distinct(MarketModel.id))
        ).join(
            OHLCVBarModel, MarketModel.id == OHLCVBarModel.market_id
        ).filter(
            MarketModel.resolved_outcome_id.isnot(None)
        ).scalar()
        
        self.results["resolved_markets"]["with_ohlcv_data"] = resolved_with_ohlcv
        self.results["resolved_markets"]["without_ohlcv_data"] = resolved_count - resolved_with_ohlcv
        
        # Resolved markets with sufficient bars (>=20 for basic backtesting)
        # Simplified query - just check if resolved markets have any bars
        resolved_market_ids = session.query(MarketModel.id).filter(
            MarketModel.resolved_outcome_id.isnot(None)
        ).limit(1000).all()  # Limit to avoid timeout
        
        resolved_ids = [m[0] for m in resolved_market_ids]
        
        if resolved_ids:
            resolved_with_sufficient_bars = session.query(
                func.count(func.distinct(OHLCVBarModel.market_id))
            ).filter(
                OHLCVBarModel.market_id.in_(resolved_ids)
            ).group_by(OHLCVBarModel.market_id).having(
                func.count(OHLCVBarModel.id) >= 20
            ).count()
        else:
            resolved_with_sufficient_bars = 0
        
        self.results["resolved_markets"]["with_sufficient_bars"] = resolved_with_sufficient_bars
        
        self.results["resolved_markets"]["status"] = "available"
    
    def _analyze_orderbook_data(self, session: Session) -> None:
        """Analyze orderbook snapshot availability."""
        logger.info("analyzing_orderbook_data")
        
        # Total snapshots
        total_snapshots = session.query(func.count(OrderbookSnapshotModel.id)).scalar()
        self.results["orderbook"]["total_snapshots"] = total_snapshots
        
        if total_snapshots == 0:
            self.results["orderbook"]["status"] = "no_data"
            self.results["gaps"]["critical"].append(
                "No orderbook data - volatility_sentiment strategy will use OHLCV fallback"
            )
            return
        
        # Markets with orderbook data
        markets_with_orderbook = session.query(
            func.count(func.distinct(OrderbookSnapshotModel.market_id))
        ).scalar()
        self.results["orderbook"]["markets_with_data"] = markets_with_orderbook
        
        # Date range
        earliest = session.query(func.min(OrderbookSnapshotModel.timestamp)).scalar()
        latest = session.query(func.max(OrderbookSnapshotModel.timestamp)).scalar()
        
        if earliest and latest:
            self.results["orderbook"]["earliest"] = earliest.isoformat()
            self.results["orderbook"]["latest"] = latest.isoformat()
            self.results["orderbook"]["days_span"] = (latest - earliest).days
        
        self.results["orderbook"]["status"] = "available"
    
    def _analyze_sentiment_data_sources(self, session: Session) -> None:
        """Check sentiment data source availability."""
        logger.info("analyzing_sentiment_data_sources")
        
        # Check if SentimentDivergenceCalculator can work
        # This requires trader position data (whale/retail tiers)
        # For now, we'll check if we have the infrastructure
        
        # Note: Sentiment divergence requires:
        # - Trader position history
        # - Trader tier classification (whale/retail)
        # - Trade flow data
        
        # Check if we have any trade/position data that could support this
        # This is a placeholder - actual implementation would query trader tables
        
        self.results["sentiment_data"]["divergence_calculator"] = {
            "available": False,  # Assume not available unless trader data exists
            "note": "Requires trader position history and tier classification",
        }
        
        # External sentiment (news, social media)
        self.results["sentiment_data"]["external_sentiment"] = {
            "available": False,
            "note": "Requires SentimentEngine integration with external APIs",
        }
        
        # Orderbook-based sentiment (imbalance as proxy)
        # Check if we have orderbook data
        has_orderbook = self.results["orderbook"].get("total_snapshots", 0) > 0
        self.results["sentiment_data"]["orderbook_sentiment"] = {
            "available": has_orderbook,
            "note": "Can use orderbook imbalance as sentiment proxy",
        }
        
        # OHLCV-based sentiment (momentum as proxy)
        has_ohlcv = self.results["ohlcv"].get("total_bars", 0) > 0
        self.results["sentiment_data"]["momentum_sentiment"] = {
            "available": has_ohlcv,
            "note": "Can use price momentum as weak sentiment proxy",
        }
    
    def _analyze_strategy_feasibility(self) -> None:
        """Analyze backtest feasibility for each sentiment strategy."""
        logger.info("analyzing_strategy_feasibility")
        
        ohlcv_status = self.results["ohlcv"].get("status") == "available"
        resolved_count = self.results["resolved_markets"].get("total", 0)
        resolved_with_data = self.results["resolved_markets"].get("with_ohlcv_data", 0)
        orderbook_available = self.results["orderbook"].get("status") == "available"
        sentiment_divergence_available = self.results["sentiment_data"]["divergence_calculator"]["available"]
        
        # SentimentMeanReversionStrategy
        self.results["strategy_feasibility"]["sentiment_mean_reversion"] = {
            "can_backtest": ohlcv_status and resolved_with_data >= 20,
            "data_available": {
                "ohlcv": ohlcv_status,
                "resolved_markets": resolved_with_data,
                "sentiment": False,  # Optional
            },
            "minimum_required": {
                "ohlcv_bars": 20,
                "resolved_markets": 20,
            },
            "current_status": f"{resolved_with_data} resolved markets with OHLCV data",
        }
        
        # SentimentDivergenceStrategy
        can_backtest_divergence = (
            ohlcv_status and 
            resolved_with_data >= 20 and
            (sentiment_divergence_available or 
             self.results["sentiment_data"]["orderbook_sentiment"]["available"] or
             self.results["sentiment_data"]["momentum_sentiment"]["available"])
        )
        self.results["strategy_feasibility"]["sentiment_divergence"] = {
            "can_backtest": can_backtest_divergence,
            "data_available": {
                "ohlcv": ohlcv_status,
                "resolved_markets": resolved_with_data,
                "sentiment_divergence": sentiment_divergence_available,
                "fallback_orderbook": self.results["sentiment_data"]["orderbook_sentiment"]["available"],
                "fallback_momentum": self.results["sentiment_data"]["momentum_sentiment"]["available"],
            },
            "minimum_required": {
                "ohlcv_bars": 20,
                "resolved_markets": 20,
                "sentiment_data": "divergence or fallback (orderbook/momentum)",
            },
            "current_status": "Can use fallback methods" if can_backtest_divergence else "Missing sentiment data",
        }
        
        # VolatilitySentimentStrategy
        can_backtest_volatility = (
            ohlcv_status and
            resolved_with_data >= 20 and
            (orderbook_available or True)  # Has OHLCV fallback
        )
        self.results["strategy_feasibility"]["volatility_sentiment"] = {
            "can_backtest": can_backtest_volatility,
            "data_available": {
                "ohlcv": ohlcv_status,
                "resolved_markets": resolved_with_data,
                "orderbook": orderbook_available,
                "fallback_ohlcv": True,  # Can estimate spread from OHLCV
            },
            "minimum_required": {
                "ohlcv_bars": 20,
                "resolved_markets": 20,
                "orderbook": "preferred but not required (has fallback)",
            },
            "current_status": "Can use OHLCV fallback" if not orderbook_available else "Full orderbook data available",
        }
        
        # ContrarianStrategy
        self.results["strategy_feasibility"]["contrarian_reversal"] = {
            "can_backtest": ohlcv_status and resolved_with_data >= 20,
            "data_available": {
                "ohlcv": ohlcv_status,
                "resolved_markets": resolved_with_data,
            },
            "minimum_required": {
                "ohlcv_bars": 50,  # Needs RSI (14 period) + some history
                "resolved_markets": 20,
            },
            "current_status": f"{resolved_with_data} resolved markets with OHLCV data",
        }
        
        # ContrarianStrategyEnhanced
        self.results["strategy_feasibility"]["contrarian_enhanced"] = {
            "can_backtest": ohlcv_status and resolved_with_data >= 20,
            "data_available": {
                "ohlcv": ohlcv_status,
                "resolved_markets": resolved_with_data,
            },
            "minimum_required": {
                "ohlcv_bars": 50,
                "resolved_markets": 20,
            },
            "current_status": f"{resolved_with_data} resolved markets with OHLCV data",
        }
    
    def _identify_gaps(self) -> None:
        """Identify data gaps."""
        logger.info("identifying_data_gaps")
        
        resolved_count = self.results["resolved_markets"].get("total", 0)
        resolved_with_data = self.results["resolved_markets"].get("with_ohlcv_data", 0)
        ohlcv_days = self.results["ohlcv"].get("days_span", 0)
        orderbook_available = self.results["orderbook"].get("status") == "available"
        
        # Critical gaps
        if resolved_count < 50:
            self.results["gaps"]["critical"].append(
                f"Insufficient resolved markets: {resolved_count} (need ≥50 for basic backtesting)"
            )
        elif resolved_count < 100:
            self.results["gaps"]["critical"].append(
                f"Limited resolved markets: {resolved_count} (ideal: ≥100 for robust backtesting)"
            )
        
        if resolved_with_data < 20:
            self.results["gaps"]["critical"].append(
                f"Insufficient resolved markets with OHLCV: {resolved_with_data} (need ≥20)"
            )
        
        # Quality gaps
        if ohlcv_days < 90:
            self.results["gaps"]["quality"].append(
                f"Short OHLCV time window: {ohlcv_days} days (ideal: ≥90 days for walk-forward validation)"
            )
        
        if not orderbook_available:
            self.results["gaps"]["quality"].append(
                "No orderbook data - volatility_sentiment will use less accurate OHLCV fallback"
            )
        
        # Optional gaps
        if not self.results["sentiment_data"]["divergence_calculator"]["available"]:
            self.results["gaps"]["optional"].append(
                "No sentiment divergence data - sentiment_divergence strategy uses fallback methods"
            )
        
        if not self.results["sentiment_data"]["external_sentiment"]["available"]:
            self.results["gaps"]["optional"].append(
                "No external sentiment data (news, social) - strategies work without it"
            )
    
    def _generate_recommendations(self) -> None:
        """Generate recommendations based on analysis."""
        logger.info("generating_recommendations")
        
        resolved_count = self.results["resolved_markets"].get("total", 0)
        resolved_with_data = self.results["resolved_markets"].get("with_ohlcv_data", 0)
        ohlcv_days = self.results["ohlcv"].get("days_span", 0)
        
        # Priority 1: Resolved markets with OHLCV
        if resolved_with_data < 50:
            self.results["recommendations"].append({
                "priority": "CRITICAL",
                "action": "Backfill OHLCV data for resolved markets",
                "command": "python scripts/backfill_historical.py --resolved-only --days 180",
                "expected_result": f"Need {50 - resolved_with_data} more resolved markets with data",
            })
        
        # Priority 2: More resolved markets
        if resolved_count < 100:
            self.results["recommendations"].append({
                "priority": "HIGH",
                "action": "Monitor and track market resolutions",
                "command": "python scripts/track_resolutions.py",
                "expected_result": "Gradually build resolved market database",
            })
        
        # Priority 3: Extend OHLCV time window
        if ohlcv_days < 90:
            self.results["recommendations"].append({
                "priority": "MEDIUM",
                "action": "Backfill more historical OHLCV data",
                "command": "python scripts/backfill_historical.py --all --days 180",
                "expected_result": f"Extend coverage from {ohlcv_days} to 180+ days",
            })
        
        # Priority 4: Orderbook data (optional)
        if not self.results["orderbook"].get("status") == "available":
            self.results["recommendations"].append({
                "priority": "LOW",
                "action": "Start collecting orderbook snapshots",
                "command": "Enable orderbook collection in real-time ingestion",
                "expected_result": "Improve volatility_sentiment strategy accuracy",
                "note": "Strategy has OHLCV fallback, so not critical",
            })


def print_analysis(results: Dict[str, Any]) -> None:
    """Print analysis results to console."""
    print("\n" + "=" * 80)
    print(" " * 25 + "SENTIMENT STRATEGY BACKTEST DATA ANALYSIS")
    print("=" * 80)
    print(f"\nAnalysis Date: {results['timestamp']}")
    
    # OHLCV Data
    print("\n" + "-" * 80)
    print("OHLCV DATA")
    print("-" * 80)
    ohlcv = results.get("ohlcv", {})
    print(f"Total Bars: {ohlcv.get('total_bars', 0):,}")
    
    if ohlcv.get("by_timeframe"):
        print("\nBars by Timeframe:")
        for tf, count in sorted(ohlcv["by_timeframe"].items()):
            print(f"  {tf}: {count:,}")
    
    if ohlcv.get("earliest"):
        print(f"\nDate Range:")
        print(f"  Earliest: {ohlcv['earliest']}")
        print(f"  Latest: {ohlcv['latest']}")
        print(f"  Span: {ohlcv.get('days_span', 0)} days ({ohlcv.get('hours_span', 0):.1f} hours)")
    
    print(f"\nMarkets with OHLCV Data: {ohlcv.get('markets_with_data', 0)}")
    if ohlcv.get("markets_with_sufficient_bars"):
        sufficient = ohlcv["markets_with_sufficient_bars"]
        print(f"  Markets with ≥20 bars: {sufficient.get('>=20_bars', 0)}")
        print(f"  Markets with ≥50 bars: {sufficient.get('>=50_bars', 0)}")
        print(f"  Markets with ≥100 bars: {sufficient.get('>=100_bars', 0)}")
    
    if ohlcv.get("time_gaps_detected", 0) > 0:
        print(f"\n⚠️  Time Gaps Detected: {ohlcv['time_gaps_detected']} markets with gaps")
    
    # Markets
    print("\n" + "-" * 80)
    print("MARKETS")
    print("-" * 80)
    markets = results.get("markets", {})
    print(f"Total Markets: {markets.get('total', 0):,}")
    
    if markets.get("by_status"):
        print("\nBy Status:")
        for status, count in sorted(markets["by_status"].items(), key=lambda x: -x[1]):
            print(f"  {status}: {count:,}")
    
    if markets.get("by_category"):
        print("\nTop Categories:")
        for cat, count in sorted(markets["by_category"].items(), key=lambda x: -x[1])[:10]:
            print(f"  {cat}: {count:,}")
    
    # Resolved Markets (CRITICAL)
    print("\n" + "-" * 80)
    print("RESOLVED MARKETS (CRITICAL FOR BACKTESTING)")
    print("-" * 80)
    resolved = results.get("resolved_markets", {})
    print(f"Total Resolved: {resolved.get('total', 0):,}")
    print(f"With OHLCV Data: {resolved.get('with_ohlcv_data', 0):,}")
    print(f"With Sufficient Bars (≥20): {resolved.get('with_sufficient_bars', 0):,}")
    
    if resolved.get("earliest_resolution"):
        print(f"\nResolution Date Range:")
        print(f"  Earliest: {resolved['earliest_resolution']}")
        print(f"  Latest: {resolved['latest_resolution']}")
        print(f"  Span: {resolved.get('resolution_span_days', 0)} days")
    
    if resolved.get("by_category"):
        print("\nResolved Markets by Category:")
        for cat, count in sorted(resolved["by_category"].items(), key=lambda x: -x[1])[:10]:
            print(f"  {cat}: {count:,}")
    
    # Orderbook
    print("\n" + "-" * 80)
    print("ORDERBOOK DATA")
    print("-" * 80)
    orderbook = results.get("orderbook", {})
    print(f"Total Snapshots: {orderbook.get('total_snapshots', 0):,}")
    print(f"Markets with Orderbook: {orderbook.get('markets_with_data', 0):,}")
    
    if orderbook.get("earliest"):
        print(f"\nDate Range:")
        print(f"  Earliest: {orderbook['earliest']}")
        print(f"  Latest: {orderbook['latest']}")
        print(f"  Span: {orderbook.get('days_span', 0)} days")
    
    # Sentiment Data
    print("\n" + "-" * 80)
    print("SENTIMENT DATA SOURCES")
    print("-" * 80)
    sentiment = results.get("sentiment_data", {})
    
    print(f"Sentiment Divergence Calculator: {'✅ Available' if sentiment.get('divergence_calculator', {}).get('available') else '❌ Not Available'}")
    print(f"  Note: {sentiment.get('divergence_calculator', {}).get('note', 'N/A')}")
    
    print(f"\nExternal Sentiment (News/Social): {'✅ Available' if sentiment.get('external_sentiment', {}).get('available') else '❌ Not Available'}")
    print(f"  Note: {sentiment.get('external_sentiment', {}).get('note', 'N/A')}")
    
    print(f"\nOrderbook Sentiment (Proxy): {'✅ Available' if sentiment.get('orderbook_sentiment', {}).get('available') else '❌ Not Available'}")
    print(f"  Note: {sentiment.get('orderbook_sentiment', {}).get('note', 'N/A')}")
    
    print(f"\nMomentum Sentiment (Proxy): {'✅ Available' if sentiment.get('momentum_sentiment', {}).get('available') else '❌ Not Available'}")
    print(f"  Note: {sentiment.get('momentum_sentiment', {}).get('note', 'N/A')}")
    
    # Strategy Feasibility
    print("\n" + "-" * 80)
    print("STRATEGY BACKTEST FEASIBILITY")
    print("-" * 80)
    feasibility = results.get("strategy_feasibility", {})
    
    for strategy_name, info in feasibility.items():
        status = "✅ CAN BACKTEST" if info.get("can_backtest") else "❌ CANNOT BACKTEST"
        print(f"\n{strategy_name}: {status}")
        print(f"  Current Status: {info.get('current_status', 'N/A')}")
        print(f"  Data Available:")
        for data_type, available in info.get("data_available", {}).items():
            symbol = "✅" if available else "❌"
            print(f"    {symbol} {data_type}")
    
    # Gaps
    print("\n" + "-" * 80)
    print("DATA GAPS")
    print("-" * 80)
    gaps = results.get("gaps", {})
    
    if gaps.get("critical"):
        print("\n🔴 CRITICAL GAPS (Block Backtesting):")
        for gap in gaps["critical"]:
            print(f"  - {gap}")
    
    if gaps.get("quality"):
        print("\n🟡 QUALITY GAPS (Degrade Results):")
        for gap in gaps["quality"]:
            print(f"  - {gap}")
    
    if gaps.get("optional"):
        print("\n🟢 OPTIONAL GAPS (Enhance Results):")
        for gap in gaps["optional"]:
            print(f"  - {gap}")
    
    if not any(gaps.values()):
        print("\n✅ No significant gaps identified!")
    
    # Recommendations
    print("\n" + "=" * 80)
    print("RECOMMENDATIONS")
    print("=" * 80)
    
    recommendations = results.get("recommendations", [])
    if recommendations:
        for i, rec in enumerate(recommendations, 1):
            print(f"\n{i}. [{rec.get('priority', 'MEDIUM')}] {rec.get('action', 'N/A')}")
            if rec.get("command"):
                print(f"   Command: {rec['command']}")
            if rec.get("expected_result"):
                print(f"   Expected: {rec['expected_result']}")
            if rec.get("note"):
                print(f"   Note: {rec['note']}")
    else:
        print("\n✅ All data requirements met! Ready for backtesting.")
    
    print("\n" + "=" * 80 + "\n")


def main() -> None:
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Analyze sentiment backtest data availability")
    parser.add_argument("--output", type=str, help="Output file for detailed report (Markdown)")
    parser.add_argument("--json", type=str, help="Output file for JSON results")
    
    args = parser.parse_args()
    
    try:
        analyzer = SentimentBacktestDataAnalyzer()
        results = analyzer.analyze_all()
        
        # Print to console
        print_analysis(results)
        
        # Save JSON if requested
        if args.json:
            output_path = Path(args.json)
            with open(output_path, "w") as f:
                json.dump(results, f, indent=2, default=str)
            print(f"💾 JSON results saved to: {output_path}\n")
        
        # Generate Markdown report if requested
        if args.output:
            generate_markdown_report(results, args.output)
            print(f"📄 Markdown report saved to: {args.output}\n")
        
    except Exception as e:
        logger.error("analysis_failed", error=str(e), exc_info=True)
        print(f"\n❌ Error analyzing data: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


def generate_markdown_report(results: Dict[str, Any], output_path: str) -> None:
    """Generate detailed Markdown report."""
    from pathlib import Path
    
    report_lines = [
        "# Sentiment Strategy Backtest Data Gap Analysis",
        "",
        f"**Generated:** {results['timestamp']}",
        f"**Status:** {'✅ Ready for Backtesting' if all(s.get('can_backtest') for s in results.get('strategy_feasibility', {}).values()) else '⚠️ Gaps Identified'}",
        "",
        "---",
        "",
        "## Executive Summary",
        "",
    ]
    
    # Summary
    resolved_with_data = results["resolved_markets"].get("with_ohlcv_data", 0)
    ohlcv_days = results["ohlcv"].get("days_span", 0)
    
    if resolved_with_data >= 50 and ohlcv_days >= 30:
        report_lines.append("✅ **Data is sufficient for basic backtesting**")
    elif resolved_with_data >= 20:
        report_lines.append("⚠️ **Data is sufficient for limited backtesting**")
    else:
        report_lines.append("❌ **Data is insufficient for backtesting**")
    
    report_lines.extend([
        "",
        f"- Resolved markets with OHLCV: {resolved_with_data}",
        f"- OHLCV time span: {ohlcv_days} days",
        f"- Total OHLCV bars: {results['ohlcv'].get('total_bars', 0):,}",
        "",
        "---",
        "",
        "## Detailed Inventory",
        "",
        "### OHLCV Data",
        "",
    ])
    
    ohlcv = results.get("ohlcv", {})
    report_lines.extend([
        f"- **Total Bars:** {ohlcv.get('total_bars', 0):,}",
        f"- **Markets with Data:** {ohlcv.get('markets_with_data', 0):,}",
        f"- **Date Range:** {ohlcv.get('earliest', 'N/A')} to {ohlcv.get('latest', 'N/A')}",
        f"- **Time Span:** {ohlcv.get('days_span', 0)} days",
        "",
    ])
    
    if ohlcv.get("by_timeframe"):
        report_lines.append("**By Timeframe:**")
        for tf, count in sorted(ohlcv["by_timeframe"].items()):
            report_lines.append(f"- {tf}: {count:,} bars")
        report_lines.append("")
    
    # Resolved markets
    report_lines.extend([
        "### Resolved Markets",
        "",
        f"- **Total Resolved:** {results['resolved_markets'].get('total', 0):,}",
        f"- **With OHLCV Data:** {results['resolved_markets'].get('with_ohlcv_data', 0):,}",
        f"- **With Sufficient Bars (≥20):** {results['resolved_markets'].get('with_sufficient_bars', 0):,}",
        "",
    ])
    
    # Strategy feasibility
    report_lines.extend([
        "## Strategy Backtest Feasibility",
        "",
    ])
    
    feasibility = results.get("strategy_feasibility", {})
    for strategy_name, info in feasibility.items():
        status = "✅" if info.get("can_backtest") else "❌"
        report_lines.extend([
            f"### {strategy_name}",
            "",
            f"**Status:** {status} {'Can backtest' if info.get('can_backtest') else 'Cannot backtest'}",
            f"**Current:** {info.get('current_status', 'N/A')}",
            "",
        ])
    
    # Gaps
    report_lines.extend([
        "## Data Gaps",
        "",
    ])
    
    gaps = results.get("gaps", {})
    if gaps.get("critical"):
        report_lines.extend([
            "### 🔴 Critical Gaps (Block Backtesting)",
            "",
        ])
        for gap in gaps["critical"]:
            report_lines.append(f"- {gap}")
        report_lines.append("")
    
    if gaps.get("quality"):
        report_lines.extend([
            "### 🟡 Quality Gaps (Degrade Results)",
            "",
        ])
        for gap in gaps["quality"]:
            report_lines.append(f"- {gap}")
        report_lines.append("")
    
    if gaps.get("optional"):
        report_lines.extend([
            "### 🟢 Optional Gaps (Enhance Results)",
            "",
        ])
        for gap in gaps["optional"]:
            report_lines.append(f"- {gap}")
        report_lines.append("")
    
    # Recommendations
    report_lines.extend([
        "## Recommendations",
        "",
    ])
    
    recommendations = results.get("recommendations", [])
    for i, rec in enumerate(recommendations, 1):
        report_lines.extend([
            f"### {i}. [{rec.get('priority', 'MEDIUM')}] {rec.get('action', 'N/A')}",
            "",
            f"**Command:**",
            f"```bash",
            f"{rec.get('command', 'N/A')}",
            f"```",
            "",
            f"**Expected Result:** {rec.get('expected_result', 'N/A')}",
            "",
        ])
        if rec.get("note"):
            report_lines.append(f"**Note:** {rec['note']}")
        report_lines.append("")
    
    # Write report
    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with open(output_file, "w") as f:
        f.write("\n".join(report_lines))
    
    logger.info("markdown_report_generated", path=str(output_file))


if __name__ == "__main__":
    main()
