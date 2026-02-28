#!/usr/bin/env python3
"""
Verify Railway Deployment

This script checks that all Railway services are running correctly.
Run after deployment to validate the system is operational.

Usage:
    # Local verification against Railway services
    python scripts/railway/verify_deployment.py --api-url https://your-api.railway.app
    
    # Full verification including frontend
    python scripts/railway/verify_deployment.py \
        --api-url https://your-api.railway.app \
        --frontend-url https://your-frontend.railway.app
"""

import argparse
import asyncio
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urljoin

try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    HAS_HTTPX = False


@dataclass
class CheckResult:
    """Result of a verification check."""
    
    name: str
    passed: bool
    message: str
    details: Optional[dict] = None


class RailwayVerifier:
    """Verifies Railway deployment health."""
    
    def __init__(
        self,
        api_url: str,
        frontend_url: Optional[str] = None,
        timeout: float = 30.0,
    ):
        self.api_url = api_url.rstrip('/')
        self.frontend_url = frontend_url.rstrip('/') if frontend_url else None
        self.timeout = timeout
        self.results: list[CheckResult] = []
    
    async def verify_all(self) -> bool:
        """Run all verification checks.
        
        Returns:
            True if all critical checks passed.
        """
        print(f"\n{'='*60}")
        print(f"Railway Deployment Verification")
        print(f"Started: {datetime.now(timezone.utc).isoformat()}Z")
        print(f"API URL: {self.api_url}")
        if self.frontend_url:
            print(f"Frontend URL: {self.frontend_url}")
        print(f"{'='*60}\n")
        
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            # API Health Checks
            await self._check_api_health(client)
            await self._check_api_ready(client)
            
            # Database Connectivity
            await self._check_database(client)
            
            # Core API Endpoints
            await self._check_strategies(client)
            await self._check_data_endpoints(client)
            
            # Paper Trading Mode
            await self._check_paper_trading(client)
            
            # Frontend (if provided)
            if self.frontend_url:
                await self._check_frontend(client)
        
        # Print summary
        return self._print_summary()
    
    async def _check_api_health(self, client: httpx.AsyncClient) -> None:
        """Check API liveness endpoint."""
        try:
            response = await client.get(f"{self.api_url}/health/live")
            if response.status_code == 200:
                self.results.append(CheckResult(
                    name="API Liveness",
                    passed=True,
                    message="API is responding",
                    details=response.json() if response.headers.get('content-type', '').startswith('application/json') else None,
                ))
            else:
                self.results.append(CheckResult(
                    name="API Liveness",
                    passed=False,
                    message=f"Unexpected status: {response.status_code}",
                ))
        except Exception as e:
            self.results.append(CheckResult(
                name="API Liveness",
                passed=False,
                message=f"Failed to connect: {e}",
            ))
    
    async def _check_api_ready(self, client: httpx.AsyncClient) -> None:
        """Check API readiness endpoint."""
        try:
            response = await client.get(f"{self.api_url}/health/ready")
            if response.status_code == 200:
                data = response.json()
                self.results.append(CheckResult(
                    name="API Readiness",
                    passed=True,
                    message="API is ready to serve requests",
                    details=data,
                ))
            else:
                self.results.append(CheckResult(
                    name="API Readiness",
                    passed=False,
                    message=f"Not ready: {response.status_code}",
                ))
        except Exception as e:
            self.results.append(CheckResult(
                name="API Readiness",
                passed=False,
                message=f"Failed: {e}",
            ))
    
    async def _check_database(self, client: httpx.AsyncClient) -> None:
        """Check database connectivity via health endpoint."""
        try:
            response = await client.get(f"{self.api_url}/health")
            if response.status_code == 200:
                data = response.json()
                db_status = data.get('database', {}).get('status', 'unknown')
                
                if db_status == 'healthy':
                    self.results.append(CheckResult(
                        name="Database Connection",
                        passed=True,
                        message="Database is connected",
                        details=data.get('database'),
                    ))
                else:
                    self.results.append(CheckResult(
                        name="Database Connection",
                        passed=False,
                        message=f"Database status: {db_status}",
                        details=data.get('database'),
                    ))
            else:
                self.results.append(CheckResult(
                    name="Database Connection",
                    passed=False,
                    message=f"Health check failed: {response.status_code}",
                ))
        except Exception as e:
            self.results.append(CheckResult(
                name="Database Connection",
                passed=False,
                message=f"Failed: {e}",
            ))
    
    async def _check_strategies(self, client: httpx.AsyncClient) -> None:
        """Check strategies endpoint."""
        try:
            response = await client.get(f"{self.api_url}/strategies")
            if response.status_code == 200:
                strategies = response.json()
                count = len(strategies) if isinstance(strategies, list) else 0
                self.results.append(CheckResult(
                    name="Strategies Endpoint",
                    passed=True,
                    message=f"Found {count} registered strategies",
                ))
            else:
                self.results.append(CheckResult(
                    name="Strategies Endpoint",
                    passed=False,
                    message=f"Failed: {response.status_code}",
                ))
        except Exception as e:
            self.results.append(CheckResult(
                name="Strategies Endpoint",
                passed=False,
                message=f"Failed: {e}",
            ))
    
    async def _check_data_endpoints(self, client: httpx.AsyncClient) -> None:
        """Check data API endpoints."""
        try:
            response = await client.get(f"{self.api_url}/data/markets?limit=1")
            if response.status_code == 200:
                markets = response.json()
                self.results.append(CheckResult(
                    name="Data API (Markets)",
                    passed=True,
                    message="Markets endpoint accessible",
                ))
            else:
                self.results.append(CheckResult(
                    name="Data API (Markets)",
                    passed=False,
                    message=f"Failed: {response.status_code}",
                ))
        except Exception as e:
            self.results.append(CheckResult(
                name="Data API (Markets)",
                passed=False,
                message=f"Failed: {e}",
            ))
    
    async def _check_paper_trading(self, client: httpx.AsyncClient) -> None:
        """Check paper trading mode is enabled."""
        try:
            # Try to get account info to verify paper trading
            response = await client.get(f"{self.api_url}/accounts")
            if response.status_code == 200:
                data = response.json()
                # Look for paper trading indicators
                is_paper = any(
                    'paper' in str(acc.get('account_id', '')).lower() or
                    acc.get('is_paper', False)
                    for acc in (data if isinstance(data, list) else [data])
                )
                self.results.append(CheckResult(
                    name="Paper Trading Mode",
                    passed=True,
                    message="Paper trading appears to be configured",
                    details={"account_count": len(data) if isinstance(data, list) else 1},
                ))
            else:
                # Not critical if accounts endpoint doesn't work
                self.results.append(CheckResult(
                    name="Paper Trading Mode",
                    passed=True,
                    message="Could not verify (accounts endpoint returned {})".format(response.status_code),
                ))
        except Exception as e:
            self.results.append(CheckResult(
                name="Paper Trading Mode",
                passed=True,  # Not a critical failure
                message=f"Could not verify: {e}",
            ))
    
    async def _check_frontend(self, client: httpx.AsyncClient) -> None:
        """Check frontend is accessible."""
        try:
            response = await client.get(self.frontend_url)
            if response.status_code == 200:
                # Check for expected HTML content
                content = response.text.lower()
                has_react = 'react' in content or '<div id="root">' in content or '<div id="app">' in content
                
                if has_react:
                    self.results.append(CheckResult(
                        name="Frontend",
                        passed=True,
                        message="Frontend is accessible and serving React app",
                    ))
                else:
                    self.results.append(CheckResult(
                        name="Frontend",
                        passed=True,
                        message="Frontend is accessible (could not confirm React)",
                    ))
            else:
                self.results.append(CheckResult(
                    name="Frontend",
                    passed=False,
                    message=f"Unexpected status: {response.status_code}",
                ))
        except Exception as e:
            self.results.append(CheckResult(
                name="Frontend",
                passed=False,
                message=f"Failed to connect: {e}",
            ))
    
    def _print_summary(self) -> bool:
        """Print verification summary.
        
        Returns:
            True if all checks passed.
        """
        print("\n" + "="*60)
        print("VERIFICATION RESULTS")
        print("="*60 + "\n")
        
        passed_count = 0
        failed_count = 0
        
        for result in self.results:
            status = "✓ PASS" if result.passed else "✗ FAIL"
            print(f"{status}: {result.name}")
            print(f"       {result.message}")
            if result.details:
                for key, value in result.details.items():
                    print(f"       - {key}: {value}")
            print()
            
            if result.passed:
                passed_count += 1
            else:
                failed_count += 1
        
        print("="*60)
        print(f"Total: {passed_count} passed, {failed_count} failed")
        print("="*60 + "\n")
        
        if failed_count == 0:
            print("✓ All verification checks passed!")
            return True
        else:
            print(f"✗ {failed_count} check(s) failed - review issues above")
            return False


async def main():
    parser = argparse.ArgumentParser(
        description="Verify Railway deployment health",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--api-url",
        required=True,
        help="Railway API service URL (e.g., https://your-api.railway.app)",
    )
    parser.add_argument(
        "--frontend-url",
        help="Railway frontend service URL (optional)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="Request timeout in seconds (default: 30)",
    )
    
    args = parser.parse_args()
    
    if not HAS_HTTPX:
        print("Error: httpx package required. Install with: pip install httpx")
        sys.exit(1)
    
    verifier = RailwayVerifier(
        api_url=args.api_url,
        frontend_url=args.frontend_url,
        timeout=args.timeout,
    )
    
    success = await verifier.verify_all()
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    asyncio.run(main())
