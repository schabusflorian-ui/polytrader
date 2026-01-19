#!/usr/bin/env python3
"""
Automated Whale Discovery Script

Discovers whales from multiple sources:
1. Orderbook snapshots (large makers)
2. High performers from our database
3. API scanning of active markets
4. External leaderboard scraping (future)

Run hourly with: python scripts/discover_whales_auto.py
"""

import sys
from pathlib import Path
from decimal import Decimal

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.data.storage import get_database
from polytrader.data.polymarket.data_client import DataClient
from polytrader.analytics.factors.curated_whales import get_whale_manager
from polytrader.core.logging import get_logger
from sqlalchemy import text

logger = get_logger(__name__)


def discover_whales_from_orderbook(database, min_order_size: Decimal = Decimal("5000")):
    """
    Discover whales from orderbook snapshots.
    
    Finds makers who place large orders (potential whales).
    """
    print("=" * 80)
    print("🔍 METHOD 1: ORDERBOOK DISCOVERY")
    print("=" * 80)
    print()
    
    discovered = []
    
    with database.session() as session:
        # Find unique maker addresses with large orders
        query = text("""
            SELECT DISTINCT
                maker_address,
                COUNT(*) as order_count,
                AVG(size) as avg_order_size,
                MAX(size) as max_order_size
            FROM orderbook_snapshots
            WHERE maker_address IS NOT NULL
              AND size >= :min_size
              AND timestamp > NOW() - INTERVAL '7 days'
            GROUP BY maker_address
            HAVING COUNT(*) >= 5  -- At least 5 large orders
            ORDER BY avg_order_size DESC
            LIMIT 50
        """)
        
        result = session.execute(query, {"min_size": float(min_order_size)})
        rows = result.fetchall()
        
        print(f"Found {len(rows)} potential whales from orderbook")
        
        for row in rows[:10]:  # Show top 10
            print(f"  📊 {row.maker_address[:10]}... "
                  f"Orders: {row.order_count}, "
                  f"Avg Size: ${row.avg_order_size:,.0f}")
            discovered.append({
                'address': row.maker_address,
                'source': 'orderbook',
                'order_count': row.order_count,
                'avg_size': row.avg_order_size
            })
    
    print()
    return discovered


def discover_high_performers_from_trades(database, min_win_rate: float = 0.60, min_trades: int = 20):
    """
    Discover successful traders from our trade history.
    
    Finds traders with high win rates and significant trading activity.
    """
    print("=" * 80)
    print("🏆 METHOD 2: HIGH PERFORMER DISCOVERY")
    print("=" * 80)
    print()
    
    discovered = []
    
    with database.session() as session:
        # Find traders with good performance in our database
        query = text("""
            SELECT 
                trader_id,
                total_trades,
                win_rate,
                total_pnl,
                total_volume_traded,
                trader_tier
            FROM trader_profiles
            WHERE total_trades >= :min_trades
              AND win_rate >= :min_win_rate
              AND api_last_updated > NOW() - INTERVAL '30 days'
            ORDER BY total_pnl DESC
            LIMIT 50
        """)
        
        result = session.execute(query, {
            "min_trades": min_trades,
            "min_win_rate": min_win_rate
        })
        rows = result.fetchall()
        
        print(f"Found {len(rows)} high performers from database")
        
        for row in rows[:10]:  # Show top 10
            print(f"  🌟 {row.trader_id[:10]}... "
                  f"Win Rate: {row.win_rate * 100:.1f}%, "
                  f"P&L: ${row.total_pnl:,.0f}, "
                  f"Tier: {row.trader_tier}")
            discovered.append({
                'address': row.trader_id,
                'source': 'high_performer',
                'win_rate': float(row.win_rate),
                'pnl': float(row.total_pnl)
            })
    
    print()
    return discovered


def discover_whales_from_active_markets(data_client: DataClient, database, top_n_markets: int = 10):
    """
    Discover whales by scanning active markets for large position holders.
    
    Strategy:
    1. Get top N most active markets
    2. For each market, check who has large positions
    3. Profile those addresses
    """
    print("=" * 80)
    print("🎯 METHOD 3: ACTIVE MARKET SCANNING")
    print("=" * 80)
    print()
    
    discovered = []
    
    with database.session() as session:
        # Get most active markets
        query = text("""
            SELECT DISTINCT market_id, question, volume_24h
            FROM markets
            WHERE status = 'active'
              AND volume_24h > 10000
            ORDER BY volume_24h DESC
            LIMIT :limit
        """)
        
        result = session.execute(query, {"limit": top_n_markets})
        markets = result.fetchall()
        
        print(f"Scanning {len(markets)} active markets for large position holders")
        print()
        
        # Note: This requires market-level position data from the API
        # For now, we'll document the strategy
        print("⚠️  Market scanning requires additional API endpoints")
        print("   Strategy: Query market participants via /trades or /events")
        print("   Implementation: Coming soon")
        print()
    
    return discovered


