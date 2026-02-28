#!/usr/bin/env python3
"""
Fetch Historical Data from Kalshi API.

This script fetches historical trade data and candlesticks from Kalshi
and optionally stores them in the database for analysis.

Usage:
    python scripts/fetch_kalshi_historical.py --ticker KXBTC-23DEC31-T50000 --days 7
    python scripts/fetch_kalshi_historical.py --ticker KXBTC-23DEC31-T50000 --candlesticks --interval 60
    python scripts/fetch_kalshi_historical.py --list-markets --status open
"""

import asyncio
import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Optional
import json
import argparse

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / 'src'))

from polytrader.data.alternative.kalshi_client import KalshiClient
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


async def list_markets(client: KalshiClient, status: str = "open", limit: int = 20):
    """List available Kalshi markets."""
    print(f"\n🔍 Fetching {status} markets (limit: {limit})...\n")
    
    markets = await client.get_markets(status=status, limit=limit)
    
    if not markets:
        print("❌ No markets found")
        return
    
    print(f"✅ Found {len(markets)} markets:\n")
    print(f"{'Ticker':<30} {'Title':<50} {'Volume'}")
    print("-" * 100)
    
    for market in markets:
        ticker = market.get('ticker', 'N/A')
        title = market.get('title', 'N/A')[:47] + '...' if len(market.get('title', '')) > 50 else market.get('title', 'N/A')
        volume = market.get('volume', 0)
        print(f"{ticker:<30} {title:<50} ${volume:>10,.0f}")


async def fetch_trade_history(
    client: KalshiClient,
    ticker: str,
    days: int = 7,
    save_to_file: Optional[str] = None,
):
    """Fetch historical trade data for a market."""
    end_time = datetime.now(timezone.utc)
    start_time = end_time - timedelta(days=days)
    
    print(f"\n📊 Fetching trade history for {ticker}")
    print(f"   Time range: {start_time.strftime('%Y-%m-%d %H:%M')} to {end_time.strftime('%Y-%m-%d %H:%M')} UTC")
    print(f"   ({days} days)\n")
    
    trades = await client.get_market_history(
        ticker=ticker,
        start_time=start_time,
        end_time=end_time,
    )
    
    if not trades:
        print(f"❌ No trade history found for {ticker}")
        return
    
    print(f"✅ Fetched {len(trades)} trades\n")
    
    # Display summary statistics
    if trades:
        prices = [float(t.get('yes_price', 0)) for t in trades if t.get('yes_price')]
        volumes = [float(t.get('count', 0)) for t in trades if t.get('count')]
        
        if prices:
            print("📈 Summary Statistics:")
            print(f"   • Total trades: {len(trades)}")
            print(f"   • Price range: ${min(prices):.2f} - ${max(prices):.2f}")
            print(f"   • Average price: ${sum(prices)/len(prices):.2f}")
            if volumes:
                print(f"   • Total volume: {sum(volumes):,.0f}")
        
        # Show first few trades
        print(f"\n📋 Sample trades (first 5):")
        print(f"{'Timestamp':<20} {'Price':<10} {'Count':<10} {'Side'}")
        print("-" * 60)
        for trade in trades[:5]:
            ts = datetime.fromtimestamp(trade.get('ts', 0))
            price = trade.get('yes_price', 0)
            count = trade.get('count', 0)
            side = trade.get('taker_side', 'N/A')
            print(f"{ts.strftime('%Y-%m-%d %H:%M:%S'):<20} ${price:<9.2f} {count:<10} {side}")
    
    # Save to file if requested
    if save_to_file:
        output_path = Path(save_to_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_path, 'w') as f:
            json.dump(trades, f, indent=2, default=str)
        
        print(f"\n💾 Saved {len(trades)} trades to {output_path}")


