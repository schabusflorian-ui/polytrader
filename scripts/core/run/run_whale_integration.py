#!/usr/bin/env python3
"""
Unified Whale Integration Script

This script provides a single entry point for all whale-related operations:
1. Discover whales from Subgraph
2. Sync with external leaderboards  
3. Start real-time monitoring
4. Generate smart money signals

Usage:
    # Discover and save new whales
    python scripts/run_whale_integration.py discover --limit 500
    
    # Sync with leaderboards
    python scripts/run_whale_integration.py sync-leaderboards
    
    # Start real-time monitoring (runs continuously)
    python scripts/run_whale_integration.py monitor
    
    # Get whale signals for trading
    python scripts/run_whale_integration.py get-signals
    
    # Full pipeline (discover + sync + monitor)
    python scripts/run_whale_integration.py full
"""

import argparse
import asyncio
import sys
from decimal import Decimal
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.analytics.whale_integration import WhaleIntegrationManager

setup_logging()
logger = get_logger(__name__)


async def discover_whales(manager: WhaleIntegrationManager, args):
    """Discover whales from Subgraph."""
    print(f"\n{'='*70}")
    print("WHALE DISCOVERY FROM SUBGRAPH")
    print(f"{'='*70}\n")
    
    count = await manager.discover_and_save_whales(
        limit=args.limit,
        min_pnl=Decimal(str(args.min_pnl)),
        min_trades=args.min_trades
    )
    
    print(f"\n✅ Discovered and saved {count} whales\n")
    
    # Show top 10
    top_whales = await manager.get_top_whales(limit=10)
    
    if top_whales:
        print(f"{'='*70}")
        print("TOP 10 WHALES")
        print(f"{'='*70}")
        print(f"{'Rank':<6} {'Address':<44} {'Score':<8} {'Win%':<8} {'PnL':<12}")
        print(f"{'-'*70}")
        
        for i, whale in enumerate(top_whales, 1):
            print(
                f"{i:<6} {whale['address'][:42]:<44} "
                f"{whale['quality_score']:>6.3f}   "
                f"{whale['win_rate']*100:>5.1f}%  "
                f"${whale['total_pnl']:>10,.0f}"
            )
        
        print(f"{'='*70}\n")


async def sync_leaderboards(manager: WhaleIntegrationManager, args):
    """Sync with external leaderboards."""
    print(f"\n{'='*70}")
    print("SYNCING EXTERNAL LEADERBOARDS")
    print(f"{'='*70}\n")
    
    counts = await manager.sync_leaderboards()
    
    print(f"✅ Leaderboard sync complete:")
    print(f"   Polywhaler: {counts['polywhaler']} whales")
    print(f"   Official: {counts['official']} whales")
    print(f"   Curated: {counts['curated']} whales")
    print(f"   Total: {sum(counts.values())} whales\n")


async def start_monitoring(manager: WhaleIntegrationManager, args):
    """Start real-time whale monitoring."""
    print(f"\n{'='*70}")
    print("STARTING REAL-TIME WHALE MONITORING")
    print(f"{'='*70}")
    print(f"Check Interval: {args.interval} seconds")
    print(f"Logging to: logs/whale_monitor.log")
    print(f"Press Ctrl+C to stop")
    print(f"{'='*70}\n")
    
    try:
        await manager.start_real_time_monitoring(
            check_interval_seconds=args.interval
        )
    except KeyboardInterrupt:
        print("\n\n⚠️  Monitoring stopped by user\n")


