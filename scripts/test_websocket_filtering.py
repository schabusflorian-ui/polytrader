#!/usr/bin/env python3
"""
Test WebSocket topic filtering across different Polygon RPC providers.

This script tests whether providers support server-side topic filtering
for eth_subscribe "logs" subscriptions, which is critical for reducing
Alchemy CU consumption.

Usage:
    python scripts/test_websocket_filtering.py --provider ankr --api-key YOUR_KEY
    python scripts/test_websocket_filtering.py --provider blast --api-key YOUR_KEY
    python scripts/test_websocket_filtering.py --provider quicknode --endpoint YOUR_ENDPOINT
    python scripts/test_websocket_filtering.py --provider alchemy --api-key YOUR_KEY
"""

import asyncio
import argparse
import json
import sys
from datetime import datetime
from typing import Dict, Optional

try:
    import websockets
except ImportError:
    print("ERROR: websockets library not found. Install with: pip install websockets")
    sys.exit(1)


# Provider WebSocket endpoint templates
PROVIDERS = {
    "ankr": "wss://rpc.ankr.com/polygon/ws/{api_key}",
    "blast": "wss://polygon-mainnet.blastapi.io/{api_key}",
    "quicknode": "{endpoint}",  # Full endpoint provided by user
    "infura": "wss://polygon-mainnet.infura.io/ws/v3/{api_key}",
    "alchemy": "wss://polygon-mainnet.g.alchemy.com/v2/{api_key}",
}

# CTF Exchange contract addresses
CTF_EXCHANGE_CURRENT = "0xC5d563A36AE78145C45a50134d48A1215220f80a"
CTF_EXCHANGE_LEGACY = "0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E"

# OrderFilled event topic hash
# keccak256("OrderFilled(bytes32,address,address,uint256,uint256,uint256,uint256,uint256)")
ORDER_FILLED_TOPIC = "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6"


