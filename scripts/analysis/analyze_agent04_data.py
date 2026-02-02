#!/usr/bin/env python3
"""
Analyze data availability for Agent 04 (Information Edge) strategies.

Checks what data exists and what's missing for:
1. Information Asymmetry Detection
2. Whale Following
3. Information Flow Analysis
4. Predictive Order Flow
"""

from __future__ import annotations

import sys
import json
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


def analyze_historical_data():
    """Analyze available historical data files."""
    print("\n" + "=" * 80)
    print("AGENT 04 DATA AVAILABILITY ANALYSIS")
    print("=" * 80)
    
    base_dir = Path(__file__).parent.parent
    
    # Check for data files
    data_files = {
        "agent01_historical_data.json": base_dir / "agent01_historical_data.json",
        "trades_ohlcv_data.json": base_dir / "trades_ohlcv_data.json",
        "active_markets_cache.json": base_dir / "active_markets_cache.json",
    }
    
    print("\n📁 DATA FILES:")
    print("-" * 80)
    
    for name, path in data_files.items():
        if path.exists():
            size_mb = path.stat().st_size / (1024 * 1024)
            print(f"  ✅ {name:<35} {size_mb:>8.2f} MB")
        else:
            print(f"  ❌ {name:<35} NOT FOUND")
    
    # Analyze agent01 historical data
    agent01_file = data_files["agent01_historical_data.json"]
    if agent01_file.exists():
        print("\n📊 HISTORICAL DATA ANALYSIS:")
        print("-" * 80)
        
        try:
            with open(agent01_file, 'r') as f:
                data = json.load(f)
            
            print(f"  Collection Date: {data.get('collection_date', 'Unknown')}")
            print(f"  Total Trades: {data.get('trades_fetched', 0):,}")
            print(f"  Total Markets: {data.get('markets', 0):,}")
            print(f"  Interval: {data.get('interval', 'Unknown')}")
            
            # Analyze OHLCV data
            ohlcv_data = data.get('ohlcv_by_market', {})
            total_bars = sum(len(bars) for bars in ohlcv_data.values())
            print(f"\n  OHLCV Bars: {total_bars:,}")
            print(f"  Markets with OHLCV: {len(ohlcv_data):,}")
            
            # Calculate time range
            all_timestamps = []
            for market_id, bars in ohlcv_data.items():
                for bar in bars:
                    if 'timestamp' in bar:
                        all_timestamps.append(bar['timestamp'])
            
            if all_timestamps:
                earliest = datetime.fromtimestamp(min(all_timestamps))
                latest = datetime.fromtimestamp(max(all_timestamps))
                span_days = (latest - earliest).days
                
                print(f"\n  Time Range:")
                print(f"    Earliest: {earliest}")
                print(f"    Latest: {latest}")
                print(f"    Span: {span_days} days")
            
            # Analyze volume distribution
            volumes = []
            for market_id, bars in ohlcv_data.items():
                market_volume = sum(bar.get('volume', 0) for bar in bars)
                if market_volume > 0:
                    volumes.append(market_volume)
            
            if volumes:
                volumes.sort(reverse=True)
                print(f"\n  Volume Analysis:")
                print(f"    Markets with volume: {len(volumes):,}")
                print(f"    Top market volume: ${volumes[0]:,.2f}")
                print(f"    Median market volume: ${volumes[len(volumes)//2]:,.2f}")
                print(f"    Total volume: ${sum(volumes):,.2f}")
        
        except Exception as e:
            print(f"  ⚠️ Error analyzing historical data: {e}")
    
    # Check what Agent 04 needs
    print("\n" + "=" * 80)
    print("AGENT 04 DATA REQUIREMENTS")
    print("=" * 80)
    
    requirements = {
        "Information Asymmetry": {
            "required": [
                "✅ OHLCV price data (current market prices)",
                "✅ Historical market data",
                "⚠️ Whale position data (smart_money_factor)",
                "⚠️ Trader classification (trader tiers)",
                "⚠️ Flow imbalance data",
            ],
            "status": "PARTIAL - Need whale/trader data"
        },
        "Whale Following": {
            "required": [
                "✅ Market data",
                "⚠️ Whale positions & performance",
                "⚠️ Trader win rates",
                "⚠️ Flow imbalance (whale direction)",
                "⚠️ Quality factors",
            ],
            "status": "PARTIAL - Need whale performance history"
        },
        "Information Flow": {
            "required": [
                "✅ Market data",
                "⚠️ Momentum factors",
                "⚠️ Flow acceleration",
                "⚠️ Trader activity patterns",
                "⚠️ Cascade detection data",
            ],
            "status": "PARTIAL - Need flow metrics"
        },
        "Predictive Order Flow": {
            "required": [
                "✅ OHLCV data",
                "⚠️ Orderbook snapshots",
                "⚠️ Flow imbalance (whale vs retail)",
                "⚠️ Informed trading scores",
                "⚠️ Liquidity metrics",
            ],
            "status": "PARTIAL - Need orderbook data"
        },
    }
    
    for strategy, info in requirements.items():
        print(f"\n{strategy}:")
        print(f"  Status: {info['status']}")
        print(f"  Requirements:")
        for req in info['required']:
            print(f"    {req}")
    
    # Recommendations
    print("\n" + "=" * 80)
    print("📋 RECOMMENDATIONS")
    print("=" * 80)
    
    print("\n1. ✅ READY NOW - Test with Available Data:")
    print("   - Use existing OHLCV data for basic backtesting")
    print("   - Test strategy logic and risk controls")
    print("   - Validate signal generation (with mock factor scores)")
    
    print("\n2. ⚠️ ENHANCED TESTING - Need Additional Data:")
    print("   - Collect whale position snapshots")
    print("   - Build trader performance tracking")
    print("   - Calculate flow imbalance metrics")
    print("   - Generate factor scores from available data")
    
    print("\n3. 🎯 PRODUCTION READY - Full Data Pipeline:")
    print("   - Real-time whale position tracking")
    print("   - Continuous trader performance updates")
    print("   - Live order flow analysis")
    print("   - Complete factor calculation pipeline")
    
    print("\n" + "=" * 80)
    print("NEXT STEPS")
    print("=" * 80)
    
    print("\nOption A: Quick Test (Recommended)")
    print("  1. Create synthetic factor scores from OHLCV data")
    print("  2. Run backtest with mock whale/trader factors")
    print("  3. Validate strategy logic end-to-end")
    print("  4. Test risk controls")
    
    print("\nOption B: Build Data Infrastructure")
    print("  1. Implement whale position tracking")
    print("  2. Build trader performance calculator")
    print("  3. Create flow imbalance analyzer")
    print("  4. Run full backtest with real factors")
    
    print("\n" + "=" * 80)


if __name__ == "__main__":
    analyze_historical_data()