async def get_signals(manager: WhaleIntegrationManager, args):
    """Get current whale signals."""
    print(f"\n{'='*70}")
    print("CURRENT WHALE SIGNALS")
    print(f"{'='*70}\n")
    
    # Get recent whale activity from database
    with manager.database.session() as session:
        from polytrader.data.storage.repositories.trader_repository import TraderRepository
        trader_repo = TraderRepository(session)
        
        # Get recent alerts (last 24 hours)
        alerts = await trader_repo.get_recent_whale_alerts(hours=24, limit=100)
        
        if not alerts:
            print("⚠️  No recent whale activity (last 24 hours)")
            print("   Run discovery first: python scripts/run_whale_integration.py discover\n")
            return
        
        print(f"📊 Found {len(alerts)} whale moves in last 24 hours\n")
        
        # Group by market
        market_activity = {}
        for alert in alerts:
            market_id = alert.market_id
            if market_id not in market_activity:
                market_activity[market_id] = []
            market_activity[market_id].append(alert)
        
        # Show top markets with whale consensus
        print("🎯 Markets with Strong Whale Consensus:\n")
        
        for i, (market_id, alerts) in enumerate(
            sorted(
                market_activity.items(),
                key=lambda x: len(x[1]),
                reverse=True
            )[:20], 1
        ):
            print(f"{i}. Market: {market_id[:40]}...")
            print(f"   Whale moves: {len(alerts)}")
            
            # Calculate consensus
            buy_signals = sum(1 for a in alerts if a.change_usd > 0)
            sell_signals = sum(1 for a in alerts if a.change_usd < 0)
            
            if buy_signals > sell_signals * 1.5:
                print(f"   🟢 STRONG BUY: {buy_signals} buys vs {sell_signals} sells")
            elif buy_signals > sell_signals:
                print(f"   🟢 BUY: {buy_signals} buys vs {sell_signals} sells")
            elif sell_signals > buy_signals * 1.5:
                print(f"   🔴 STRONG SELL: {sell_signals} sells vs {buy_signals} buys")
            elif sell_signals > buy_signals:
                print(f"   🔴 SELL: {sell_signals} sells vs {buy_signals} buys")
            else:
                print(f"   ⚪ NEUTRAL: {buy_signals} buys, {sell_signals} sells")
            
            total_usd = sum(abs(a.change_usd) for a in alerts)
            print(f"   💰 Volume: ${total_usd:,.0f}\n")
    
    print(f"{'='*70}\n")


async def run_full_pipeline(manager: WhaleIntegrationManager, args):
    """Run complete whale pipeline."""
    print(f"\n{'='*70}")
    print("FULL WHALE INTELLIGENCE PIPELINE")
    print(f"{'='*70}\n")
    
    # Step 1: Discover whales
    print("Step 1/3: Discovering whales from Subgraph...")
    count = await manager.discover_and_save_whales(
        limit=args.limit,
        min_pnl=Decimal(str(args.min_pnl)),
        min_trades=args.min_trades
    )
    print(f"✓ Discovered {count} whales\n")
    
    # Step 2: Sync leaderboards
    print("Step 2/3: Syncing external leaderboards...")
    counts = await manager.sync_leaderboards()
    print(f"✓ Synced {sum(counts.values())} whales from leaderboards\n")
    
    # Step 3: Get current signals
    print("Step 3/3: Generating smart money signals...")
    await get_signals(manager, args)
    
    print(f"{'='*70}")
    print("PIPELINE COMPLETE")
    print(f"{'='*70}\n")
    
    if args.monitor:
        print("Starting continuous monitoring...\n")
        await start_monitoring(manager, args)


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Unified whale intelligence system",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Command to run")
    
    # Discover command
    discover_parser = subparsers.add_parser("discover", help="Discover whales from Subgraph")
    discover_parser.add_argument("--limit", type=int, default=500, help="Max whales to discover")
    discover_parser.add_argument("--min-pnl", type=float, default=5000, help="Min P&L in USD")
    discover_parser.add_argument("--min-trades", type=int, default=50, help="Min trade count")
    
    # Sync command
    sync_parser = subparsers.add_parser("sync-leaderboards", help="Sync external leaderboards")
    
    # Monitor command
    monitor_parser = subparsers.add_parser("monitor", help="Start real-time monitoring")
    monitor_parser.add_argument("--interval", type=int, default=300, help="Check interval (seconds)")
    
    # Signals command
    signals_parser = subparsers.add_parser("get-signals", help="Get current whale signals")
    
    # Full pipeline
    full_parser = subparsers.add_parser("full", help="Run full pipeline (discover + sync + signals)")
    full_parser.add_argument("--limit", type=int, default=500, help="Max whales to discover")
    full_parser.add_argument("--min-pnl", type=float, default=5000, help="Min P&L in USD")
    full_parser.add_argument("--min-trades", type=int, default=50, help="Min trade count")
    full_parser.add_argument("--monitor", action="store_true", help="Start monitoring after pipeline")
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        sys.exit(1)
    
    # Initialize manager
    database = get_database()
    manager = WhaleIntegrationManager(database)
    
    try:
        if args.command == "discover":
            await discover_whales(manager, args)
        elif args.command == "sync-leaderboards":
            await sync_leaderboards(manager, args)
        elif args.command == "monitor":
            await start_monitoring(manager, args)
        elif args.command == "get-signals":
            await get_signals(manager, args)
        elif args.command == "full":
            await run_full_pipeline(manager, args)
    
    except KeyboardInterrupt:
        print("\n\n⚠️  Operation interrupted by user\n")
        sys.exit(1)
    except Exception as e:
        logger.error("whale_integration_error", error=str(e), exc_info=True)
        print(f"\n❌ Error: {e}\n")
        sys.exit(1)
    finally:
        await manager.close()


if __name__ == "__main__":
    asyncio.run(main())
