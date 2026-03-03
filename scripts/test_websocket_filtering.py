#!/usr/bin/env python3
"""
Test WebSocket topic filtering across different Polygon RPC providers.

This script tests whether providers support server-side topic filtering
for eth_subscribe "logs" subscriptions, which is critical for reducing
credit/CU consumption.

Usage:
    # Named providers (API key)
    python scripts/test_websocket_filtering.py --provider infura --api-key YOUR_KEY
    python scripts/test_websocket_filtering.py --provider alchemy --api-key YOUR_KEY
    python scripts/test_websocket_filtering.py --provider ankr --api-key YOUR_KEY
    python scripts/test_websocket_filtering.py --provider blast --api-key YOUR_KEY

    # Custom endpoint (any provider)
    python scripts/test_websocket_filtering.py --provider custom --endpoint wss://your-provider.com/ws/KEY

    # Test multiple providers sequentially
    python scripts/test_websocket_filtering.py --provider infura --api-key KEY1 --also alchemy:KEY2 --also custom:wss://...
"""

import asyncio
import argparse
import json
import sys
from datetime import datetime
from typing import Dict, List, Optional, Tuple

try:
    import websockets
except ImportError:
    print("ERROR: websockets library not found. Install with: pip install websockets")
    sys.exit(1)


# Provider WebSocket endpoint templates
PROVIDERS = {
    "ankr": "wss://rpc.ankr.com/polygon/ws/{api_key}",
    "blast": "wss://polygon-mainnet.blastapi.io/{api_key}",
    "chainstack": "{endpoint}",  # Account-specific URL
    "custom": "{endpoint}",  # Any arbitrary wss:// URL
    "drpc": "wss://polygon.drpc.org/ws/{api_key}",
    "infura": "wss://polygon-mainnet.infura.io/ws/v3/{api_key}",
    "alchemy": "wss://polygon-mainnet.g.alchemy.com/v2/{api_key}",
    "quicknode": "{endpoint}",  # Full endpoint provided by user
}