async def fetch_candlesticks(
    client: KalshiClient,
    ticker: str,
    days: int = 7,
    interval: int = 60,
    save_to_file: Optional[str] = None,
):
    """Fetch historical candlestick/OHLCV data for a market."""
    end_time = datetime.now(timezone.utc)
    start_time = end_time - timedelta(days=days)
    
    print(f"\n📊 Fetching candlestick data for {ticker}")
    print(f"   Time range: {start_time.strftime('%Y-%m-%d %H:%M')} to {end_time.strftime('%Y-%m-%d %H:%M')} UTC")
    print(f"   Interval: {interval} minutes\n")
    
    candles = await client.get_market_candlesticks(
        ticker=ticker,
        start_time=start_time,
        end_time=end_time,
        period_interval=interval,
    )
    
    if not candles:
        print(f"❌ No candlestick data found for {ticker}")
        return
    
    print(f"✅ Fetched {len(candles)} candlesticks\n")
    
    # Display summary
    if candles:
        print("📈 Summary:")
        print(f"   • Total candles: {len(candles)}")
        
        # Show first few candles
        print(f"\n📋 Sample candlesticks (first 5):")
        print(f"{'Timestamp':<20} {'Open':<8} {'High':<8} {'Low':<8} {'Close':<8} {'Volume'}")
        print("-" * 80)
        for candle in candles[:5]:
            ts = datetime.fromtimestamp(candle.get('start_ts', 0))
            open_p = candle.get('open', 0)
            high_p = candle.get('high', 0)
            low_p = candle.get('low', 0)
            close_p = candle.get('close', 0)
            volume = candle.get('volume', 0)
            print(f"{ts.strftime('%Y-%m-%d %H:%M'):<20} ${open_p:<7.2f} ${high_p:<7.2f} ${low_p:<7.2f} ${close_p:<7.2f} {volume:>8}")
    
    # Save to file if requested
    if save_to_file:
        output_path = Path(save_to_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_path, 'w') as f:
            json.dump(candles, f, indent=2, default=str)
        
        print(f"\n💾 Saved {len(candles)} candlesticks to {output_path}")


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Fetch historical data from Kalshi API",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # List open markets
  python scripts/fetch_kalshi_historical.py --list-markets
  
  # Fetch 7 days of trade history
  python scripts/fetch_kalshi_historical.py --ticker KXBTC-23DEC31-T50000 --days 7
  
  # Fetch hourly candlesticks
  python scripts/fetch_kalshi_historical.py --ticker KXBTC-23DEC31-T50000 --candlesticks --interval 60 --days 30
  
  # Save to file
  python scripts/fetch_kalshi_historical.py --ticker KXBTC-23DEC31-T50000 --save data/kalshi_history.json
        """
    )
    
    parser.add_argument('--ticker', type=str, help='Market ticker to fetch')
    parser.add_argument('--days', type=int, default=7, help='Number of days of history (default: 7)')
    parser.add_argument('--list-markets', action='store_true', help='List available markets')
    parser.add_argument('--status', type=str, default='open', choices=['open', 'closed', 'settled'], 
                       help='Market status for listing (default: open)')
    parser.add_argument('--limit', type=int, default=20, help='Limit for market listing (default: 20)')
    parser.add_argument('--candlesticks', action='store_true', help='Fetch candlestick data instead of trades')
    parser.add_argument('--interval', type=int, default=60, help='Candlestick interval in minutes (default: 60)')
    parser.add_argument('--save', type=str, help='Save data to JSON file')
    
    args = parser.parse_args()
    
    # Validate arguments
    if not args.list_markets and not args.ticker:
        parser.error("Either --list-markets or --ticker is required")
    
    print("=" * 80)
    print("📊 Kalshi Historical Data Fetcher")
    print("=" * 80)
    
    # Initialize client
    client = KalshiClient()
    
    try:
        if args.list_markets:
            await list_markets(client, status=args.status, limit=args.limit)
        
        elif args.ticker:
            if args.candlesticks:
                await fetch_candlesticks(
                    client,
                    ticker=args.ticker,
                    days=args.days,
                    interval=args.interval,
                    save_to_file=args.save,
                )
            else:
                await fetch_trade_history(
                    client,
                    ticker=args.ticker,
                    days=args.days,
                    save_to_file=args.save,
                )
        
        print("\n" + "=" * 80)
        print("✅ Done!")
        print("=" * 80)
    
    except Exception as e:
        logger.error("fetch_failed", error=str(e))
        print(f"\n❌ Error: {e}")
        sys.exit(1)
    
    finally:
        await client.close()


if __name__ == '__main__':
    asyncio.run(main())
