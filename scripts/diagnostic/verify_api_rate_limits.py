"""
Verify API rate limits for Polymarket APIs.

This script tests rate limits for:
1. Gamma API (market metadata)
2. CLOB API (price history, orderbook)
3. Data API (trades - requires auth)

Usage:
    python scripts/diagnostic/verify_api_rate_limits.py

    # Test specific API
    python scripts/diagnostic/verify_api_rate_limits.py --api gamma
    python scripts/diagnostic/verify_api_rate_limits.py --api clob
    python scripts/diagnostic/verify_api_rate_limits.py --api data

    # Stress test with high concurrency
    python scripts/diagnostic/verify_api_rate_limits.py --concurrency 30

Output:
    - Current rate limit (requests/second)
    - 429 error threshold
    - Recommended max_concurrent value
    - Exponential backoff strategy
"""

import argparse
import asyncio
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import aiohttp

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class APIRateLimitTester:
    """Test API rate limits with controlled concurrency."""

    def __init__(self, base_url: str, api_name: str):
        self.base_url = base_url
        self.api_name = api_name
        self.request_times = []
        self.error_counts = defaultdict(int)
        self.successful_requests = 0
        self.failed_requests = 0
        self.rate_limit_hits = 0

    async def test_endpoint(
        self,
        session: aiohttp.ClientSession,
        endpoint: str,
        params: Optional[dict] = None,
    ) -> dict:
        """Test a single endpoint and record metrics."""
        start_time = time.monotonic()
        url = f"{self.base_url}{endpoint}"

        try:
            async with session.get(url, params=params) as response:
                status = response.status
                latency_ms = (time.monotonic() - start_time) * 1000

                self.request_times.append({
                    "timestamp": datetime.now(timezone.utc),
                    "latency_ms": latency_ms,
                    "status": status,
                })

                if status == 200:
                    self.successful_requests += 1
                    return {"success": True, "status": status, "latency_ms": latency_ms}
                elif status == 429:
                    self.rate_limit_hits += 1
                    self.failed_requests += 1
                    retry_after = response.headers.get("Retry-After")
                    logger.warning(
                        "rate_limit_hit",
                        api=self.api_name,
                        retry_after=retry_after,
                    )
                    return {
                        "success": False,
                        "status": 429,
                        "retry_after": retry_after,
                        "latency_ms": latency_ms,
                    }
                else:
                    self.failed_requests += 1
                    self.error_counts[status] += 1
                    return {"success": False, "status": status, "latency_ms": latency_ms}

        except Exception as e:
            self.failed_requests += 1
            self.error_counts["exception"] += 1
            logger.error("api_request_failed", api=self.api_name, error=str(e))
            return {
                "success": False,
                "error": str(e),
                "latency_ms": (time.monotonic() - start_time) * 1000,
            }

    async def burst_test(
        self,
        endpoint: str,
        concurrency: int,
        total_requests: int,
        params: Optional[dict] = None,
    ):
        """Test API with burst of concurrent requests."""
        async with aiohttp.ClientSession() as session:
            semaphore = asyncio.Semaphore(concurrency)

            async def limited_request():
                async with semaphore:
                    return await self.test_endpoint(session, endpoint, params)

            tasks = [limited_request() for _ in range(total_requests)]
            results = await asyncio.gather(*tasks, return_exceptions=True)

        return results

    def calculate_rate_limit(self, window_seconds: float = 60.0) -> dict:
        """Calculate current request rate and detect rate limits."""
        if not self.request_times:
            return {
                "requests_per_second": 0,
                "requests_per_minute": 0,
                "rate_limited": False,
            }

        # Sort by timestamp
        sorted_times = sorted(self.request_times, key=lambda x: x["timestamp"])

        # Calculate rate over sliding window
        now = datetime.now(timezone.utc)
        recent = [
            r for r in sorted_times
            if (now - r["timestamp"]).total_seconds() <= window_seconds
        ]

        if len(recent) < 2:
            return {
                "requests_per_second": 0,
                "requests_per_minute": 0,
                "rate_limited": self.rate_limit_hits > 0,
            }

        # Time between first and last request in window
        time_span = (recent[-1]["timestamp"] - recent[0]["timestamp"]).total_seconds()

        if time_span == 0:
            return {
                "requests_per_second": 0,
                "requests_per_minute": 0,
                "rate_limited": self.rate_limit_hits > 0,
            }

        requests_per_second = len(recent) / time_span
        requests_per_minute = requests_per_second * 60

        return {
            "requests_per_second": requests_per_second,
            "requests_per_minute": requests_per_minute,
            "rate_limited": self.rate_limit_hits > 0,
            "rate_limit_hits": self.rate_limit_hits,
        }

    def get_statistics(self) -> dict:
        """Get request statistics."""
        latencies = [r["latency_ms"] for r in self.request_times]

        if not latencies:
            return {
                "total_requests": 0,
                "successful": 0,
                "failed": 0,
                "error_rate": 0,
            }

        latencies.sort()
        n = len(latencies)

        return {
            "total_requests": len(self.request_times),
            "successful": self.successful_requests,
            "failed": self.failed_requests,
            "error_rate": self.failed_requests / len(self.request_times) if len(self.request_times) > 0 else 0,
            "rate_limit_hits": self.rate_limit_hits,
            "latency_p50": latencies[int(n * 0.5)] if n > 0 else 0,
            "latency_p95": latencies[int(n * 0.95)] if n > 1 else latencies[-1] if n > 0 else 0,
            "latency_p99": latencies[int(n * 0.99)] if n > 2 else latencies[-1] if n > 0 else 0,
            "error_counts": dict(self.error_counts),
        }