# Providers that require --endpoint instead of --api-key
ENDPOINT_PROVIDERS = {"quicknode", "chainstack", "custom"}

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
            raise ValueError(f"Unknown provider: {self.provider}. Available: {', '.join(sorted(PROVIDERS))}")

        if self.provider in ENDPOINT_PROVIDERS:
            if not self.endpoint:
                raise ValueError(f"{self.provider} requires --endpoint parameter (full wss:// URL)")
            return self.endpoint
        else:
            if not self.api_key:
                raise ValueError(f"{self.provider} requires --api-key parameter")
            return PROVIDERS[self.provider].format(api_key=self.api_key)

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

        # Mask API key in display
        display_url = ws_url
        if self.api_key and self.api_key in display_url:
            display_url = display_url.replace(self.api_key, self.api_key[:8] + "...")

        print(f"\n{'='*60}")
        print(f"Testing provider: {self.provider}")
        print(f"WebSocket URL: {display_url}")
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
                print(f"  Addresses: {CTF_EXCHANGE_CURRENT[:10]}..., {CTF_EXCHANGE_LEGACY[:10]}...")
                print(f"  Topic filter: {ORDER_FILLED_TOPIC[:20]}... (OrderFilled)")
                await ws.send(json.dumps(subscribe_msg))

                # Wait for subscription confirmation
                response = await ws.recv()
                response_data = json.loads(response)

                if "result" in response_data:
                    subscription_id = response_data["result"]
                    print(f"[{self._timestamp()}] Subscription confirmed: {subscription_id}")
                elif "error" in response_data:
                    print(f"[{self._timestamp()}] Subscription error: {response_data['error']}")
                    return self._build_results(success=False, error=str(response_data['error']),
                                               duration=duration_seconds)
                else:
                    print(f"[{self._timestamp()}] Unexpected response: {response_data}")

                # Listen for events
                print(f"\n[{self._timestamp()}] Listening for events for {duration_seconds}s...")
                print(f"  (If topic filtering works: only OrderFilled events, ~5-15/min)")
                print(f"  (If broken: all CTF Exchange events, 100+/min)\n")

                start_time = asyncio.get_event_loop().time()
                end_time = start_time + duration_seconds

                while asyncio.get_event_loop().time() < end_time:
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=5.0)
                        await self._handle_event(msg)
                    except asyncio.TimeoutError:
                        # No events in 5 seconds, that's fine
                        elapsed = asyncio.get_event_loop().time() - start_time
                        remaining = duration_seconds - elapsed
                        if remaining > 10 and self.events_received == 0:
                            print(f"[{self._timestamp()}] ... waiting ({remaining:.0f}s remaining, 0 events so far)")
                        continue
                    except Exception as e:
                        print(f"[{self._timestamp()}] Error receiving event: {e}")

                # Test complete
                actual_duration = asyncio.get_event_loop().time() - start_time
                return self._build_results(success=True, duration=actual_duration)

        except Exception as e:
            print(f"\n[{self._timestamp()}] WebSocket connection failed: {e}")
            return self._build_results(success=False, error=str(e), duration=duration_seconds)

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
                status = "OrderFilled"
            else:
                self.other_events += 1
                status = f"OTHER ({event_topic[:16]}...)"

            # Print every 10th event, or all "other" events
            if self.events_received % 10 == 0 or event_topic != ORDER_FILLED_TOPIC:
                marker = "+" if event_topic == ORDER_FILLED_TOPIC else "!"
                print(f"[{self._timestamp()}] [{marker}] Event #{self.events_received}: {status} "
                      f"(filled={self.order_filled_events}, other={self.other_events})")

        except Exception as e:
            print(f"[{self._timestamp()}] Error parsing event: {e}")

    def _build_results(self, success: bool, error: Optional[str] = None, duration: float = 60) -> Dict:
        """Build test results dictionary."""
        if success and self.events_received > 0:
            filtering_works = (self.other_events == 0)
        elif success and self.events_received == 0:
            filtering_works = None  # Unknown - no events received
        else:
            filtering_works = None

        # Scale to per-minute rate based on actual duration
        events_per_minute = (self.events_received / duration * 60) if duration > 0 else 0

        return {
            "provider": self.provider,
            "success": success,
            "error": error,
            "filtering_works": filtering_works,
            "events_received": self.events_received,
            "order_filled_count": self.order_filled_events,
            "other_events_count": self.other_events,
            "unique_topics": list(self.event_topics),
            "events_per_minute": round(events_per_minute, 1),
            "test_duration_seconds": round(duration, 1),
        }

    def print_results(self, results: Dict) -> None:
        """Print formatted test results."""
        print(f"\n{'='*60}")
        print(f"TEST RESULTS - {results['provider'].upper()}")
        print(f"{'='*60}\n")

        if not results["success"]:
            print(f"FAILED: {results['error']}")
            return

        epm = results["events_per_minute"]
        dur = results["test_duration_seconds"]
        print(f"Duration:      {dur}s")
        print(f"Events total:  {results['events_received']}")
        print(f"  OrderFilled: {results['order_filled_count']}")
        print(f"  Other:       {results['other_events_count']}")
        print(f"Unique topics: {len(results['unique_topics'])}")
        print(f"Rate:          {epm} events/min")

        print(f"\n{'-'*60}")

        filtering_status = results["filtering_works"]
        if filtering_status is True:
            print("VERDICT: TOPIC FILTERING WORKS")
            print("  All events received were OrderFilled events.")
            print("  This provider is suitable for production use.")
            print(f"\n  Projected daily events: ~{int(epm * 60 * 24):,}")
            # Infura credit estimation
            blocks_per_day = 43_200  # ~2s blocks
            print(f"  Infura credit cost: ~{int(epm * 60 * 24 * 300 / epm if epm > 0 else 0):,}/day "
                  f"(at 300 credits/block)")
        elif filtering_status is False:
            print("VERDICT: TOPIC FILTERING BROKEN")
            print(f"  Received {results['other_events_count']} non-OrderFilled events.")
            print(f"  Provider sends ALL contract events regardless of topic filter.")
            if results['unique_topics']:
                print(f"\n  Non-OrderFilled topics seen:")
                for t in results['unique_topics']:
                    marker = "OrderFilled" if t == ORDER_FILLED_TOPIC else "OTHER"
                    print(f"    [{marker}] {t}")
        else:
            print("VERDICT: UNKNOWN")
            print("  No events received during test period.")
            print("  Try running for longer (--duration 120) or check connectivity.")

        print(f"{'='*60}\n")

    @staticmethod
    def _timestamp() -> str:
        """Get current timestamp string."""
        return datetime.now().strftime("%H:%M:%S")


