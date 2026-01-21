#!/usr/bin/env python3
"""
Continuous Signal Monitoring for Value Hunter Strategies.

This script:
1. Continuously scans markets with sufficient data
2. Runs Value Hunter strategies on each market
3. Logs all signals generated with full context
4. Tracks market conditions when signals occur
5. Saves signal history for analysis

Usage:
    python3 scripts/monitor_signals_continuous.py --interval 300 --min-bars 30
"""

import sys
import json
import time
import argparse
from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import pandas as pd
from sqlalchemy import func, desc

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.models import OHLCVBarModel, MarketModel, OutcomeModel
from polytrader.core.models_polymarket import Market, Outcome, MarketStatus, MarketType
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from polytrader.signals.polymarket.strategies.clear_win_detection import ClearWinDetection
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext

setup_logging()
logger = get_logger(__name__)


class SignalMonitor:
    """Continuous signal monitoring system."""
    
    def __init__(
        self,
        min_bars: int = 30,
        check_interval: int = 300,
        log_file: str = "signal_monitor.log",
        signals_file: str = "signals_detected.jsonl",
        min_liquidity: int = 10000,
        min_edge: float = 0.05,
        min_confidence: float = 0.70,
    ):
        """Initialize signal monitor.
        
        Args:
            min_bars: Minimum OHLCV bars required to analyze a market
            check_interval: Seconds between scans
            log_file: Path to log file
            signals_file: Path to signals JSON lines file
            min_liquidity: Minimum market liquidity in USD
            min_edge: Minimum edge threshold (default 5%)
            min_confidence: Minimum confidence threshold (default 70%)
        """
        self.min_bars = min_bars
        self.check_interval = check_interval
        self.log_file = Path(log_file)
        self.signals_file = Path(signals_file)
        
        # Initialize strategies with configurable parameters
        self.strategies = {
            "value_based_market_selection": ValueBasedMarketSelection(
                margin_of_safety=0.2,
                min_edge_threshold=min_edge,
                min_confidence=min_confidence,
                min_liquidity=Decimal(str(min_liquidity)),
            ),
            "clear_win_detection": ClearWinDetection(
                max_margin=0.15,
                min_probability=0.75,
            ),
        }
        
        # Statistics
        self.stats = {
            "scans_completed": 0,
            "markets_analyzed": 0,
            "signals_generated": 0,
            "last_scan_time": None,
            "start_time": datetime.now(timezone.utc),
        }
        
        self.db = get_database()
    
    def get_markets_with_data(self) -> list[tuple[str, int]]:
        """Get markets with sufficient OHLCV data.
        
        Returns:
            List of (market_id, bar_count) tuples
        """
        with self.db.session() as session:
            market_bar_counts = (
                session.query(
                    OHLCVBarModel.market_id,
                    func.count(OHLCVBarModel.id).label('bar_count')
                )
                .group_by(OHLCVBarModel.market_id)
                .having(func.count(OHLCVBarModel.id) >= self.min_bars)
                .order_by(desc('bar_count'))
                .all()
            )
            
            return [(market_id, count) for market_id, count in market_bar_counts]
    
    def analyze_market(self, market_id: str) -> Optional[dict]:
        """Analyze a single market with all strategies.
        
        Args:
            market_id: Market ID to analyze
            
        Returns:
            Analysis results or None if failed
        """
        try:
            with self.db.session() as session:
                # Load market
                market = session.query(MarketModel).filter(MarketModel.id == market_id).first()
                if not market or market.status != "open":
                    return None
                
                # Load outcomes
                outcomes = session.query(OutcomeModel).filter(OutcomeModel.market_id == market_id).all()
                if not outcomes:
                    return None
                
                # Load OHLCV bars
                bars = (
                    session.query(OHLCVBarModel)
                    .filter(OHLCVBarModel.market_id == market_id)
                    .order_by(OHLCVBarModel.timestamp)
                    .all()
                )
                
                if len(bars) < self.min_bars:
                    return None
                
                # Convert to DataFrames
                ohlcv_data = [{
                    "timestamp": bar.timestamp,
                    "open": float(bar.open),
                    "high": float(bar.high),
                    "low": float(bar.low),
                    "close": float(bar.close),
                    "volume": float(bar.volume),
                } for bar in bars]
                
                ohlcv_df = pd.DataFrame(ohlcv_data)
                
                # Convert to core models
                core_market = Market(
                    id=market.id,
                    slug=market.slug,
                    question=market.question,
                    description=market.description,
                    category=market.category,
                    status=MarketStatus(market.status),
                    market_type=MarketType(market.market_type),
                    end_date=market.end_date,
                    volume_total=market.volume_total,
                    volume_24h=market.volume_24h,
                    liquidity=market.liquidity,
                )
                
                core_outcomes = [
                    Outcome(
                        id=o.id,
                        market_id=o.market_id,
                        name=o.name,
                        clob_token_id=o.clob_token_id,
                        price=o.price,
                    )
                    for o in outcomes
                ]
                
                # Create market data and context
                market_data = MarketData(
                    market=core_market,
                    all_outcomes=core_outcomes,
                    ohlcv=ohlcv_df,
                )
                
                context = StrategyContext(
                    account_equity=Decimal("10000"),
                    current_positions={},
                    risk_limits={},
                    market_conditions={},
                )
                
                # Run all strategies
                results = {}
                for strategy_name, strategy in self.strategies.items():
                    result = strategy.analyze(core_market, market_data, context)
                    results[strategy_name] = {
                        "signals": len(result.signals),
                        "confidence": float(result.confidence),
                        "signal_details": [
                            {
                                "direction": signal.direction.value,
                                "strength": float(signal.strength),
                                "outcome_id": signal.outcome_id,
                                "market_id": signal.market_id,
                            }
                            for signal in result.signals
                        ],
                        "metadata": {k: str(v) for k, v in result.metadata.items()} if result.metadata else {},
                    }
                
                return {
                    "market_id": market_id,
                    "market_question": market.question[:100],
                    "category": market.category,
                    "volume_24h": float(market.volume_24h) if market.volume_24h else 0,
                    "liquidity": float(market.liquidity) if market.liquidity else 0,
                    "num_outcomes": len(outcomes),
                    "outcome_prices": [float(o.price) for o in outcomes],
                    "bars_count": len(bars),
                    "timeframe": bars[0].timeframe if bars else None,
                    "latest_bar_time": bars[-1].timestamp.isoformat() if bars else None,
                    "strategies": results,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
                
        except Exception as e:
            logger.error("market_analysis_failed", market_id=market_id[:16], error=str(e), exc_info=True)
            return None
    
    def save_signal(self, analysis: dict) -> None:
        """Save signal to JSONL file.
        
        Args:
            analysis: Market analysis containing signals
        """
        # Check if any signals generated
        total_signals = sum(
            result["signals"]
            for result in analysis["strategies"].values()
        )
        
        if total_signals > 0:
            with open(self.signals_file, "a") as f:
                f.write(json.dumps(analysis) + "\n")
            
            self.stats["signals_generated"] += total_signals
            
            logger.info(
                "signal_detected",
                market_id=analysis["market_id"][:16],
                question=analysis["market_question"][:50],
                total_signals=total_signals,
            )
    
    def scan_markets(self) -> dict:
        """Scan all markets with sufficient data.
        
        Returns:
            Scan summary statistics
        """
        scan_start = datetime.now(timezone.utc)
        
        # Get markets with data
        markets = self.get_markets_with_data()
        
        logger.info(
            "scan_started",
            markets_count=len(markets),
            min_bars=self.min_bars,
        )
        
        signals_this_scan = 0
        markets_analyzed = 0
        
        for market_id, bar_count in markets:
            analysis = self.analyze_market(market_id)
            
            if analysis:
                markets_analyzed += 1
                self.save_signal(analysis)
                
                # Count signals
                total_signals = sum(
                    result["signals"]
                    for result in analysis["strategies"].values()
                )
                
                if total_signals > 0:
                    signals_this_scan += total_signals
                    print(f"  🎯 SIGNAL: {analysis['market_question'][:60]}... ({total_signals} signals)")
        
        scan_duration = (datetime.now(timezone.utc) - scan_start).total_seconds()
        
        self.stats["scans_completed"] += 1
        self.stats["markets_analyzed"] += markets_analyzed
        self.stats["last_scan_time"] = scan_start.isoformat()
        
        summary = {
            "scan_number": self.stats["scans_completed"],
            "timestamp": scan_start.isoformat(),
            "duration_seconds": scan_duration,
            "markets_with_data": len(markets),
            "markets_analyzed": markets_analyzed,
            "signals_this_scan": signals_this_scan,
            "total_signals": self.stats["signals_generated"],
        }
        
        logger.info(
            "scan_completed",
            **summary
        )
        
        return summary
    
    def run(self) -> None:
        """Run continuous monitoring loop."""
        print("\n" + "=" * 70)
        print("VALUE HUNTER - CONTINUOUS SIGNAL MONITORING")
        print("=" * 70)
        print(f"\nConfiguration:")
        print(f"  Min Bars: {self.min_bars}")
        print(f"  Check Interval: {self.check_interval}s ({self.check_interval // 60} minutes)")
        print(f"  Signals File: {self.signals_file}")
        print(f"\nStrategy Thresholds:")
        vbms = self.strategies.get("value_based_market_selection")
        if vbms:
            print(f"  Min Liquidity: ${vbms.min_liquidity:,}")
            print(f"  Min Edge: {vbms.min_edge_threshold * 100:.1f}%")
            print(f"  Min Confidence: {vbms.min_confidence * 100:.1f}%")
            print(f"  Margin of Safety: {vbms.margin_of_safety * 100:.1f}%")
        print(f"\nStrategies:")
        for name in self.strategies:
            print(f"  - {name}")
        print("\nPress Ctrl+C to stop\n")
        print("=" * 70)
        
        try:
            while True:
                print(f"\n[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Starting scan #{self.stats['scans_completed'] + 1}...")
                
                summary = self.scan_markets()
                
                print(f"  ✓ Analyzed {summary['markets_analyzed']} markets in {summary['duration_seconds']:.1f}s")
                print(f"  📊 Signals this scan: {summary['signals_this_scan']}")
                print(f"  📈 Total signals: {summary['total_signals']}")
                
                # Calculate uptime
                uptime = datetime.now(timezone.utc) - self.stats["start_time"]
                uptime_hours = uptime.total_seconds() / 3600
                print(f"  ⏰ Uptime: {uptime_hours:.1f}h, {self.stats['scans_completed']} scans")
                
                print(f"\n  💤 Sleeping {self.check_interval}s until next scan...")
                time.sleep(self.check_interval)
                
        except KeyboardInterrupt:
            print("\n\n" + "=" * 70)
            print("MONITORING STOPPED")
            print("=" * 70)
            print(f"\nFinal Statistics:")
            print(f"  Total Scans: {self.stats['scans_completed']}")
            print(f"  Markets Analyzed: {self.stats['markets_analyzed']}")
            print(f"  Signals Generated: {self.stats['signals_generated']}")
            uptime = datetime.now(timezone.utc) - self.stats["start_time"]
            print(f"  Total Uptime: {uptime.total_seconds() / 3600:.1f} hours")
            print(f"\nSignals saved to: {self.signals_file}")
            print()


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Continuous signal monitoring for Value Hunter strategies"
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=300,
        help="Seconds between scans (default: 300 = 5 minutes)",
    )
    parser.add_argument(
        "--min-bars",
        type=int,
        default=30,
        help="Minimum OHLCV bars required (default: 30)",
    )
    parser.add_argument(
        "--log-file",
        type=str,
        default="signal_monitor.log",
        help="Log file path",
    )
    parser.add_argument(
        "--signals-file",
        type=str,
        default="signals_detected.jsonl",
        help="Signals output file (JSONL format)",
    )
    parser.add_argument(
        "--min-liquidity",
        type=int,
        default=10000,
        help="Minimum market liquidity in USD (default: 10000)",
    )
    parser.add_argument(
        "--min-edge",
        type=float,
        default=0.05,
        help="Minimum edge threshold as decimal (default: 0.05 = 5%%)",
    )
    parser.add_argument(
        "--min-confidence",
        type=float,
        default=0.70,
        help="Minimum confidence threshold (default: 0.70 = 70%%)",
    )
    
    args = parser.parse_args()
    
    monitor = SignalMonitor(
        min_bars=args.min_bars,
        check_interval=args.interval,
        log_file=args.log_file,
        signals_file=args.signals_file,
        min_liquidity=args.min_liquidity,
        min_edge=args.min_edge,
        min_confidence=args.min_confidence,
    )
    
    monitor.run()


if __name__ == "__main__":
    main()
