#!/usr/bin/env python3
"""Get real-time smart money signals from whale consensus."""
import asyncio
from datetime import datetime
from src.polytrader.data.storage.database import DatabaseManager
from src.polytrader.analytics.whale_monitor import WhalePositionMonitor
from src.polytrader.analytics.smart_money_signals import SmartMoneySignalGenerator

async def get_current_signals():
    """Get current smart money signals based on whale activity."""
    db = DatabaseManager()
    
    print(f"\n{'='*70}")
    print(f"SMART MONEY SIGNALS - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*70}\n")
    
    # Initialize whale monitor
    monitor = WhalePositionMonitor(db)
    signal_gen = SmartMoneySignalGenerator(db)
    
    # Check for recent whale alerts
    async with db.async_session() as session:
        from src.polytrader.data.storage.repositories.trader_repository import TraderRepository
        trader_repo = TraderRepository(session)
        
        # Get recent whale alerts (last 24 hours)
        alerts = await trader_repo.get_recent_whale_alerts(hours=24, limit=20)
        
        if not alerts:
            print("⚠️  No recent whale activity (last 24 hours)")
            print("   Run whale discovery first: python scripts/discover_whales.py")
            return
        
        print(f"📊 Found {len(alerts)} whale moves in last 24 hours\n")
        
        # Group by market
        market_activity = {}
        for alert in alerts:
            market_id = alert.market_id
            if market_id not in market_activity:
                market_activity[market_id] = []
            market_activity[market_id].append(alert)
        
        # Show markets with whale consensus
        print("🎯 Markets with Strong Whale Consensus:\n")
        
        for market_id, alerts in sorted(
            market_activity.items(), 
            key=lambda x: len(x[1]), 
            reverse=True
        )[:10]:
            print(f"Market: {market_id[:30]}...")
            print(f"  Whale moves: {len(alerts)}")
            
            # Calculate consensus direction
            buy_signals = sum(1 for a in alerts if a.change_usd > 0)
            sell_signals = sum(1 for a in alerts if a.change_usd < 0)
            
            if buy_signals > sell_signals:
                print(f"  🟢 BULLISH: {buy_signals} buys vs {sell_signals} sells")
            elif sell_signals > buy_signals:
                print(f"  🔴 BEARISH: {sell_signals} sells vs {buy_signals} buys")
            else:
                print(f"  ⚪ NEUTRAL: {buy_signals} buys, {sell_signals} sells")
            
            total_usd = sum(abs(a.change_usd) for a in alerts)
            print(f"  💰 Total volume: ${total_usd:,.0f}\n")
    
    print(f"{'='*70}\n")

if __name__ == "__main__":
    asyncio.run(get_current_signals())