def parse_also_arg(value: str) -> Tuple[str, str]:
    """Parse --also argument in format 'provider:key_or_endpoint'."""
    if ":" not in value:
        raise argparse.ArgumentTypeError(f"Expected format 'provider:key_or_endpoint', got '{value}'")
    provider, credential = value.split(":", 1)
    if provider not in PROVIDERS:
        raise argparse.ArgumentTypeError(f"Unknown provider '{provider}'. Available: {', '.join(sorted(PROVIDERS))}")
    return (provider, credential)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Test WebSocket topic filtering for Polygon RPC providers",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Test Infura
  %(prog)s --provider infura --api-key YOUR_KEY

  # Test with custom endpoint (any provider)
  %(prog)s --provider custom --endpoint wss://your-provider.com/ws/KEY

  # Test multiple providers
  %(prog)s --provider infura --api-key KEY1 --also alchemy:KEY2 --also custom:wss://other.com/ws

Supported providers: """ + ", ".join(sorted(PROVIDERS.keys()))
    )
    parser.add_argument(
        "--provider",
        required=True,
        choices=sorted(PROVIDERS.keys()),
        help="RPC provider to test"
    )
    parser.add_argument(
        "--api-key",
        help="API key for provider (not needed for custom/quicknode/chainstack)"
    )
    parser.add_argument(
        "--endpoint",
        help="Full WebSocket endpoint URL (for custom/quicknode/chainstack)"
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=60,
        help="Test duration in seconds per provider (default: 60)"
    )
    parser.add_argument(
        "--also",
        action="append",
        type=parse_also_arg,
        metavar="PROVIDER:KEY_OR_ENDPOINT",
        help="Test additional providers (can be repeated). Format: provider:api_key or custom:wss://url"
    )

    args = parser.parse_args()

    # Build list of providers to test
    providers_to_test: List[Tuple[str, Optional[str], Optional[str]]] = []

    # Primary provider
    providers_to_test.append((args.provider, args.api_key, args.endpoint))

    # Additional providers from --also
    if args.also:
        for provider, credential in args.also:
            if provider in ENDPOINT_PROVIDERS:
                providers_to_test.append((provider, None, credential))
            else:
                providers_to_test.append((provider, credential, None))

    all_results = []

    for provider, api_key, endpoint in providers_to_test:
        tester = WebSocketTester(
            provider=provider,
            api_key=api_key,
            endpoint=endpoint,
        )

        try:
            results = asyncio.run(tester.test_filtering(duration_seconds=args.duration))
            tester.print_results(results)
            all_results.append(results)
        except KeyboardInterrupt:
            print("\n\nTest interrupted by user")
            break

    # Summary if multiple providers tested
    if len(all_results) > 1:
        print(f"\n{'='*60}")
        print("SUMMARY")
        print(f"{'='*60}\n")
        for r in all_results:
            status = {True: "WORKS", False: "BROKEN", None: "UNKNOWN"}[r["filtering_works"]]
            print(f"  {r['provider']:12s}  {status:8s}  "
                  f"({r['events_received']} events, {r['order_filled_count']} filled, {r['other_events_count']} other)")
        print()

    # Exit code based on primary provider results
    if not all_results:
        sys.exit(1)

    primary = all_results[0]
    if not primary["success"]:
        sys.exit(1)  # Connection failed
    elif primary["filtering_works"] is False:
        sys.exit(2)  # Filtering broken
    elif primary["filtering_works"] is None:
        sys.exit(3)  # Unknown (no events)
    else:
        sys.exit(0)  # Success!


if __name__ == "__main__":
    main()
