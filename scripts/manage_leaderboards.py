#!/usr/bin/env python3
"""
Leaderboard Management Script

Updates and queries performance leaderboards to identify successful traders.

Features:
- Calculate rankings across 6 dimensions
- Generate composite scores
- Export top performers
- Track ranking changes over time

Run with: python scripts/manage_leaderboards.py
"""

import sys
from pathlib import Path
from datetime import datetime, timedelta

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.data.storage import get_database
from polytrader.core.logging import get_logger
from sqlalchemy import text

logger = get_logger(__name__)


def update_all_leaderboards(database):
    """
    Update all performance leaderboards.
    
    This should be run daily to keep rankings current.
    """
    print("=" * 80)
    print("📊 UPDATING LEADERBOARDS")
    print("=" * 80)
    print()
    
    print("⚠️  Note: This requires async context")
    print("   Use PerformanceRanker directly in your application:")
    print()
    print("   from polytrader.analytics.factors.performance_ranker import PerformanceRanker")
    print("   ranker = PerformanceRanker(session)")
    print("   await ranker.calculate_all_trader_rankings()")
    print()
    print("   For now, showing current leaderboard data...")
    print()


def show_leaderboard(database, ranking_type: str, limit: int = 20):
    """
    Display a specific leaderboard.
    """
    print("=" * 80)
    print(f"🏆 {ranking_type.upper().replace('_', ' ')} LEADERBOARD")
    print("=" * 80)
    print()
    
    with database.session() as session:
        query = text("""
            SELECT 
                tpr.rank,
                tpr.trader_id,
                tpr.score,
                tpr.percentile,
                tp.total_pnl,
                tp.win_rate,
                tp.total_volume_traded,
                tp.trader_tier
            FROM trader_performance_rankings tpr
            JOIN trader_profiles tp ON tpr.trader_id = tp.trader_id
            WHERE tpr.ranking_type = :ranking_type
              AND tpr.calculated_date = CURRENT_DATE
            ORDER BY tpr.rank ASC
            LIMIT :limit
        """)
        
        result = session.execute(query, {
            "ranking_type": ranking_type,
            "limit": limit
        })
        rows = result.fetchall()
        
        if not rows:
            print("⚠️  No data available for today")
            print("   Run PerformanceRanker.calculate_all_trader_rankings() first")
            print()
            return
        
        print(f"{'Rank':<6} {'Trader':<15} {'Score':<15} {'Percentile':<12} {'Tier':<12}")
        print("-" * 80)
        
        for row in rows:
            print(f"{row.rank:<6} "
                  f"{row.trader_id[:13]}... "
                  f"{row.score:<15.2f} "
                  f"{row.percentile:<12.1f}% "
                  f"{row.trader_tier:<12}")
        
        print()


def show_composite_leaderboard(database, limit: int = 20):
    """
    Display the composite performance leaderboard.
    """
    print("=" * 80)
    print("🌟 COMPOSITE PERFORMANCE LEADERBOARD")
    print("=" * 80)
    print()
    
    with database.session() as session:
        query = text("""
            SELECT 
                tcs.trader_id,
                tcs.composite_score,
                tcs.pnl_score,
                tcs.winrate_score,
                tcs.roi_score,
                tcs.consistency_score,
                tcs.volume_score,
                tp.total_pnl,
                tp.win_rate,
                tp.total_volume_traded,
                tp.trader_tier
            FROM trader_composite_scores tcs
            JOIN trader_profiles tp ON tcs.trader_id = tp.trader_id
            ORDER BY tcs.composite_score DESC
            LIMIT :limit
        """)
        
        result = session.execute(query, {"limit": limit})
        rows = result.fetchall()
        
        if not rows:
            print("⚠️  No composite scores calculated yet")
            print("   Run PerformanceRanker.calculate_all_trader_rankings() first")
            print()
            return
        
        print(f"{'#':<4} {'Trader':<15} {'Score':<8} {'P&L':<12} {'Win%':<8} {'Tier':<12}")
        print("-" * 80)
        
        for i, row in enumerate(rows, 1):
            print(f"{i:<4} "
                  f"{row.trader_id[:13]}... "
                  f"{row.composite_score:<8.3f} "
                  f"${row.total_pnl:<11,.0f} "
                  f"{row.win_rate * 100:<7.1f}% "
                  f"{row.trader_tier:<12}")
        
        print()
        
        # Show breakdown for top trader
        if rows:
            top = rows[0]
            print("🎯 TOP PERFORMER BREAKDOWN:")
            print(f"   Trader: {top.trader_id}")
            print(f"   Composite Score: {top.composite_score:.3f}")
            print(f"   - P&L Score: {top.pnl_score:.1f}%")
            print(f"   - Win Rate Score: {top.winrate_score:.1f}%")
            print(f"   - ROI Score: {top.roi_score:.1f}%")
            print(f"   - Consistency Score: {top.consistency_score:.1f}%")
            print(f"   - Volume Score: {top.volume_score:.1f}%")
            print()


