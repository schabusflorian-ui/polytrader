#!/usr/bin/env python3
"""
Monitor progress toward goal of 150,000 markets with OHLCV data.

Usage:
    python scripts/monitor_goal_progress.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.data.storage import get_database
from sqlalchemy import text

GOAL_MARKETS_WITH_DATA = 150000


def main():
    """Monitor progress toward goal."""
    db = get_database()
    
    with db.session() as session:
        # Current totals
        markets_total = session.execute(text('SELECT COUNT(*) FROM markets')).scalar()
        markets_with_data = session.execute(text('''
            SELECT COUNT(DISTINCT market_id) FROM ohlcv_bars WHERE market_id IS NOT NULL
        ''')).scalar()
        ohlcv_bars = session.execute(text('SELECT COUNT(*) FROM ohlcv_bars')).scalar()
        
        # Calculate progress
        progress_pct = (markets_with_data / GOAL_MARKETS_WITH_DATA * 100) if GOAL_MARKETS_WITH_DATA > 0 else 0
        remaining = max(0, GOAL_MARKETS_WITH_DATA - markets_with_data)
        
        # Estimate total markets needed (assuming ~30% will have data)
        coverage_rate = (markets_with_data / markets_total * 100) if markets_total > 0 else 0
        estimated_total_needed = int(GOAL_MARKETS_WITH_DATA / (coverage_rate / 100)) if coverage_rate > 0 else GOAL_MARKETS_WITH_DATA * 3
        markets_to_discover = max(0, estimated_total_needed - markets_total)
        
        # Recent activity
        recent_markets = session.execute(text('''
            SELECT COUNT(*) FROM markets 
            WHERE created_at > NOW() - INTERVAL '1 hour'
        ''')).scalar()
        
        recent_bars = session.execute(text('''
            SELECT COUNT(*) FROM ohlcv_bars 
            WHERE created_at > NOW() - INTERVAL '1 hour'
        ''')).scalar()
        
        print("\n" + "="*70)
        print("GOAL PROGRESS MONITOR: 150,000 Markets with OHLCV Data")
        print("="*70)
        print(f"\n📊 Current Status:")
        print(f"   Markets with data: {markets_with_data:,} / {GOAL_MARKETS_WITH_DATA:,} ({progress_pct:.1f}%)")
        print(f"   Total markets: {markets_total:,}")
        print(f"   OHLCV bars: {ohlcv_bars:,}")
        print(f"   Coverage rate: {coverage_rate:.1f}%")
        
        print(f"\n🎯 Goal Progress:")
        print(f"   Remaining: {remaining:,} markets with data needed")
        print(f"   Estimated total markets needed: ~{estimated_total_needed:,}")
        print(f"   Markets to discover: ~{markets_to_discover:,}")
        
        print(f"\n📈 Recent Activity (Last Hour):")
        print(f"   New markets: {recent_markets:,}")
        print(f"   New OHLCV bars: {recent_bars:,}")
        
        # Progress bar
        bar_length = 50
        filled = int(bar_length * progress_pct / 100)
        bar = "█" * filled + "░" * (bar_length - filled)
        print(f"\n   Progress: [{bar}] {progress_pct:.1f}%")
        
        if progress_pct >= 100:
            print(f"\n✅ GOAL ACHIEVED! {markets_with_data:,} markets with data")
        elif progress_pct >= 90:
            print(f"\n🎉 Almost there! {remaining:,} markets remaining")
        elif progress_pct >= 50:
            print(f"\n📊 Good progress! {remaining:,} markets remaining")
        else:
            print(f"\n🚀 Building up... {remaining:,} markets remaining")
        
        print("="*70)
        print()


if __name__ == "__main__":
    main()
