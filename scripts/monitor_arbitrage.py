#!/usr/bin/env python3
"""
Monitor Cross-Platform Arbitrage Opportunities.

This script continuously monitors Kalshi (via DeltaBase) and Polymarket
to find arbitrage opportunities and generate trading signals.

Usage:
    # One-time scan
    python scripts/monitor_arbitrage.py --scan
    
    # Continuous monitoring
    python scripts/monitor_arbitrage.py --monitor --interval 60
    
    # With signal filtering
    python scripts/monitor_arbitrage.py --monitor --min-edge 5.0 --min-confidence 0.7
"""

import asyncio
import sys
import os
from pathlib import Path
from datetime import datetime
from decimal import Decimal
import argparse
from typing import List
import json

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / 'src'))

from polytrader.data.alternative.polymarket_client import PolymarketCLOBClient
from polytrader.strategy.arbitrage_signals import (
    ArbitrageSignalGenerator,
    ArbitrageSignal,
    SignalStrength,
    SignalType,
)
from polytrader.core.logging import get_logger
import psycopg2
import psycopg2.extras

logger = get_logger(__name__)


class ArbitrageMonitor:
    """Monitor and generate arbitrage signals."""
    
    def __init__(
        self,
        polymarket_client: PolymarketCLOBClient,
        db_connection,
        signal_generator: ArbitrageSignalGenerator,
    ):
        self.poly = polymarket_client
        self.db = db_connection
        self.signal_gen = signal_generator
    
    async def scan_opportunities(self) -> List[ArbitrageSignal]:
        """
        Scan all matched markets for arbitrage opportunities.
        
        Returns:
            List of trading signals
        """
        # Get all active market matches
        cursor = self.db.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        
        cursor.execute("""
            SELECT 
                id,
                polymarket_market_id,
                platform_market_id as kalshi_ticker,
                latest_kalshi_data
            FROM cross_platform_markets
            WHERE 
                is_active = true
                AND platform = 'kalshi'
                AND latest_kalshi_data IS NOT NULL
        """)
        
        matches = cursor.fetchall()
        cursor.close()
        
        print(f"\n🔍 Scanning {len(matches)} market matches...\n")
        
        signals = []
        
        for match in matches:
            try:
                signal = await self._check_market(match)
                if signal:
                    signals.append(signal)
            except Exception as e:
                logger.error(
                    "market_check_failed",
                    market_id=match['polymarket_market_id'],
                    error=str(e)
                )
        
        return signals
    
    async def _check_market(self, match: dict) -> Optional[ArbitrageSignal]:
        """Check a single market for arbitrage opportunity."""
        
        # Parse Kalshi data from latest_kalshi_data JSON
        kalshi_data = match.get('latest_kalshi_data')
        if isinstance(kalshi_data, str):
            kalshi_data = json.loads(kalshi_data)
        
        if not kalshi_data:
            return None
        
        # Get Kalshi price
        kalshi_yes_price = kalshi_data.get('yes_price')
        if kalshi_yes_price is None:
            return None
        
        kalshi_price = Decimal(str(kalshi_yes_price))
        
        # Get Polymarket orderbook
        polymarket_id = match['polymarket_market_id']
        
        try:
            # First get outcome_id (assuming binary market with one outcome)
            market_data = await self.poly.get_market(polymarket_id)
            if not market_data or 'tokens' not in market_data:
                return None
            
            # Get first token (YES token)
            token_id = market_data['tokens'][0]['token_id']
            
            # Get orderbook
            orderbook = await self.poly.get_orderbook(polymarket_id, token_id)
            if not orderbook:
                return None
            
            # Extract best bid/ask
            bids = orderbook.get('bids', [])
            asks = orderbook.get('asks', [])
            
            if not bids or not asks:
                return None
            
            best_bid = Decimal(str(bids[0]['price']))
            best_ask = Decimal(str(asks[0]['price']))
            
            # Calculate liquidity
            bid_liquidity = sum(Decimal(str(b['size'])) * Decimal(str(b['price'])) for b in bids[:5])
            ask_liquidity = sum(Decimal(str(a['size'])) * Decimal(str(a['price'])) for a in asks[:5])
            total_liquidity = bid_liquidity + ask_liquidity
            
            # Get time to close
            close_time_str = kalshi_data.get('close_time')
            if close_time_str:
                try:
                    close_time = datetime.fromisoformat(close_time_str.replace('Z', '+00:00'))
                    time_to_close = int((close_time - datetime.utcnow()).total_seconds())
                except:
                    time_to_close = None
            else:
                time_to_close = None
            
            # Generate signal
            signal = self.signal_gen.generate_signal(
                market_match_id=str(match['id']),
                polymarket_market_id=polymarket_id,
                kalshi_ticker=match['kalshi_ticker'],
                kalshi_price=kalshi_price,
                polymarket_bid=best_bid,
                polymarket_ask=best_ask,
                polymarket_liquidity=total_liquidity,
                time_to_close=time_to_close,
            )
            
            return signal
            
        except Exception as e:
            logger.debug(
                "polymarket_fetch_failed",
                market_id=polymarket_id,
                error=str(e)
            )
            return None
    
    def display_signals(self, signals: List[ArbitrageSignal]):
        """Display signals in a nice format."""
        if not signals:
            print("✅ No arbitrage opportunities found")
            print("   (This is normal - arbitrage is rare!)")
            return
        
        print(f"\n🎯 Found {len(signals)} arbitrage opportunities!\n")
        print("=" * 100)
        
        for i, signal in enumerate(signals, 1):
            strength_emoji = {
                SignalStrength.STRONG: "🔥",
                SignalStrength.MEDIUM: "⚡",
                SignalStrength.WEAK: "💡",
            }.get(signal.signal_strength, "")
            
            action_emoji = "📈" if signal.signal_type == SignalType.BUY else "📉"
            
            print(f"\n{strength_emoji} Signal #{i}: {signal.signal_type.value.upper()} on Polymarket")
            print(f"{action_emoji} Ticker: {signal.kalshi_ticker}")
            print(f"   Edge: {float(signal.estimated_edge):.2f}% after fees")
            print(f"   Confidence: {signal.confidence_score:.1%}")
            print(f"   Spread: {float(signal.spread_pct):.2f}%")
            print(f"   Kalshi: ${float(signal.kalshi_price):.3f}")
            print(f"   Polymarket: ${float(signal.polymarket_price):.3f}")
            if signal.polymarket_liquidity:
                print(f"   Liquidity: ${float(signal.polymarket_liquidity):,.0f}")
            if signal.max_position_size:
                print(f"   Suggested size: ${float(signal.max_position_size):,.0f}")
            print(f"   Reason: {signal.reason}")
            print("-" * 100)
    
    def save_signals(self, signals: List[ArbitrageSignal], filepath: str):
        """Save signals to JSON file."""
        output = []
        for signal in signals:
            output.append({
                'timestamp': signal.timestamp.isoformat(),
                'kalshi_ticker': signal.kalshi_ticker,
                'polymarket_id': signal.polymarket_market_id,
                'signal_type': signal.signal_type.value,
                'signal_strength': signal.signal_strength.value,
                'edge': float(signal.estimated_edge),
                'confidence': signal.confidence_score,
                'spread_pct': float(signal.spread_pct),
                'kalshi_price': float(signal.kalshi_price),
                'polymarket_price': float(signal.polymarket_price),
                'reason': signal.reason,
            })
        
        with open(filepath, 'w') as f:
            json.dump(output, f, indent=2)
        
        print(f"\n💾 Saved {len(signals)} signals to {filepath}")


