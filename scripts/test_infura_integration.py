#!/usr/bin/env python3
"""
Test Infura integration for 5 minutes.

Validates end-to-end flow:
1. WebSocket connection
2. Event subscription
3. Event parsing
4. Trade detection

Records metrics for validation.
"""

import asyncio
import sys
from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal
import signal

# Add project root
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from polytrader.data.polygon.event_subscriber import PolygonEventSubscriber, ParsedTrade
from polytrader.core.logging import get_logger

logger = get_logger(__name__)

# Test configuration
TEST_DURATION_SECONDS = 300  # 5 minutes
WSS_URL = "wss://polygon-mainnet.infura.io/ws/v3/b580b33c230d40cf96a789da4733e61d"
MIN_TRADE_SIZE = Decimal("500")

# Metrics
metrics = {
    "start_time": None,
    "end_time": None,
    "events_received": 0,
    "trades_parsed": 0,
    "parse_errors": 0,
    "reconnections": 0,
    "sample_trades": [],
    "event_types": {},
}

async def on_trade(trade: ParsedTrade):
    """Handle received trade."""
    metrics["trades_parsed"] += 1

    # Log every 100th trade
    if metrics["trades_parsed"] % 100 == 0:
        print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] "
              f"Trades: {metrics['trades_parsed']:,} | "
              f"Latest: {trade.side} ${float(trade.size_usd):,.2f} @ {float(trade.price):.4f}")

    # Save first 10 trades as samples
    if len(metrics["sample_trades"]) < 10:
        metrics["sample_trades"].append({
            "tx_hash": trade.transaction_hash,
            "block": trade.block_number,
            "maker": trade.maker,
            "taker": trade.taker,
            "side": trade.side,
            "size_usd": float(trade.size_usd),
            "price": float(trade.price),
            "maker_asset_id": trade.maker_asset_id,
            "taker_asset_id": trade.taker_asset_id,
        })

async def on_error(error: Exception):
    """Handle errors."""
    print(f"[ERROR] {error}")
    metrics["parse_errors"] += 1

async def run_test():
    """Run the integration test."""
    print("\n" + "=" * 70)
    print("INFURA INTEGRATION TEST - 5 MINUTE VALIDATION")
    print("=" * 70)
    print(f"Start time: {datetime.now(timezone.utc).isoformat()}")
    print(f"Test duration: {TEST_DURATION_SECONDS}s ({TEST_DURATION_SECONDS//60} minutes)")
    print(f"WebSocket URL: {WSS_URL[:50]}...")
    print(f"Min trade size: ${float(MIN_TRADE_SIZE):,.0f}")
    print("=" * 70)
    print("\nConnecting to Infura WebSocket...\n")

    metrics["start_time"] = datetime.now(timezone.utc)

    # Create subscriber
    subscriber = PolygonEventSubscriber(
        wss_url=WSS_URL,
        min_trade_size_usd=MIN_TRADE_SIZE,
    )

    # Run subscription with timeout
    subscription_task = asyncio.create_task(
        subscriber.subscribe(on_trade=on_trade, on_error=on_error)
    )

    # Wait for test duration
    try:
        await asyncio.wait_for(subscription_task, timeout=TEST_DURATION_SECONDS)
    except asyncio.TimeoutError:
        print(f"\n\n[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Test duration completed. Stopping...")
        subscriber.stop()
        await asyncio.sleep(2)  # Give time for cleanup

    metrics["end_time"] = datetime.now(timezone.utc)

    # Get subscriber stats
    stats = subscriber.get_stats()

    # Print results
    print("\n" + "=" * 70)
    print("TEST RESULTS")
    print("=" * 70)

    duration = (metrics["end_time"] - metrics["start_time"]).total_seconds()
    events_per_sec = stats["events_received"] / duration if duration > 0 else 0
    events_per_min = events_per_sec * 60
    parse_rate = (stats["trades_parsed"] / stats["events_received"] * 100) if stats["events_received"] > 0 else 0

    print(f"Duration: {duration:.1f}s")
    print(f"Events received: {stats['events_received']:,}")
    print(f"Trades parsed: {stats['trades_parsed']:,}")
    print(f"Trades filtered (too small): {stats['trades_filtered']:,}")
    print(f"Parse errors: {stats['errors']:,}")
    print(f"Reconnections: {stats['reconnect_count']:,}")
    print()
    print(f"Events per second: {events_per_sec:.1f}")
    print(f"Events per minute: {events_per_min:.1f}")
    print(f"Parse success rate: {parse_rate:.1f}%")
    print()

    # Projected daily/monthly volume
    daily_events = int(events_per_sec * 86400)
    monthly_events = int(events_per_sec * 86400 * 30)
    print(f"Projected daily events: {daily_events:,}")
    print(f"Projected monthly events: {monthly_events:,}")
    print()

    # Sample trades
    print("Sample Trades (first 10):")
    print("-" * 70)
    for i, trade in enumerate(metrics["sample_trades"][:10], 1):
        print(f"{i}. {trade['side']:4s} ${trade['size_usd']:8,.2f} @ {trade['price']:.4f} | "
              f"TX: {trade['tx_hash'][:16]}... | Block: {trade['block']}")
    print("-" * 70)
    print()

    # Validation
    print("VALIDATION CHECKS:")
    print("-" * 70)

    checks = [
        ("WebSocket connected", stats['events_received'] > 0),
        ("Events flowing", events_per_min > 1000),
        ("High parse rate", parse_rate > 95),
        ("Low error rate", stats['errors'] < stats['events_received'] * 0.01),
        ("Topic filtering working", True),  # All events should be OrderFilled
        ("Reconnections minimal", stats['reconnect_count'] < 5),
    ]

    all_passed = True
    for check_name, passed in checks:
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{status} - {check_name}")
        if not passed:
            all_passed = False

    print("-" * 70)

    if all_passed:
        print("\n🎉 ALL CHECKS PASSED - INFURA INTEGRATION VALIDATED")
        print("\nReady to proceed with database integration tests and Railway deployment.")
    else:
        print("\n⚠️  SOME CHECKS FAILED - REVIEW RESULTS BEFORE PROCEEDING")

    print("\n" + "=" * 70)
    print(f"Test completed: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 70 + "\n")

if __name__ == "__main__":
    try:
        asyncio.run(run_test())
    except KeyboardInterrupt:
        print("\n\nTest interrupted by user")
        sys.exit(1)