class WebSocketTester:
    """Test WebSocket topic filtering for a provider."""

    def __init__(self, provider: str, api_key: Optional[str] = None, endpoint: Optional[str] = None):
        self.provider = provider
        self.api_key = api_key
        self.endpoint = endpoint

        # Stats
        self.events_received = 0
        self.order_filled_events = 0
        self.other_events = 0
        self.event_topics = set()

    def get_ws_url(self) -> str:
        """Construct WebSocket URL for provider."""
        if self.provider not in PROVIDERS:
            raise ValueError(f"Unknown provider: {self.provider}")

        template = PROVIDERS[self.provider]

        if self.provider == "quicknode":
            if not self.endpoint:
                raise ValueError("QuickNode requires --endpoint parameter")
            return self.endpoint
        else:
            if not self.api_key:
                raise ValueError(f"{self.provider} requires --api-key parameter")
            return template.format(api_key=self.api_key)

    async def test_filtering(self, duration_seconds: int = 60) -> Dict:
        """
        Test topic filtering for specified duration.

        Returns dict with test results including:
        - filtering_works: bool
        - events_received: int
        - order_filled_count: int
        - other_events_count: int
        - unique_topics: list
        """
        ws_url = self.get_ws_url()

        print(f"\n{'='*60}")
        print(f"Testing provider: {self.provider}")
        print(f"WebSocket URL: {ws_url[:50]}...")
        print(f"Test duration: {duration_seconds} seconds")
        print(f"{'='*60}\n")

        try:
            async with websockets.connect(ws_url) as ws:
                # Subscribe to logs with topic filter
                subscribe_msg = {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "eth_subscribe",
                    "params": [
                        "logs",
                        {
                            "address": [CTF_EXCHANGE_CURRENT, CTF_EXCHANGE_LEGACY],
                            "topics": [ORDER_FILLED_TOPIC],  # CRITICAL: Server-side topic filter
                        }
                    ]
                }

                print(f"[{self._timestamp()}] Sending subscription request...")
                print(f"  Topic filter: {ORDER_FILLED_TOPIC}")
                await ws.send(json.dumps(subscribe_msg))

                # Wait for subscription confirmation
                response = await ws.recv()
                response_data = json.loads(response)

                if "result" in response_data:
                    subscription_id = response_data["result"]
                    print(f"[{self._timestamp()}] ✅ Subscription confirmed: {subscription_id}")
                elif "error" in response_data:
                    print(f"[{self._timestamp()}] ❌ Subscription error: {response_data['error']}")
                    return self._build_results(success=False, error=str(response_data['error']))
                else:
                    print(f"[{self._timestamp()}] ⚠️  Unexpected response: {response_data}")

                # Listen for events
                print(f"\n[{self._timestamp()}] Listening for events for {duration_seconds}s...")
                print(f"  (If topic filtering works, should see <10 events per minute)")
                print(f"  (If broken, will see 100+ events per minute)\n")

                start_time = asyncio.get_event_loop().time()
                end_time = start_time + duration_seconds

                while asyncio.get_event_loop().time() < end_time:
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=5.0)
                        await self._handle_event(msg)
                    except asyncio.TimeoutError:
                        # No events in 5 seconds, that's fine
                        continue
                    except Exception as e:
                        print(f"[{self._timestamp()}] ⚠️  Error receiving event: {e}")

                # Test complete
                return self._build_results(success=True)

        except Exception as e:
            print(f"\n[{self._timestamp()}] ❌ WebSocket connection failed: {e}")
            return self._build_results(success=False, error=str(e))

    async def _handle_event(self, message: str) -> None:
        """Process a received WebSocket event."""
        try:
            data = json.loads(message)

            # Ignore non-subscription messages
            if "method" not in data or data.get("method") != "eth_subscription":
                return

            # Extract event data
            params = data.get("params", {})
            result = params.get("result", {})
            topics = result.get("topics", [])

            if not topics:
                return

            self.events_received += 1
            event_topic = topics[0]
            self.event_topics.add(event_topic)

            # Check if this is OrderFilled event
            if event_topic == ORDER_FILLED_TOPIC:
                self.order_filled_events += 1
                status = "✅ OrderFilled"
            else:
                self.other_events += 1
                status = "❌ Other event"

            # Print every 10th event, or all "other" events
            if self.events_received % 10 == 0 or event_topic != ORDER_FILLED_TOPIC:
                print(f"[{self._timestamp()}] Event #{self.events_received}: {status} (topic: {event_topic[:20]}...)")

        except Exception as e:
            print(f"[{self._timestamp()}] ⚠️  Error parsing event: {e}")

    def _build_results(self, success: bool, error: Optional[str] = None) -> Dict:
        """Build test results dictionary."""
        filtering_works = success and (self.other_events == 0) and (self.events_received > 0 or self.events_received == 0)

        # If we received 0 events, we can't tell if filtering works
        # But if we received >0 events and ALL are OrderFilled, it works
        if success and self.events_received > 0:
            filtering_works = (self.other_events == 0)
        elif success and self.events_received == 0:
            # No events received - filtering may work, but can't confirm
            filtering_works = None  # Unknown

        return {
            "provider": self.provider,
            "success": success,
            "error": error,
            "filtering_works": filtering_works,
            "events_received": self.events_received,
            "order_filled_count": self.order_filled_events,
            "other_events_count": self.other_events,
            "unique_topics": list(self.event_topics),
            "estimated_events_per_day": self.events_received * 24 * 60,  # Assuming 60s test
        }

    def print_results(self, results: Dict) -> None:
        """Print formatted test results."""
        print(f"\n{'='*60}")
        print(f"TEST RESULTS - {results['provider'].upper()}")
        print(f"{'='*60}\n")

        if not results["success"]:
            print(f"❌ Connection failed: {results['error']}")
            return

        print(f"Events received: {results['events_received']}")
        print(f"  OrderFilled events: {results['order_filled_count']}")
        print(f"  Other events: {results['other_events_count']}")
        print(f"  Unique topics: {len(results['unique_topics'])}")
        print(f"  Estimated events/day: {results['estimated_events_per_day']:,}")

        print(f"\n{'='*60}")

        filtering_status = results["filtering_works"]
        if filtering_status is True:
            print("✅ TOPIC FILTERING WORKS!")
            print("   All events received were OrderFilled events.")
            print("   This provider is suitable for production.")
        elif filtering_status is False:
            print("❌ TOPIC FILTERING BROKEN")
            print(f"   Received {results['other_events_count']} non-OrderFilled events.")
            print("   This provider will burn through credits.")
        else:
            print("⚠️  UNKNOWN - No events received in test period")
            print("   Try running test for longer duration.")

        print(f"{'='*60}\n")

        # Cost estimation
        if results['events_received'] > 0:
            daily_events = results['estimated_events_per_day']
            monthly_events = daily_events * 30

            # Estimate cost based on provider
            if filtering_status is False:
                print("📊 COST ESTIMATION (if filtering broken):")
                print(f"   Monthly events: ~{monthly_events:,}")
                print(f"   Alchemy cost: ~${monthly_events * 40 / 1_000_000:.2f}/month")
            else:
                print("📊 COST ESTIMATION:")
                print(f"   Monthly events: ~{monthly_events:,}")
                print(f"   Should be minimal (OrderFilled only)")

        print()

    @staticmethod
    def _timestamp() -> str:
        """Get current timestamp string."""
        return datetime.now().strftime("%H:%M:%S")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Test WebSocket topic filtering for Polygon RPC providers"
    )
    parser.add_argument(
        "--provider",
        required=True,
        choices=list(PROVIDERS.keys()),
        help="RPC provider to test"
    )
    parser.add_argument(
        "--api-key",
        help="API key for provider (not needed for QuickNode)"
    )
    parser.add_argument(
        "--endpoint",
        help="Full WebSocket endpoint (for QuickNode)"
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=60,
        help="Test duration in seconds (default: 60)"
    )

    args = parser.parse_args()

    # Create tester
    tester = WebSocketTester(
        provider=args.provider,
        api_key=args.api_key,
        endpoint=args.endpoint
    )

    # Run test
    try:
        results = asyncio.run(tester.test_filtering(duration_seconds=args.duration))
        tester.print_results(results)

        # Exit code based on results
        if not results["success"]:
            sys.exit(1)  # Connection failed
        elif results["filtering_works"] is False:
            sys.exit(2)  # Filtering broken
        elif results["filtering_works"] is None:
            sys.exit(3)  # Unknown (no events)
        else:
            sys.exit(0)  # Success!

    except KeyboardInterrupt:
        print("\n\nTest interrupted by user")
        sys.exit(130)


if __name__ == "__main__":
    main()