async def main():
    parser = argparse.ArgumentParser(
        description="Monitor cross-platform arbitrage opportunities",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Single scan
  python scripts/monitor_arbitrage.py --scan
  
  # Continuous monitoring (every 60 seconds)
  python scripts/monitor_arbitrage.py --monitor --interval 60
  
  # Filter for high-quality signals only
  python scripts/monitor_arbitrage.py --scan --min-edge 5.0 --min-confidence 0.7
  
  # Save to file
  python scripts/monitor_arbitrage.py --scan --output signals.json
        """
    )
    
    parser.add_argument('--scan', action='store_true', help='Run single scan')
    parser.add_argument('--monitor', action='store_true', help='Continuous monitoring')
    parser.add_argument('--interval', type=int, default=60, help='Monitoring interval in seconds')
    parser.add_argument('--min-edge', type=float, default=2.0, help='Minimum edge after fees (%)')
    parser.add_argument('--min-confidence', type=float, default=0.6, help='Minimum confidence (0-1)')
    parser.add_argument('--min-strength', choices=['weak', 'medium', 'strong'], help='Minimum signal strength')
    parser.add_argument('--output', type=str, help='Save signals to JSON file')
    
    args = parser.parse_args()
    
    if not args.scan and not args.monitor:
        parser.error("Either --scan or --monitor is required")
    
    print("=" * 100)
    print("🎯 Arbitrage Opportunity Monitor")
    print("=" * 100)
    print(f"\n⚙️  Configuration:")
    print(f"   • Minimum edge: {args.min_edge}%")
    print(f"   • Minimum confidence: {args.min_confidence}")
    if args.min_strength:
        print(f"   • Minimum strength: {args.min_strength}")
    
    # Initialize clients
    poly_client = PolymarketCLOBClient()
    
    # Database connection
    db_url = os.getenv('DATABASE_URL')
    if not db_url:
        print("\n❌ DATABASE_URL not set")
        print("Set it with: export DATABASE_URL=postgresql://...")
        return
    
    try:
        db_conn = psycopg2.connect(db_url)
        print("✅ Database connected")
    except Exception as e:
        print(f"❌ Database connection failed: {e}")
        return
    
    # Initialize signal generator
    signal_gen = ArbitrageSignalGenerator(
        min_spread_pct=5.0,
        min_edge_after_fees=args.min_edge,
        min_confidence=args.min_confidence,
    )
    
    # Initialize monitor
    monitor = ArbitrageMonitor(poly_client, db_conn, signal_gen)
    
    try:
        if args.scan:
            # Single scan
            signals = await monitor.scan_opportunities()
            
            # Filter if needed
            if args.min_strength:
                strength_map = {
                    'weak': SignalStrength.WEAK,
                    'medium': SignalStrength.MEDIUM,
                    'strong': SignalStrength.STRONG,
                }
                signals = signal_gen.filter_signals(
                    signals,
                    min_strength=strength_map[args.min_strength]
                )
            
            monitor.display_signals(signals)
            
            if args.output and signals:
                monitor.save_signals(signals, args.output)
        
        elif args.monitor:
            # Continuous monitoring
            print(f"\n🔄 Starting continuous monitoring (interval: {args.interval}s)")
            print("Press Ctrl+C to stop\n")
            
            try:
                while True:
                    print(f"\n⏰ {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC")
                    
                    signals = await monitor.scan_opportunities()
                    
                    if args.min_strength:
                        strength_map = {
                            'weak': SignalStrength.WEAK,
                            'medium': SignalStrength.MEDIUM,
                            'strong': SignalStrength.STRONG,
                        }
                        signals = signal_gen.filter_signals(
                            signals,
                            min_strength=strength_map[args.min_strength]
                        )
                    
                    monitor.display_signals(signals)
                    
                    if args.output and signals:
                        monitor.save_signals(signals, args.output)
                    
                    print(f"\n⏳ Next scan in {args.interval} seconds...")
                    await asyncio.sleep(args.interval)
                    
            except KeyboardInterrupt:
                print("\n\n🛑 Monitoring stopped")
    
    finally:
        await poly_client.close()
        db_conn.close()
        print("\n" + "=" * 100)
        print("✅ Done!")
        print("=" * 100)


if __name__ == '__main__':
    asyncio.run(main())
