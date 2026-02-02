#!/usr/bin/env python3
"""
Backfill Progress Report

Provides comprehensive status of backfill operations and database expansion.
"""

import sys
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.data.storage import get_database
from sqlalchemy import text

def main():
    print("\n" + "="*70)
    print("BACKFILL PROGRESS REPORT")
    print("="*70)
    print(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()
    
    db = get_database()
    
    with db.session() as session:
        # 1. Overall Database Statistics
        print("1. DATABASE OVERVIEW")
        print("-" * 70)
        
        markets = session.execute(text('SELECT COUNT(*) FROM markets')).scalar()
        outcomes = session.execute(text('SELECT COUNT(*) FROM outcomes')).scalar()
        
        try:
            ohlcv_bars = session.execute(text('SELECT COUNT(*) FROM ohlcv_bars')).scalar()
            print(f"   Markets: {markets:,}")
            print(f"   Outcomes: {outcomes:,}")
            print(f"   OHLCV Bars: {ohlcv_bars:,}")
        except Exception as e:
            print(f"   Markets: {markets:,}")
            print(f"   Outcomes: {outcomes:,}")
            print(f"   OHLCV Bars: (query timeout - very large dataset)")
        
        print()
        
        # 2. OHLCV Data Breakdown
        print("2. OHLCV DATA BREAKDOWN")
        print("-" * 70)
        
        try:
            timeframes = session.execute(text('''
                SELECT timeframe, COUNT(*) as count
                FROM ohlcv_bars
                GROUP BY timeframe
                ORDER BY count DESC
            ''')).fetchall()
            
            total_bars = sum(count for _, count in timeframes)
            for tf, count in timeframes:
                pct = (count / total_bars * 100) if total_bars > 0 else 0
                print(f"   {tf:10s}: {count:>12,} bars ({pct:5.1f}%)")
            
            print(f"   {'TOTAL':10s}: {total_bars:>12,} bars")
        except Exception as e:
            print(f"   ⚠️  Query timeout: {str(e)[:60]}")
        
        print()
        
        # 3. Market Coverage
        print("3. MARKET COVERAGE")
        print("-" * 70)
        
        try:
            markets_with_data = session.execute(text('''
                SELECT COUNT(DISTINCT market_id) 
                FROM ohlcv_bars
                WHERE market_id IS NOT NULL
            ''')).scalar()
            
            coverage_pct = (markets_with_data / markets * 100) if markets > 0 else 0
            print(f"   Markets with OHLCV data: {markets_with_data:,} / {markets:,} ({coverage_pct:.1f}%)")
            print(f"   Markets without data: {markets - markets_with_data:,} ({100 - coverage_pct:.1f}%)")
        except Exception as e:
            print(f"   ⚠️  Query timeout: {str(e)[:60]}")
        
        print()
        
        # 4. Recent Activity
        print("4. RECENT ACTIVITY (Last 30 minutes)")
        print("-" * 70)
        
        try:
            recent_bars = session.execute(text('''
                SELECT COUNT(*) FROM ohlcv_bars 
                WHERE created_at > NOW() - INTERVAL '30 minutes'
            ''')).scalar()
            print(f"   OHLCV bars created: {recent_bars:,}")
        except:
            print(f"   Recent bars: (query timeout)")
        
        try:
            recent_markets = session.execute(text('''
                SELECT COUNT(*) FROM markets 
                WHERE created_at > NOW() - INTERVAL '30 minutes'
            ''')).scalar()
            if recent_markets > 0:
                print(f"   New markets discovered: {recent_markets:,}")
            else:
                print(f"   New markets discovered: 0")
        except:
            pass
        
        print()
        
        # 5. Condition ID Migration Status
        print("5. CONDITION ID MIGRATION STATUS")
        print("-" * 70)
        
        try:
            with_condition_id = session.execute(text('''
                SELECT COUNT(*) FROM markets WHERE condition_id IS NOT NULL
            ''')).scalar()
            without_condition_id = session.execute(text('''
                SELECT COUNT(*) FROM markets 
                WHERE condition_id IS NULL AND id NOT LIKE '0x%'
            ''')).scalar()
            
            print(f"   Markets with condition_id: {with_condition_id:,} ({with_condition_id/markets*100:.1f}%)")
            print(f"   Markets needing condition_id: {without_condition_id:,} ({without_condition_id/markets*100:.1f}%)")
            
            if without_condition_id > 0:
                print(f"\n   📋 To populate condition_id:")
                print(f"      python3 scripts/fix_market_id_mismatch.py --update-markets --limit 1000")
        except Exception as e:
            print(f"   ⚠️  Query error: {str(e)[:60]}")
        
        print()
        
        # 6. Process Status
        print("6. BACKFILL PROCESS STATUS")
        print("-" * 70)
        
        import subprocess
        ps_output = subprocess.run(['ps', 'aux'], capture_output=True, text=True)
        backfill_processes = [l for l in ps_output.stdout.split('\n') 
                            if 'backfill' in l.lower() and 'python' in l.lower() 
                            and 'grep' not in l.lower()]
        
        if backfill_processes:
            print(f"   ✅ {len(backfill_processes)} backfill processes running")
            for line in backfill_processes[:5]:
                parts = line.split()
                if len(parts) > 10:
                    cmd = ' '.join(parts[10:15])
                    print(f"      - {cmd[:60]}...")
        else:
            print(f"   ⚠️  No backfill processes currently running")
            print(f"   To restart: python3 scripts/run_all_backfills_parallel.py --max-workers 6")
        
        print()
        
        # 7. Summary
        print("="*70)
        print("SUMMARY")
        print("="*70)
        
        if markets_with_data > 20000:
            print("✅ EXCELLENT: Database has extensive OHLCV coverage")
        elif markets_with_data > 10000:
            print("✅ GOOD: Database has substantial OHLCV coverage")
        elif markets_with_data > 1000:
            print("⚠️  MODERATE: Database has some OHLCV coverage")
        else:
            print("❌ LIMITED: Database needs more OHLCV data")
        
        if not backfill_processes:
            print("⚠️  No active backfill processes - consider restarting")
        else:
            print("✅ Backfill processes are running")
        
        print("="*70)
        print()

if __name__ == "__main__":
    main()