def discover_from_leaderboards(database):
    """
    Discover whales from performance leaderboards.
    
    Uses our own leaderboard rankings to identify top performers.
    """
    print("=" * 80)
    print("📊 METHOD 4: LEADERBOARD DISCOVERY")
    print("=" * 80)
    print()
    
    discovered = []
    
    with database.session() as session:
        # Get top performers from leaderboards
        query = text("""
            SELECT DISTINCT
                tpr.trader_id,
                tpr.ranking_type,
                tpr.rank,
                tpr.score,
                tp.total_pnl,
                tp.win_rate,
                tp.trader_tier
            FROM trader_performance_rankings tpr
            JOIN trader_profiles tp ON tpr.trader_id = tp.trader_id
            WHERE tpr.calculated_date = CURRENT_DATE
              AND tpr.rank <= 20  -- Top 20 in any category
            GROUP BY tpr.trader_id, tpr.ranking_type, tpr.rank, 
                     tpr.score, tp.total_pnl, tp.win_rate, tp.trader_tier
            ORDER BY tpr.rank ASC
        """)
        
        result = session.execute(query)
        rows = result.fetchall()
        
        print(f"Found {len(rows)} traders in top 20 leaderboards")
        
        # Group by trader
        traders = {}
        for row in rows:
            if row.trader_id not in traders:
                traders[row.trader_id] = {
                    'address': row.trader_id,
                    'rankings': [],
                    'pnl': float(row.total_pnl),
                    'win_rate': float(row.win_rate),
                    'tier': row.trader_tier
                }
            traders[row.trader_id]['rankings'].append(
                f"{row.ranking_type} (#{row.rank})"
            )
        
        for trader_id, data in list(traders.items())[:10]:  # Show top 10
            print(f"  🏅 {trader_id[:10]}... "
                  f"Rankings: {len(data['rankings'])}, "
                  f"P&L: ${data['pnl']:,.0f}, "
                  f"Tier: {data['tier']}")
            discovered.append({
                'address': trader_id,
                'source': 'leaderboard',
                'rankings': data['rankings'],
                'pnl': data['pnl']
            })
    
    print()
    return discovered


def add_to_whale_list(discovered_whales: list):
    """
    Add discovered whales to the curated list.
    """
    print("=" * 80)
    print("💾 ADDING TO WHALE LIST")
    print("=" * 80)
    print()
    
    manager = get_whale_manager()
    added = 0
    skipped = 0
    
    for whale in discovered_whales:
        address = whale['address']
        source = whale.get('source', 'unknown')
        
        # Check if already exists
        existing_whales = manager.get_all_whales()
        if any(w['address'].lower() == address.lower() for w in existing_whales):
            skipped += 1
            continue
        
        # Add to curated list
        category = "known_whale"
        if whale.get('win_rate', 0) > 0.65:
            category = "high_performer"
        elif whale.get('rankings'):
            category = "high_performer"
        
        manager.add_whale(
            address=address,
            name=f"Discovered from {source}",
            source=source,
            category=category
        )
        added += 1
        print(f"  ✅ Added: {address[:10]}... (source: {source})")
    
    print()
    print(f"✅ Added: {added} new whales")
    print(f"⏭️  Skipped: {skipped} (already tracked)")
    print()
    
    return added


def main():
    """Main entry point for automated whale discovery."""
    print()
    print("🐋" * 40)
    print("AUTOMATED WHALE DISCOVERY")
    print("🐋" * 40)
    print()
    
    database = get_database()
    data_client = DataClient()
    
    all_discovered = []
    
    # Method 1: Orderbook discovery
    try:
        orderbook_whales = discover_whales_from_orderbook(database, min_order_size=Decimal("5000"))
        all_discovered.extend(orderbook_whales)
    except Exception as e:
        print(f"⚠️  Orderbook discovery failed: {e}")
        print()
    
    # Method 2: High performer discovery
    try:
        high_performers = discover_high_performers_from_trades(database, min_win_rate=0.60)
        all_discovered.extend(high_performers)
    except Exception as e:
        print(f"⚠️  High performer discovery failed: {e}")
        print()
    
    # Method 3: Active market scanning (placeholder)
    try:
        market_whales = discover_whales_from_active_markets(data_client, database)
        all_discovered.extend(market_whales)
    except Exception as e:
        print(f"⚠️  Market scanning failed: {e}")
        print()
    
    # Method 4: Leaderboard discovery
    try:
        leaderboard_whales = discover_from_leaderboards(database)
        all_discovered.extend(leaderboard_whales)
    except Exception as e:
        print(f"⚠️  Leaderboard discovery failed: {e}")
        print()
    
    # Summary
    print("=" * 80)
    print("📊 DISCOVERY SUMMARY")
    print("=" * 80)
    print(f"Total whales discovered: {len(all_discovered)}")
    print()
    
    if all_discovered:
        # Add to whale list
        added = add_to_whale_list(all_discovered)
        
        # Show final count
        manager = get_whale_manager()
        counts = manager.get_whale_count()
        print("=" * 80)
        print("🐋 FINAL WHALE LIST")
        print("=" * 80)
        print(f"Known Whales: {counts['known_whales']}")
        print(f"High Performers: {counts['high_performers']}")
        print(f"Insider Suspects: {counts['insider_suspects']}")
        print(f"Total: {counts['total']}")
        print("=" * 80)
    else:
        print("⚠️  No new whales discovered")
        print("   Try adjusting thresholds or wait for more data")
    
    print()
    print("✨ Discovery complete!")
    print()
    print("📝 Next Steps:")
    print("   1. Run this script hourly: crontab -e")
    print("      0 * * * * cd /path/to/polytrader && python scripts/discover_whales_auto.py")
    print("   2. Profile new whales: python scripts/collect_whale_data.py")
    print("   3. Update leaderboards: Run PerformanceRanker.calculate_all_trader_rankings()")
    print()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️  Discovery interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