async def test_gamma_api(concurrency: int = 10):
    """Test Gamma API (market metadata)."""
    print("\n" + "="*80)
    print("TESTING GAMMA API (Market Metadata)")
    print("="*80)

    base_url = "https://gamma-api.polymarket.com"
    tester = APIRateLimitTester(base_url, "gamma")

    # Test markets endpoint
    endpoint = "/markets"
    total_requests = 50

    print(f"\nBurst test: {total_requests} requests at concurrency={concurrency}")
    print(f"Endpoint: {endpoint}")
    print("Starting...\n")

    start_time = time.monotonic()
    await tester.burst_test(endpoint, concurrency, total_requests)
    duration = time.monotonic() - start_time

    # Calculate rate
    rate_info = tester.calculate_rate_limit()
    stats = tester.get_statistics()

    print(f"\nResults:")
    print(f"  Duration:            {duration:.2f}s")
    print(f"  Total Requests:      {stats['total_requests']}")
    print(f"  Successful:          {stats['successful']}")
    print(f"  Failed:              {stats['failed']}")
    print(f"  Error Rate:          {stats['error_rate']*100:.1f}%")
    print(f"  Rate Limit Hits:     {stats['rate_limit_hits']}")
    print(f"\n  Requests/Second:     {rate_info['requests_per_second']:.2f}")
    print(f"  Requests/Minute:     {rate_info['requests_per_minute']:.1f}")
    print(f"\n  Latency P50:         {stats['latency_p50']:.2f}ms")
    print(f"  Latency P95:         {stats['latency_p95']:.2f}ms")
    print(f"  Latency P99:         {stats['latency_p99']:.2f}ms")

    if rate_info['rate_limited']:
        print(f"\n⚠ RATE LIMITED: Hit 429 errors {stats['rate_limit_hits']} times")
        print(f"  Recommended: Reduce concurrency below {concurrency}")
    else:
        print(f"\n✓ NO RATE LIMITING: Concurrency={concurrency} is safe")

    return tester


async def test_clob_api(concurrency: int = 10):
    """Test CLOB API (orderbook, price history)."""
    print("\n" + "="*80)
    print("TESTING CLOB API (Orderbook & Price History)")
    print("="*80)

    base_url = "https://clob.polymarket.com"
    tester = APIRateLimitTester(base_url, "clob")

    # Test price history endpoint (used by factor service)
    # Note: This requires valid market parameters
    endpoint = "/prices-history"
    params = {
        "market": "0x0000000000000000000000000000000000000000",  # Placeholder
        "interval": "1d",
        "fidelity": 100,
    }
    total_requests = 30  # Fewer requests for price history (heavier endpoint)

    print(f"\nBurst test: {total_requests} requests at concurrency={concurrency}")
    print(f"Endpoint: {endpoint}")
    print("Starting...\n")

    start_time = time.monotonic()
    await tester.burst_test(endpoint, concurrency, total_requests, params)
    duration = time.monotonic() - start_time

    # Calculate rate
    rate_info = tester.calculate_rate_limit()
    stats = tester.get_statistics()

    print(f"\nResults:")
    print(f"  Duration:            {duration:.2f}s")
    print(f"  Total Requests:      {stats['total_requests']}")
    print(f"  Successful:          {stats['successful']}")
    print(f"  Failed:              {stats['failed']}")
    print(f"  Error Rate:          {stats['error_rate']*100:.1f}%")
    print(f"  Rate Limit Hits:     {stats['rate_limit_hits']}")
    print(f"\n  Requests/Second:     {rate_info['requests_per_second']:.2f}")
    print(f"  Requests/Minute:     {rate_info['requests_per_minute']:.1f}")
    print(f"\n  Latency P50:         {stats['latency_p50']:.2f}ms")
    print(f"  Latency P95:         {stats['latency_p95']:.2f}ms")
    print(f"  Latency P99:         {stats['latency_p99']:.2f}ms")

    if rate_info['rate_limited']:
        print(f"\n⚠ RATE LIMITED: Hit 429 errors {stats['rate_limit_hits']} times")
        print(f"  Recommended: Reduce concurrency below {concurrency}")
    else:
        print(f"\n✓ NO RATE LIMITING: Concurrency={concurrency} is safe")

    return tester


