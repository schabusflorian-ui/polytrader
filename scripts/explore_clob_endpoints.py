#!/usr/bin/env python3
"""
Explore CLOB API endpoints to discover undocumented or additional endpoints
that may list active markets or provide alternative data access.

This script systematically tests various endpoint patterns to find what's available.

Usage:
    python scripts/explore_clob_endpoints.py
    
    # Test specific endpoint patterns
    python scripts/explore_clob_endpoints.py --patterns markets,active,hot,trending
    
    # Verbose output
    python scripts/explore_clob_endpoints.py --verbose
"""

import argparse
import json
import sys
from typing import Dict, List, Optional

import httpx

sys.path.insert(0, "src")

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class CLOBEndpointExplorer:
    """Explores CLOB API endpoints to find additional data sources."""

    BASE_URL = "https://clob.polymarket.com"

    # Known documented endpoints
    DOCUMENTED_ENDPOINTS = [
        "/price",
        "/book",
        "/midpoint",
        "/order",
        "/orders",
        "/prices-history",
        "/spread",
    ]

    # Potential undocumented endpoints to test
    POTENTIAL_ENDPOINTS = [
        "/markets",
        "/active",
        "/hot",
        "/trending",
        "/recent",
        "/volume",
        "/trades",
        "/liquidity",
        "/top",
        "/stats",
        "/summary",
        "/activity",
        "/live",
        "/popular",
        "/orderbook",
        "/ticker",
        "/tickers",
        "/symbols",
        "/info",
        "/status",
        "/health",
        "/tokens",
        "/assets",
    ]

    def __init__(self, timeout: int = 10, verbose: bool = False):
        """Initialize endpoint explorer.

        Args:
            timeout: Request timeout in seconds.
            verbose: Enable verbose output.
        """
        self.timeout = timeout
        self.verbose = verbose
        self.client = httpx.Client(timeout=timeout)

    def test_endpoint(
        self, endpoint: str, method: str = "GET", params: Optional[Dict] = None
    ) -> Dict:
        """Test a single endpoint.

        Args:
            endpoint: Endpoint path (e.g., "/markets").
            method: HTTP method (GET, POST, etc.).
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
                            json.dumps(data, indent=2)[:500] + "..."
                            if len(json.dumps(data)) > 500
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
            elif response.status_code == 405:
                result["error"] = "Method not allowed"
            else:
                result["error"] = f"HTTP {response.status_code}"

        except httpx.TimeoutException:
            result["error"] = "Timeout"
        except httpx.ConnectError:
            result["error"] = "Connection failed"
        except Exception as e:
            result["error"] = str(e)

        return result

    def explore_all(
        self, additional_patterns: Optional[List[str]] = None
    ) -> Dict[str, Dict]:
        """Explore all potential endpoints.

        Args:
            additional_patterns: Additional endpoint patterns to test.

        Returns:
            Dictionary of results keyed by endpoint.
        """
        endpoints_to_test = self.POTENTIAL_ENDPOINTS.copy()

        if additional_patterns:
            endpoints_to_test.extend(additional_patterns)

        # Remove duplicates
        endpoints_to_test = list(set(endpoints_to_test))

        logger.info("exploring_endpoints", count=len(endpoints_to_test))

        results = {}
        for endpoint in endpoints_to_test:
            print(f"Testing {endpoint}...", end=" ")

            result = self.test_endpoint(endpoint)
            results[endpoint] = result

            if result["accessible"]:
                print(f"✓ FOUND (status={result['status_code']})")
                logger.info(
                    "endpoint_found",
                    endpoint=endpoint,
                    status=result["status_code"],
                    keys=result["sample_keys"],
                )
            elif result["error"]:
                print(f"✗ {result['error']}")
            else:
                print(f"✗ Not accessible")

        return results

    def explore_with_parameters(self, endpoint: str) -> List[Dict]:
        """Test endpoint with various parameter combinations.

        Args:
            endpoint: Endpoint to test.

        Returns:
            List of test results.
        """
        # Common parameter patterns
        param_patterns = [
            {},
            {"limit": 10},
            {"limit": 100},
            {"offset": 0, "limit": 10},
            {"status": "open"},
            {"active": True},
            {"active": "true"},
        ]

        results = []
        for params in param_patterns:
            result = self.test_endpoint(endpoint, params=params)
            results.append(result)

            if result["accessible"]:
                print(
                    f"  ✓ {endpoint} with params {params}: "
                    f"keys={result['sample_keys']}"
                )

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
        auth_required = [r for r in results.values() if "Authentication" in (r["error"] or "")]
        errors = [
            r
            for r in results.values()
            if r["error"] and r["error"] not in ["Not found", "Authentication required"]
        ]

        report = []
        report.append("=" * 70)
        report.append("CLOB API ENDPOINT EXPLORATION REPORT")
        report.append("=" * 70)
        report.append(f"Total Endpoints Tested: {len(results)}")
        report.append(f"Accessible: {len(accessible)}")
        report.append(f"Not Found: {len(not_found)}")
        report.append(f"Authentication Required: {len(auth_required)}")
        report.append(f"Other Errors: {len(errors)}")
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

        report.append("\n" + "=" * 70)
        report.append("DOCUMENTED ENDPOINTS (FOR REFERENCE)")
        report.append("=" * 70)
        for endpoint in self.DOCUMENTED_ENDPOINTS:
            report.append(f"  {endpoint}")

        report.append("\n" + "=" * 70)

        return "\n".join(report)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Explore CLOB API endpoints",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Basic exploration
  python scripts/explore_clob_endpoints.py
  
  # Test specific patterns
  python scripts/explore_clob_endpoints.py --patterns markets,active,hot
  
  # Verbose output with sample responses
  python scripts/explore_clob_endpoints.py --verbose
  
  # Save report to file
  python scripts/explore_clob_endpoints.py --output clob_endpoints_report.txt
        """,
    )

    parser.add_argument(
        "--patterns",
        type=str,
        help="Comma-separated list of additional endpoint patterns to test",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Enable verbose output"
    )
    parser.add_argument(
        "--output",
        "-o",
        type=str,
        help="Save report to file",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=10,
        help="Request timeout in seconds (default: 10)",
    )

    args = parser.parse_args()

    # Parse additional patterns
    additional_patterns = None
    if args.patterns:
        additional_patterns = [
            f"/{p.strip().lstrip('/')}" for p in args.patterns.split(",")
        ]

    print(f"\n{'='*70}")
    print("CLOB API ENDPOINT EXPLORATION")
    print(f"{'='*70}")
    print(f"Base URL: {CLOBEndpointExplorer.BASE_URL}")
    print(f"Timeout: {args.timeout}s")
    if additional_patterns:
        print(f"Additional Patterns: {', '.join(additional_patterns)}")
    print(f"{'='*70}\n")

    # Initialize explorer
    explorer = CLOBEndpointExplorer(timeout=args.timeout, verbose=args.verbose)

    # Explore endpoints
    results = explorer.explore_all(additional_patterns=additional_patterns)

    # Generate report
    report = explorer.generate_report(results)
    print(f"\n{report}")

    # Save to file if requested
    if args.output:
        with open(args.output, "w") as f:
            f.write(report)
        print(f"\n✓ Report saved to {args.output}")

    # Return exit code based on findings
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