def export_top_performers(database, output_file: str = "top_performers.txt", limit: int = 100):
    """
    Export top performers to a file for whale tracking.
    """
    print("=" * 80)
    print("💾 EXPORTING TOP PERFORMERS")
    print("=" * 80)
    print()
    
    with database.session() as session:
        query = text("""
            SELECT 
                tcs.trader_id,
                tcs.composite_score,
                tp.total_pnl,
                tp.win_rate,
                tp.total_volume_traded,
                tp.trader_tier,
                tp.total_trades
            FROM trader_composite_scores tcs
            JOIN trader_profiles tp ON tcs.trader_id = tp.trader_id
            WHERE tp.total_trades >= 10
              AND tp.api_last_updated > NOW() - INTERVAL '7 days'
            ORDER BY tcs.composite_score DESC
            LIMIT :limit
        """)
        
        result = session.execute(query, {"limit": limit})
        rows = result.fetchall()
        
        if not rows:
            print("⚠️  No data to export")
            return
        
        # Write to file
        with open(output_file, 'w') as f:
            f.write(f"# Top {limit} Performers - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write("# Address, Composite Score, Total P&L, Win Rate, Volume, Tier, Trades\n")
            f.write("#" * 100 + "\n\n")
            
            for row in rows:
                f.write(f"{row.trader_id},{row.composite_score:.4f},"
                       f"{row.total_pnl},{row.win_rate:.4f},"
                       f"{row.total_volume_traded},{row.trader_tier},"
                       f"{row.total_trades}\n")
        
        print(f"✅ Exported {len(rows)} performers to {output_file}")
        print()


def analyze_ranking_changes(database, days_back: int = 7):
    """
    Analyze how rankings have changed over time.
    """
    print("=" * 80)
    print(f"📈 RANKING CHANGES (Last {days_back} days)")
    print("=" * 80)
    print()
    
    with database.session() as session:
        query = text("""
            WITH latest AS (
                SELECT trader_id, ranking_type, rank
                FROM trader_performance_rankings
                WHERE calculated_date = CURRENT_DATE
            ),
            previous AS (
                SELECT trader_id, ranking_type, rank
                FROM trader_performance_rankings
                WHERE calculated_date = CURRENT_DATE - INTERVAL ':days days'
            )
            SELECT 
                l.trader_id,
                l.ranking_type,
                l.rank as current_rank,
                p.rank as previous_rank,
                (p.rank - l.rank) as rank_change
            FROM latest l
            LEFT JOIN previous p 
                ON l.trader_id = p.trader_id 
                AND l.ranking_type = p.ranking_type
            WHERE p.rank IS NOT NULL
              AND ABS(p.rank - l.rank) >= 5  -- Significant changes only
            ORDER BY ABS(p.rank - l.rank) DESC
            LIMIT 20
        """)
        
        result = session.execute(query, {"days": days_back})
        rows = result.fetchall()
        
        if not rows:
            print("⚠️  No significant ranking changes detected")
            print()
            return
        
        print(f"{'Trader':<15} {'Category':<15} {'Old':<8} {'New':<8} {'Change':<10}")
        print("-" * 80)
        
        for row in rows:
            change_emoji = "📈" if row.rank_change > 0 else "📉"
            print(f"{row.trader_id[:13]}... "
                  f"{row.ranking_type:<15} "
                  f"#{row.previous_rank:<7} "
                  f"#{row.current_rank:<7} "
                  f"{change_emoji} {abs(row.rank_change):<8}")
        
        print()


def main():
    """Main entry point."""
    print()
    print("🏆" * 40)
    print("LEADERBOARD MANAGEMENT")
    print("🏆" * 40)
    print()
    
    database = get_database()
    
    # Show all leaderboards
    ranking_types = ['total_pnl', 'win_rate', 'roi', 'consistency', 'volume']
    
    for ranking_type in ranking_types:
        try:
            show_leaderboard(database, ranking_type, limit=10)
        except Exception as e:
            print(f"⚠️  Could not show {ranking_type} leaderboard: {e}")
            print()
    
    # Show composite leaderboard
    try:
        show_composite_leaderboard(database, limit=20)
    except Exception as e:
        print(f"⚠️  Could not show composite leaderboard: {e}")
        print()
    
    # Export top performers
    try:
        export_top_performers(database, limit=100)
    except Exception as e:
        print(f"⚠️  Could not export: {e}")
        print()
    
    # Analyze ranking changes
    try:
        analyze_ranking_changes(database, days_back=7)
    except Exception as e:
        print(f"⚠️  Could not analyze changes: {e}")
        print()
    
    print("=" * 80)
    print("✨ Leaderboard analysis complete!")
    print()
    print("📝 Next Steps:")
    print("   1. Update rankings daily:")
    print("      from polytrader.analytics.factors.performance_ranker import PerformanceRanker")
    print("      ranker = PerformanceRanker(session)")
    print("      await ranker.calculate_all_trader_rankings()")
    print()
    print("   2. Use top performers as whales:")
    print("      cat top_performers.txt | head -20")
    print()
    print("   3. Track ranking changes for insider detection")
    print("=" * 80)
    print()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️  Analysis interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