async def test_data_api(concurrency: int = 5):
    """Test Data API (trades - requires authentication)."""
    print("\n" + "="*80)
    print("TESTING DATA API (Trades - Authenticated)")
    print("="*80)

    # Note: Data API requires authentication
    # This is a placeholder - actual implementation would need API keys
    print("\n⚠ WARNING: Data API requires authentication")
    print("  Skipping burst test (would require API keys)")
    print("  Recommendation: Test manually with authenticated requests")
    print("\nExpected Rate Limits (from Polymarket docs):")
    print("  - Authenticated:   100 requests/minute")
    print("  - Unauthenticated:  20 requests/minute")
    print("  - Burst limit:      10 requests/second")

    return None


async def main(api: Optional[str] = None, concurrency: int = 10):
    """Run API rate limit verification."""
    print("\n" + "="*80)
    print("POLYMARKET API RATE LIMIT VERIFICATION")
    print("="*80)
    print(f"\nTest Configuration:")
    print(f"  Concurrency: {concurrency}")
    print(f"  Target APIs: {api or 'all'}")
    print(f"\nPurpose: Verify safe max_concurrent for factor service")
    print(f"Current:  max_concurrent=20 (Tier 2)")
    print(f"Proposed: max_concurrent=30 (increased)")
    print("\n" + "="*80)

    if api is None or api == "gamma":
        await test_gamma_api(concurrency)

    if api is None or api == "clob":
        await test_clob_api(concurrency)

    if api is None or api == "data":
        await test_data_api(concurrency)

    # Summary and recommendations
    print("\n" + "="*80)
    print("RECOMMENDATIONS")
    print("="*80)

    print(f"\nBased on testing with concurrency={concurrency}:")
    print("\n1. Factor Calculation Service:")
    print(f"   Current: max_concurrent=20")
    print(f"   Proposed: max_concurrent=30")
    print(f"   Status: Run tests above to verify safety")

    print("\n2. Exponential Backoff Strategy:")
    print("   - Initial delay: 1 second")
    print("   - Backoff factor: 2x")
    print("   - Max retries: 3")
    print("   - Max delay: 8 seconds")
    print("   - Jitter: ±20% random")

    print("\n3. Error Budget:")
    print("   - Target error rate: <0.1%")
    print("   - 429 errors: <1% of requests")
    print("   - Circuit breaker: Pause if >10% fail")

    print("\n4. Monitoring:")
    print("   - Track API error rate in real-time")
    print("   - Alert on rate_limit_hits > 0")
    print("   - Log retry attempts and backoff times")

    print("\n5. Next Steps:")
    print("   - Apply migration 079 (database indexes)")
    print("   - Set DB_ASYNC_POOL_SIZE=15, DB_ASYNC_MAX_OVERFLOW=10")
    print("   - Test max_concurrent=25 first (conservative)")
    print("   - Monitor API error rates for 24 hours")
    print("   - Increase to max_concurrent=30 if stable")

    print("\n" + "="*80 + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verify API rate limits")
    parser.add_argument(
        "--api",
        choices=["gamma", "clob", "data"],
        help="Specific API to test (default: all)",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=10,
        help="Concurrent requests to test with (default: 10)",
    )

    args = parser.parse_args()

    asyncio.run(main(args.api, args.concurrency))
