#!/usr/bin/env python3
"""
Demo: OHLCV Proxy Integration with Microstructure Strategies

Simple demonstration showing OHLCV proxy generating signals.
"""

import sys
from datetime import datetime
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.core.models import OHLCVBar, Timeframe
from polytrader.data.storage.database import Database
from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository
from polytrader.signals.polymarket.orderbook_proxy import OHLCVOrderbookProxy

logger = get_logger(__name__)


def demo_ohlcv_integration():
    """Demonstrate OHLCV proxy integration."""
    print("=" * 70)
    print("OHLCV Proxy Integration Demo")
    print("=" * 70)
    print()
    
    # Initialize
    settings = get_settings()
    database = Database(database_url=settings.database_url)
    proxy = OHLCVOrderbookProxy()
    
    # Get some markets
    print("1. Finding markets with OHLCV data...")
    with database.session() as session:
        from sqlalchemy import text
        result = session.execute(
            text("""
                SELECT market_id, outcome_id, COUNT(*) as bar_count
                FROM ohlcv_bars
                GROUP BY market_id, outcome_id
                HAVING COUNT(*) >= 50
                ORDER BY bar_count DESC
                LIMIT 50
            """)
        )
        markets = result.fetchall()
    
    print(f"✅ Found {len(markets)} markets (showing first 10 + summary)\n")
    
    # Test each market
    total_signals = 0
    signal_breakdown = {'reversion': 0, 'momentum': 0, 'both': 0}
    
    for i, (market_id, outcome_id, bar_count) in enumerate(markets, 1):
        # Show details for first 10 only
        show_details = (i <= 10)
        
        if show_details:
            print(f"{i}. Testing {market_id[:20]}... ({bar_count} bars)")
        elif i % 10 == 0:
            print(f"   ... processed {i}/{len(markets)} markets ...")
        
        # Get bars
        with database.session() as session:
            ohlcv_repo = OHLCVBarRepository(session)
            bar_models = ohlcv_repo.get_recent(
                market_id=market_id,
                outcome_id=outcome_id,
                limit=100,
            )
            
            # Convert to domain models
            bars = []
            for model in bar_models:
                bar = OHLCVBar(
                    market_id=model.market_id,
                    outcome_id=model.outcome_id,
                    timestamp=model.timestamp,
                    timeframe=Timeframe(model.timeframe) if model.timeframe else Timeframe.MINUTE_5,
                    open=model.open,
                    high=model.high,
                    low=model.low,
                    close=model.close,
                    volume=model.volume,
                )
                bars.append(bar)
        
        # Generate proxy metrics
        metrics = proxy.get_metrics(market_id, outcome_id, bars)
        
        if not metrics:
            if show_details:
                print(f"   ❌ No metrics (insufficient data)")
            continue
        
        if show_details:
            print(f"   ✅ Proxy metrics generated:")
            print(f"      Confidence: {metrics.confidence:.0%}")
            print(f"      Spread: {metrics.spread_percentage:.2f}%")
            print(f"      Buy pressure: {metrics.estimated_buy_pressure:.0%}")
            print(f"      Volume ratio: {metrics.volume_ratio:.2f}x")
            print(f"      Liquidity event: {'YES' if metrics.liquidity_event else 'No'}")
        
        # Generate trading signals
        signals = []
        has_reversion = False
        has_momentum = False
        
        # Signal 1: Extreme imbalance (reversion)
        if metrics.confidence > 0.4:
            imbalance = metrics.estimated_buy_pressure / (1 - metrics.estimated_buy_pressure)
            
            if imbalance > 3.0:
                signals.append(("SHORT", "reversion", "Extreme buy imbalance - expect reversion"))
                has_reversion = True
            elif imbalance < 0.33:
                signals.append(("LONG", "reversion", "Extreme sell imbalance - expect reversion"))
                has_reversion = True
            
            # Signal 2: Informed flow (momentum)
            if metrics.liquidity_event and metrics.volume_ratio > 3.0:
                if metrics.estimated_buy_pressure > 0.7:
                    signals.append(("LONG", "momentum", "Strong buying + volume spike"))
                    has_momentum = True
                elif metrics.estimated_buy_pressure < 0.3:
                    signals.append(("SHORT", "momentum", "Strong selling + volume spike"))
                    has_momentum = True
        
        if signals:
            if show_details:
                print(f"      📊 Signals generated:")
                for direction, sig_type, reason in signals:
                    print(f"         {direction} ({sig_type}): {reason}")
            total_signals += len(signals)
            
            # Track signal types
            if has_reversion and has_momentum:
                signal_breakdown['both'] += 1
            elif has_reversion:
                signal_breakdown['reversion'] += 1
            elif has_momentum:
                signal_breakdown['momentum'] += 1
        else:
            if show_details:
                print(f"      No trading signals")
        
        if show_details:
            print()
    
    # Summary
    print("=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print()
    print(f"📊 Scale Test Results:")
    print(f"   Markets Analyzed: {len(markets)}")
    print(f"   Total Signals: {total_signals}")
    print(f"   Signals/Market: {total_signals/len(markets):.2f}")
    print()
    print(f"📈 Signal Breakdown:")
    print(f"   Reversion Only: {signal_breakdown['reversion']} markets")
    print(f"   Momentum Only: {signal_breakdown['momentum']} markets")
    print(f"   Both Types: {signal_breakdown['both']} markets")
    print(f"   No Signals: {len(markets) - sum(signal_breakdown.values())} markets")
    print()
    print("✅ OHLCV Proxy: SCALED TO 50 MARKETS!")
    print()
    print("🚀 Ready for deployment:")
    print(f"   Run: python scripts/run_paper_trading.py")
    print(f"   Will monitor {len(markets)} markets continuously")
    print(f"   With full risk controls (SL/TP/position sizing)")
    print()


if __name__ == "__main__":
    try:
        demo_ohlcv_integration()
        sys.exit(0)
    except Exception as e:
        logger.exception("demo_failed", error=str(e))
        print(f"\n❌ Error: {e}")
        sys.exit(1)
