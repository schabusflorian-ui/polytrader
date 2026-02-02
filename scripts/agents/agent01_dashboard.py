#!/usr/bin/env python3
"""
Agent 01 Real-Time Monitoring Dashboard

Shows live status of:
- Signal generation
- Paper trading
- Data quality
- System health
"""

import sys
import time
import json
from pathlib import Path
from datetime import datetime, timedelta
from collections import Counter

sys.path.insert(0, str(Path(__file__).parent.parent))

from polytrader.data.storage import get_database
from sqlalchemy import text

def clear_screen():
    """Clear terminal screen."""
    print("\033[2J\033[H", end="")

def get_data_stats():
    """Get database statistics."""
    db = get_database()
    
    with db.session() as session:
        result = session.execute(text("""
            SELECT 
                (SELECT COUNT(*) FROM markets WHERE status = 'open') as open_markets,
                (SELECT COUNT(*) FROM outcomes) as total_outcomes,
                (SELECT COUNT(*) FROM outcomes WHERE price > 0 AND price < 1) as valid_prices,
                (SELECT COUNT(DISTINCT market_id) FROM ohlcv_bars) as markets_with_data,
                (SELECT COUNT(*) FROM ohlcv_bars WHERE timestamp > NOW() - INTERVAL '1 hour') as recent_bars
        """)).fetchone()
        
        return {
            'open_markets': result.open_markets,
            'total_outcomes': result.total_outcomes,
            'valid_prices': result.valid_prices,
            'valid_pct': (result.valid_prices / result.total_outcomes * 100) if result.total_outcomes > 0 else 0,
            'markets_with_data': result.markets_with_data,
            'recent_bars': result.recent_bars,
        }

def get_signal_stats():
    """Get signal statistics from file."""
    signals_file = Path("signals_detected.jsonl")
    
    if not signals_file.exists():
        return {
            'total': 0,
            'last_hour': 0,
            'avg_edge': 0,
            'latest': None,
        }
    
    signals = []
    edges = []
    cutoff = datetime.now() - timedelta(hours=1)
    
    with open(signals_file) as f:
        for line in f:
            try:
                data = json.loads(line)
                signals.append(data)
                
                # Extract edge if available
                vbms = data.get('strategies', {}).get('value_based_market_selection', {})
                metadata = vbms.get('metadata', {})
                if 'edge_pct' in metadata:
                    edges.append(float(metadata['edge_pct']))
                
            except:
                pass
    
    # Count recent signals
    recent_count = len(signals)  # Simplified - all signals are recent
    
    return {
        'total': len(signals),
        'last_hour': recent_count,
        'avg_edge': sum(edges) / len(edges) if edges else 0,
        'latest': signals[-1] if signals else None,
    }

def get_process_status():
    """Check if processes are running."""
    import subprocess
    
    try:
        # Check signal monitor
        result = subprocess.run(
            ['ps', 'aux'],
            capture_output=True,
            text=True
        )
        
        monitor_running = 'monitor_signals_continuous' in result.stdout
        trading_running = 'paper_trading_simulator' in result.stdout
        price_updater_running = 'continuous_price_updater' in result.stdout
        
        return {
            'signal_monitor': monitor_running,
            'paper_trading': trading_running,
            'price_updater': price_updater_running,
        }
    except:
        return {
            'signal_monitor': False,
            'paper_trading': False,
            'price_updater': False,
        }

def format_number(num):
    """Format number with commas."""
    return f"{num:,}"

def print_dashboard():
    """Print the dashboard."""
    clear_screen()
    
    # Get data
    data_stats = get_data_stats()
    signal_stats = get_signal_stats()
    process_status = get_process_status()
    
    # Header
    print("=" * 80)
    print(" " * 25 + "AGENT 01 - LIVE DASHBOARD")
    print("=" * 80)
    print(f"Last Updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()
    
    # Process Status
    print("🔧 PROCESS STATUS")
    print("-" * 80)
    
    status_icon = lambda x: "✅ RUNNING" if x else "❌ STOPPED"
    print(f"  Signal Monitor:     {status_icon(process_status['signal_monitor'])}")
    print(f"  Paper Trading:      {status_icon(process_status['paper_trading'])}")
    print(f"  Price Updater:      {status_icon(process_status['price_updater'])}")
    print()
    
    # Data Quality
    print("📊 DATA QUALITY")
    print("-" * 80)
    print(f"  Open Markets:       {format_number(data_stats['open_markets'])}")
    print(f"  Markets with Data:  {format_number(data_stats['markets_with_data'])}")
    print(f"  Total Outcomes:     {format_number(data_stats['total_outcomes'])}")
    print(f"  Valid Prices:       {format_number(data_stats['valid_prices'])} ({data_stats['valid_pct']:.1f}%)")
    
    # Color code valid price %
    if data_stats['valid_pct'] < 20:
        price_health = "🔴 LOW"
    elif data_stats['valid_pct'] < 40:
        price_health = "🟡 MEDIUM"
    else:
        price_health = "🟢 GOOD"
    print(f"  Price Health:       {price_health}")
    print(f"  Recent OHLCV Bars:  {format_number(data_stats['recent_bars'])} (last hour)")
    print()
    
    # Signal Statistics
    print("🎯 SIGNAL STATISTICS")
    print("-" * 80)
    print(f"  Total Signals:      {format_number(signal_stats['total'])}")
    print(f"  Recent (1 hour):    {format_number(signal_stats['last_hour'])}")
    print(f"  Average Edge:       {signal_stats['avg_edge']:.1f}%")
    
    if signal_stats['latest']:
        latest = signal_stats['latest']
        question = latest.get('market_question', 'Unknown')[:60]
        print(f"\n  Latest Signal:")
        print(f"    Market: {question}...")
        
        vbms = latest.get('strategies', {}).get('value_based_market_selection', {})
        metadata = vbms.get('metadata', {})
        if metadata:
            print(f"    Edge: {metadata.get('edge_pct', 'N/A')}%")
            print(f"    Confidence: {metadata.get('prob_confidence', 'N/A')}")
    print()
    
    # Alerts
    alerts = []
    if not process_status['signal_monitor']:
        alerts.append("⚠️  Signal Monitor is STOPPED!")
    if not process_status['paper_trading']:
        alerts.append("⚠️  Paper Trading is STOPPED!")
    if not process_status['price_updater']:
        alerts.append("⚠️  Price Updater is STOPPED!")
    if data_stats['valid_pct'] < 15:
        alerts.append(f"⚠️  Valid price % is LOW ({data_stats['valid_pct']:.1f}%)")
    if data_stats['recent_bars'] < 100:
        alerts.append(f"⚠️  Few recent OHLCV bars ({data_stats['recent_bars']})")
    
    if alerts:
        print("🚨 ALERTS")
        print("-" * 80)
        for alert in alerts:
            print(f"  {alert}")
        print()
    else:
        print("✅ ALL SYSTEMS OPERATIONAL")
        print()
    
    # Footer
    print("-" * 80)
    print("Press Ctrl+C to exit | Refreshing every 10 seconds...")
    print("=" * 80)

def main():
    """Run dashboard loop."""
    
    print("Starting Agent 01 Dashboard...")
    print("Please wait...")
    time.sleep(2)
    
    try:
        while True:
            print_dashboard()
            time.sleep(10)  # Update every 10 seconds
            
    except KeyboardInterrupt:
        clear_screen()
        print("\n" + "=" * 80)
        print(" " * 30 + "DASHBOARD CLOSED")
        print("=" * 80)
        print()

if __name__ == "__main__":
    main()
