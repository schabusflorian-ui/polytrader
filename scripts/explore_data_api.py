#!/usr/bin/env python3
"""
Explore Polymarket Data API endpoints.

Tests various Data API endpoints to find historical trade data or other
useful information for market analysis.

Usage:
    python scripts/explore_data_api.py
    
    # Test specific market
    python scripts/explore_data_api.py --market-id <id>
    
    # Verbose output
    python scripts/explore_data_api.py --verbose
"""

import argparse
import json
import sys
from typing import Dict, List, Optional

import httpx

sys.path.insert(0, "src")

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class DataAPIExplorer:
    """Explores Polymarket Data API endpoints."""

    BASE_URL = "https://data-api.polymarket.com"

    # Known/documented endpoints
    KNOWN_ENDPOINTS = [
        "/trades",
        "/positions",
        "/activity",
    ]

    # Additional endpoints to test
    POTENTIAL_ENDPOINTS = [
        "/markets",
        "/market",
        "/history",
        "/prices",
        "/orderbook",
        "/bars",
        "/ohlcv",
        "/candles",
        "/ticker",
        "/events",
        "/stats",
        "/volume",
        "/liquidity",
        "/market-trades",
        "/market-activity",
        "/market-history",
        "/historical",
        "/timeseries",
    ]

    def __init__(self, timeout: int = 30, verbose: bool = False):
        """Initialize Data API explorer.

        Args:
            timeout: Request timeout in seconds.
            verbose: Enable verbose output.
        """
        self.timeout = timeout
        self.verbose = verbose
        self.client = httpx.Client(timeout=timeout)

    def test_endpoint(
        self,
        endpoint: str,
        method: str = "GET",
        params: Optional[Dict] = None,
    ) -> Dict:
        """Test a single endpoint.

        Args:
            endpoint: Endpoint path.
            method: HTTP method.
            params: Query parameters.

        Returns:
            Test result dictionary.
        """
        url = f"{self.BASE_URL}{endpoint}"
        result = {
            "endpoint": endpoint,
            "method": method,
            "url": url,
            "status_code": None,
            "accessible": False,
            "response_type": None,
            "sample_keys": [],
            "error": None,
        }

        try:
            if method == "GET":
                response = self.client.get(url, params=params or {})
            elif method == "POST":
                response = self.client.post(url, json=params or {})
            else:
                result["error"] = f"Unsupported method: {method}"
                return result

            result["status_code"] = response.status_code

            if response.status_code == 200:
                result["accessible"] = True

                # Try to parse response
                try:
                    data = response.json()
                    result["response_type"] = "json"

                    # Extract sample keys
                    if isinstance(data, dict):
                        result["sample_keys"] = list(data.keys())[:10]
                    elif isinstance(data, list) and len(data) > 0:
                        if isinstance(data[0], dict):
                            result["sample_keys"] = list(data[0].keys())[:10]

                    if self.verbose:
                        result["sample_response"] = (
                            json.dumps(data, indent=2)[:1000]
                            if len(json.dumps(data)) > 1000
                            else json.dumps(data, indent=2)
                        )

                except json.JSONDecodeError:
                    result["response_type"] = "text"
                    if self.verbose:
                        result["sample_response"] = response.text[:500]

            elif response.status_code in (401, 403):
                result["error"] = "Authentication required"
            elif response.status_code == 404:
                result["error"] = "Not found"
            elif response.status_code == 400:
                result["error"] = f"Bad request: {response.text[:200]}"
            else:
                result["error"] = f"HTTP {response.status_code}: {response.text[:200]}"

        except httpx.TimeoutException:
            result["error"] = "Timeout"
        except httpx.ConnectError:
            result["error"] = "Connection failed"
        except Exception as e:
            result["error"] = str(e)

        return result

    def explore_trades_endpoint(self, market_id: Optional[str] = None) -> Dict:
        """Explore /trades endpoint with various parameters.

        Args:
            market_id: Optional market ID to filter trades.

        Returns:
            Exploration results.
        """
        print(f"\n{'='*70}")
        print("EXPLORING /trades ENDPOINT")
        print(f"{'='*70}\n")

        param_combinations = [
            {},
            {"limit": 10},
            {"limit": 100},
        ]

        if market_id:
            param_combinations.extend([
                {"market": market_id},
                {"market": market_id, "limit": 10},
                {"asset_id": market_id},
            ])

        results = {}
        for params in param_combinations:
            print(f"Testing /trades with params: {params}")
            result = self.test_endpoint("/trades", params=params)
            
            key = json.dumps(params, sort_keys=True)
            results[key] = result

            if result["accessible"]:
                print(f"  ✓ Success! Status: {result['status_code']}")
                print(f"    Keys: {result['sample_keys']}")
                if self.verbose and "sample_response" in result:
                    print(f"    Response:\n{result['sample_response']}")
            else:
                print(f"  ✗ {result['error']}")

        return results

    def explore_all_endpoints(self) -> Dict[str, Dict]:
        """Explore all potential endpoints.

        Returns:
            Dictionary of results keyed by endpoint.
        """
        all_endpoints = list(set(self.KNOWN_ENDPOINTS + self.POTENTIAL_ENDPOINTS))

        print(f"\n{'='*70}")
        print(f"EXPLORING {len(all_endpoints)} DATA API ENDPOINTS")
        print(f"{'='*70}\n")

        results = {}
        for endpoint in sorted(all_endpoints):
            print(f"Testing {endpoint}...", end=" ")
            result = self.test_endpoint(endpoint)
            results[endpoint] = result

            if result["accessible"]:
                print(f"✓ FOUND (status={result['status_code']})")
                if result["sample_keys"]:
                    print(f"  Keys: {', '.join(result['sample_keys'][:5])}")
            elif result["error"]:
                print(f"✗ {result['error']}")
            else:
                print(f"✗ Not accessible")

        return results

    def generate_report(self, results: Dict[str, Dict]) -> str:
        """Generate exploration report.

        Args:
            results: Test results dictionary.

        Returns:
            Formatted report string.
        """
        accessible = [r for r in results.values() if r["accessible"]]
        not_found = [r for r in results.values() if r["error"] == "Not found"]
        auth_required = [
            r for r in results.values() if "Authentication" in (r["error"] or "")
        ]
        bad_request = [
            r for r in results.values() if r["error"] and "Bad request" in r["error"]
        ]

        report = []
        report.append("=" * 70)
        report.append("DATA API ENDPOINT EXPLORATION REPORT")
        report.append("=" * 70)
        report.append(f"Base URL: {self.BASE_URL}")
        report.append(f"Total Endpoints Tested: {len(results)}")
        report.append(f"Accessible: {len(accessible)}")
        report.append(f"Not Found: {len(not_found)}")
        report.append(f"Authentication Required: {len(auth_required)}")
        report.append(f"Bad Request: {len(bad_request)}")
        report.append("")

        if accessible:
            report.append("=" * 70)
            report.append("ACCESSIBLE ENDPOINTS")
            report.append("=" * 70)
            for result in accessible:
                report.append(f"\nEndpoint: {result['endpoint']}")
                report.append(f"Status: {result['status_code']}")
                report.append(f"Type: {result['response_type']}")
                if result["sample_keys"]:
                    report.append(f"Keys: {', '.join(result['sample_keys'])}")
                if self.verbose and "sample_response" in result:
                    report.append(f"Sample Response:\n{result['sample_response']}")

        if auth_required:
            report.append("\n" + "=" * 70)
            report.append("ENDPOINTS REQUIRING AUTHENTICATION")
            report.append("=" * 70)
            for result in auth_required:
                report.append(f"  {result['endpoint']}")

        if bad_request:
            report.append("\n" + "=" * 70)
            report.append("BAD REQUEST (May need parameters)")
            report.append("=" * 70)
            for result in bad_request:
                report.append(f"  {result['endpoint']}: {result['error']}")

        report.append("\n" + "=" * 70)

        return "\n".join(report)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Explore Polymarket Data API",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Basic exploration
  python scripts/explore_data_api.py
  
  # Test trades endpoint with market ID
  python scripts/explore_data_api.py --trades --market-id <market_id>
  
  # Verbose output
  python scripts/explore_data_api.py --verbose
  
  # Save report
  python scripts/explore_data_api.py --output data_api_report.txt
        """,
    )

    parser.add_argument(
        "--trades",
        action="store_true",
        help="Focus on /trades endpoint exploration",
    )
    parser.add_argument(
        "--market-id",
        type=str,
        help="Market ID to test with /trades endpoint",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Enable verbose output"
    )
    parser.add_argument(
        "--output", "-o", type=str, help="Save report to file"
    )

    args = parser.parse_args()

    print(f"\n{'='*70}")
    print("POLYMARKET DATA API EXPLORATION")
    print(f"{'='*70}")
    print(f"Base URL: {DataAPIExplorer.BASE_URL}")
    print(f"{'='*70}\n")

    explorer = DataAPIExplorer(verbose=args.verbose)

    if args.trades:
        # Focus on trades endpoint
        results = explorer.explore_trades_endpoint(market_id=args.market_id)
    else:
        # Explore all endpoints
        results = explorer.explore_all_endpoints()

    # Generate report
    report = explorer.generate_report(results)
    print(f"\n{report}")

    # Save to file if requested
    if args.output:
        with open(args.output, "w") as f:
            f.write(report)
        print(f"\n✓ Report saved to {args.output}")

    # Return exit code
    accessible = [r for r in results.values() if r["accessible"]]
    return 0 if len(accessible) > 0 else 1


if __name__ == "__main__":
    try:
        exit_code = main()
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\nStopped by user")
        sys.exit(0)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        logger.error("exploration_error", error=str(e))
        import traceback

        traceback.print_exc()
        sys.exit(1)
