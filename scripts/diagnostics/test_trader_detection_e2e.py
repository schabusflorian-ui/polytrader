#!/usr/bin/env python3
"""
End-to-End Test Suite for Trader Detection System.

Tests all components of the trader detection pipeline:
1. Database schema and connectivity
2. TokenResolver - token to market mapping
3. FreshWalletAlerter - alert generation
4. NewTraderDetector - detection pipeline
5. API endpoints
6. WebSocket alerts

Usage:
    python scripts/diagnostics/test_trader_detection_e2e.py
    
    # Run specific tests
    python scripts/diagnostics/test_trader_detection_e2e.py --test database
    python scripts/diagnostics/test_trader_detection_e2e.py --test api
    
    # Verbose output
    python scripts/diagnostics/test_trader_detection_e2e.py -v
"""

import asyncio
import argparse
import sys
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Any
from dataclasses import dataclass

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


@dataclass
class TestResult:
    """Result of a single test."""
    name: str
    passed: bool
    message: str
    duration_ms: float
    details: Optional[Dict] = None


class TestRunner:
    """End-to-end test runner for trader detection."""
    
    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self.results: List[TestResult] = []
        self.session = None
        self.database = None
        self._session_ctx = None
    
    def log(self, msg: str, level: str = "INFO"):
        """Log a message."""
        symbol = {"INFO": "ℹ️", "OK": "✅", "FAIL": "❌", "WARN": "⚠️"}.get(level, "")
        print(f"{symbol} {msg}")
    
    def log_verbose(self, msg: str):
        """Log only in verbose mode."""
        if self.verbose:
            print(f"   {msg}")
    
    async def setup(self):
        """Set up test environment."""
        self.log("Setting up test environment...")
        
        try:
            from polytrader.data.storage import get_database
            self.database = get_database()
            # Use async_session context manager
            self._session_ctx = self.database.async_session()
            self.session = await self._session_ctx.__aenter__()
            self.log("Database connection established", "OK")
            return True
        except Exception as e:
            self.log(f"Failed to connect to database: {e}", "FAIL")
            import traceback
            if self.verbose:
                traceback.print_exc()
            return False
    
    async def teardown(self):
        """Clean up test environment."""
        if self._session_ctx:
            try:
                await self._session_ctx.__aexit__(None, None, None)
            except Exception:
                pass
    
    async def run_test(self, name: str, test_func) -> TestResult:
        """Run a single test and record result."""
        start = datetime.now()
        try:
            result = await test_func()
            duration = (datetime.now() - start).total_seconds() * 1000
            
            if result.get("passed", False):
                self.log(f"{name}: PASSED", "OK")
            else:
                self.log(f"{name}: FAILED - {result.get('message', 'Unknown error')}", "FAIL")
            
            test_result = TestResult(
                name=name,
                passed=result.get("passed", False),
                message=result.get("message", ""),
                duration_ms=duration,
                details=result.get("details"),
            )
            
            if self.verbose and result.get("details"):
                for key, value in result["details"].items():
                    self.log_verbose(f"{key}: {value}")
            
            self.results.append(test_result)
            return test_result
            
        except Exception as e:
            duration = (datetime.now() - start).total_seconds() * 1000
            self.log(f"{name}: ERROR - {e}", "FAIL")
            
            test_result = TestResult(
                name=name,
                passed=False,
                message=str(e),
                duration_ms=duration,
            )
            self.results.append(test_result)
            return test_result
    
    # ==================== DATABASE TESTS ====================
    
    async def test_database_tables(self) -> Dict:
        """Test that required database tables exist."""
        from sqlalchemy import text
        
        required_tables = [
            "trader_profiles",
            "wallet_trades",
            "fresh_wallet_alerts",
            "markets",
            "outcomes",
        ]
        
        found_tables = []
        missing_tables = []
        
        for table in required_tables:
            query = text(f"""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables 
                    WHERE table_name = :table_name
                )
            """)
            result = await self.session.execute(query, {"table_name": table})
            exists = result.scalar()
            
            if exists:
                found_tables.append(table)
            else:
                missing_tables.append(table)
        
        return {
            "passed": len(missing_tables) == 0,
            "message": f"Found {len(found_tables)}/{len(required_tables)} tables" + 
                       (f", missing: {missing_tables}" if missing_tables else ""),
            "details": {
                "found_tables": found_tables,
                "missing_tables": missing_tables,
            }
        }
    
    async def test_database_data(self) -> Dict:
        """Test that database has some market data."""
        from sqlalchemy import text
        
        # Check markets count
        result = await self.session.execute(text("SELECT COUNT(*) FROM markets"))
        market_count = result.scalar()
        
        # Check outcomes with token IDs
        result = await self.session.execute(text("""
            SELECT COUNT(*) FROM outcomes WHERE clob_token_id IS NOT NULL
        """))
        outcome_count = result.scalar()
        
        # Check active markets
        result = await self.session.execute(text("""
            SELECT COUNT(*) FROM markets WHERE status IN ('open', 'active')
        """))
        active_count = result.scalar()
        
        return {
            "passed": market_count > 0 and outcome_count > 0,
            "message": f"{market_count} markets, {outcome_count} outcomes with tokens, {active_count} active",
            "details": {
                "total_markets": market_count,
                "outcomes_with_tokens": outcome_count,
                "active_markets": active_count,
            }
        }
    
    async def test_trader_profiles_schema(self) -> Dict:
        """Test trader_profiles table schema."""
        from sqlalchemy import text
        
        required_columns = [
            "trader_id",
            "total_trades",
            "total_volume_traded",
            "win_rate",
            "total_pnl",
            "is_fresh_wallet",
            "wallet_age_hours",
        ]
        
        query = text("""
            SELECT column_name 
            FROM information_schema.columns 
            WHERE table_name = 'trader_profiles'
        """)
        result = await self.session.execute(query)
        columns = [row[0] for row in result.fetchall()]
        
        missing = [col for col in required_columns if col not in columns]
        
        return {
            "passed": len(missing) == 0,
            "message": f"Schema OK - {len(columns)} columns" if not missing else f"Missing columns: {missing}",
            "details": {
                "total_columns": len(columns),
                "missing_required": missing,
            }
        }
    
    # ==================== TOKEN RESOLVER TESTS ====================
    
    async def test_token_resolver_init(self) -> Dict:
        """Test TokenResolver initialization."""
        from polytrader.analytics.token_resolver import TokenResolver
        
        resolver = TokenResolver(self.session)
        preloaded = await resolver.initialize(preload_active=True)
        
        return {
            "passed": True,
            "message": f"Initialized with {preloaded} tokens cached",
            "details": {
                "preloaded_tokens": preloaded,
                "cache_size": len(resolver._cache),
            }
        }
    
    async def test_token_resolver_lookup(self) -> Dict:
        """Test TokenResolver can look up a real token."""
        from polytrader.analytics.token_resolver import TokenResolver
        from sqlalchemy import text
        
        # Get a real token ID from the database
        query = text("""
            SELECT o.clob_token_id, o.name, m.question
            FROM outcomes o
            JOIN markets m ON o.market_id = m.id
            WHERE o.clob_token_id IS NOT NULL
            LIMIT 1
        """)
        result = await self.session.execute(query)
        row = result.fetchone()
        
        if not row:
            return {
                "passed": False,
                "message": "No tokens found in database to test",
            }
        
        token_id, outcome_name, market_question = row
        
        # Test resolver
        resolver = TokenResolver(self.session)
        info = await resolver.resolve(token_id)
        
        if not info:
            return {
                "passed": False,
                "message": f"Failed to resolve token {token_id[:20]}...",
            }
        
        return {
            "passed": True,
            "message": f"Resolved to: {info.short_description()}",
            "details": {
                "token_id": token_id[:30] + "...",
                "market_question": info.market_question[:50] + "..." if len(info.market_question) > 50 else info.market_question,
                "outcome_name": info.outcome_name,
                "category": info.category,
            }
        }
    
    async def test_token_resolver_batch(self) -> Dict:
        """Test batch token resolution."""
        from polytrader.analytics.token_resolver import TokenResolver
        from sqlalchemy import text
        
        # Get multiple tokens
        query = text("""
            SELECT clob_token_id FROM outcomes 
            WHERE clob_token_id IS NOT NULL 
            LIMIT 5
        """)
        result = await self.session.execute(query)
        token_ids = [row[0] for row in result.fetchall()]
        
        if len(token_ids) < 2:
            return {
                "passed": False,
                "message": "Not enough tokens for batch test",
            }
        
        resolver = TokenResolver(self.session)
        results = await resolver.resolve_batch(token_ids)
        
        resolved = len(results)
        
        return {
            "passed": resolved == len(token_ids),
            "message": f"Resolved {resolved}/{len(token_ids)} tokens",
            "details": {
                "requested": len(token_ids),
                "resolved": resolved,
                "stats": resolver.get_stats(),
            }
        }
    
    # ==================== FRESH WALLET ALERTER TESTS ====================
    
    async def test_alerter_init(self) -> Dict:
        """Test FreshWalletAlerter initialization."""
        from polytrader.analytics.fresh_wallet_alerter import FreshWalletAlerter
        
        alerter = FreshWalletAlerter(self.session, broadcast_alerts=False)
        
        return {
            "passed": True,
            "message": "Alerter initialized successfully",
            "details": {
                "large_trade_threshold": float(alerter.LARGE_TRADE_USD),
                "very_large_threshold": float(alerter.VERY_LARGE_TRADE_USD),
                "fresh_wallet_hours": alerter.FRESH_WALLET_HOURS,
            }
        }
    
    async def test_alerter_evaluation(self) -> Dict:
        """Test alert evaluation with mock trade."""
        from polytrader.analytics.fresh_wallet_alerter import FreshWalletAlerter
        
        alerter = FreshWalletAlerter(self.session, broadcast_alerts=False)
        
        # Test with a high-value trade that should trigger alert
        alert = await alerter.evaluate_new_trader(
            address="0x" + "1" * 40,  # Mock address
            first_trade_size=Decimal("15000"),  # $15k - should trigger
        )
        
        if not alert:
            return {
                "passed": False,
                "message": "No alert generated for $15k trade (expected alert)",
            }
        
        return {
            "passed": True,
            "message": f"Alert generated: {alert.alert_type}, score={alert.suspicion_score:.2f}",
            "details": {
                "alert_type": alert.alert_type,
                "suspicion_score": alert.suspicion_score,
                "confidence": alert.confidence,
                "factors": alert.contributing_factors,
            }
        }
    
    async def test_alerter_threshold(self) -> Dict:
        """Test that small trades don't trigger alerts."""
        from polytrader.analytics.fresh_wallet_alerter import FreshWalletAlerter
        
        alerter = FreshWalletAlerter(self.session, broadcast_alerts=False)
        
        # Test with small trade that should NOT trigger
        alert = await alerter.evaluate_new_trader(
            address="0x" + "2" * 40,
            first_trade_size=Decimal("500"),  # $500 - too small
        )
        
        return {
            "passed": alert is None,
            "message": "Small trade correctly ignored" if alert is None else f"Unexpected alert for $500 trade",
        }
    
    # ==================== NEW TRADER DETECTOR TESTS ====================
    
    async def test_detector_init(self) -> Dict:
        """Test NewTraderDetector initialization."""
        from polytrader.analytics.new_trader_detector import NewTraderDetector
        
        detector = NewTraderDetector(
            session=self.session,
            poll_interval_seconds=60,
            min_trade_size_usd=Decimal("1000"),
        )
        
        # Load known addresses
        await detector._load_known_addresses()
        
        return {
            "passed": True,
            "message": f"Detector initialized, {len(detector.known_addresses)} known addresses loaded",
            "details": {
                "known_addresses": len(detector.known_addresses),
                "poll_interval": detector.poll_interval,
                "min_trade_size": float(detector.min_trade_size),
            }
        }
    
    async def test_detector_process_trade(self) -> Dict:
        """Test processing a mock trade through detector."""
        from polytrader.analytics.new_trader_detector import NewTraderDetector, DetectedTrade
        
        detector = NewTraderDetector(
            session=self.session,
            min_trade_size_usd=Decimal("100"),  # Lower for testing
            high_value_threshold_usd=Decimal("1000"),
        )
        
        # Initialize known addresses
        await detector._load_known_addresses()
        
        # Create mock trade
        mock_trade = DetectedTrade(
            tx_hash="0x" + "a" * 64,
            trader_address="0x" + "3" * 40,
            market_id="test_market",
            outcome_id="test_outcome",
            side="buy",
            size_usd=Decimal("5000"),
            price=0.65,
            timestamp=datetime.now(timezone.utc),
        )
        
        # Check if this would be detected as new trader
        address = mock_trade.trader_address.lower()
        is_known = address in detector.known_addresses
        is_above_threshold = mock_trade.size_usd >= detector.min_trade_size
        
        return {
            "passed": is_above_threshold and not is_known,
            "message": f"Trade would be detected (new={not is_known}, above_threshold={is_above_threshold})",
            "details": {
                "trade_address": address[:10] + "...",
                "trade_size": float(mock_trade.size_usd),
                "is_known_address": is_known,
                "above_min_threshold": is_above_threshold,
                "known_addresses_count": len(detector.known_addresses),
            }
        }
    
    # ==================== API TESTS ====================
    
    async def test_api_detection_status(self) -> Dict:
        """Test /api/traders/detection/status endpoint."""
        import httpx
        
        async with httpx.AsyncClient() as client:
            try:
                response = await client.get(
                    "http://localhost:8000/api/traders/detection/status",
                    timeout=5.0,
                )
                
                if response.status_code == 200:
                    data = response.json()
                    return {
                        "passed": True,
                        "message": "API endpoint working",
                        "details": data,
                    }
                else:
                    return {
                        "passed": False,
                        "message": f"API returned {response.status_code}",
                    }
                    
            except httpx.ConnectError:
                return {
                    "passed": False,
                    "message": "Could not connect to API (is server running?)",
                }
            except Exception as e:
                return {
                    "passed": False,
                    "message": f"API error: {e}",
                }
    
    async def test_api_profiles_endpoint(self) -> Dict:
        """Test /api/traders/profiles endpoint."""
        import httpx
        
        async with httpx.AsyncClient() as client:
            try:
                response = await client.get(
                    "http://localhost:8000/api/traders/profiles",
                    params={"limit": 5},
                    timeout=5.0,
                )
                
                if response.status_code == 200:
                    data = response.json()
                    return {
                        "passed": True,
                        "message": f"Returned {len(data)} profiles",
                        "details": {"profile_count": len(data)},
                    }
                else:
                    return {
                        "passed": False,
                        "message": f"API returned {response.status_code}: {response.text}",
                    }
                    
            except httpx.ConnectError:
                return {
                    "passed": False,
                    "message": "Could not connect to API",
                }
    
    async def test_api_fresh_wallets(self) -> Dict:
        """Test /api/traders/fresh-wallets endpoint."""
        import httpx
        
        async with httpx.AsyncClient() as client:
            try:
                response = await client.get(
                    "http://localhost:8000/api/traders/fresh-wallets",
                    params={"limit": 10},
                    timeout=5.0,
                )
                
                if response.status_code == 200:
                    data = response.json()
                    return {
                        "passed": True,
                        "message": f"Returned {len(data)} fresh wallets",
                        "details": {"wallet_count": len(data)},
                    }
                else:
                    return {
                        "passed": False,
                        "message": f"API returned {response.status_code}",
                    }
                    
            except httpx.ConnectError:
                return {
                    "passed": False,
                    "message": "Could not connect to API",
                }
    
    # ==================== WEBSOCKET TESTS ====================
    
    async def test_websocket_connection(self) -> Dict:
        """Test WebSocket connection to alerts endpoint."""
        import websockets
        
        try:
            async with websockets.connect(
                "ws://localhost:8000/api/traders/ws/alerts",
                open_timeout=5.0,
            ) as ws:
                # Should receive welcome message
                message = await asyncio.wait_for(ws.recv(), timeout=5.0)
                import json
                data = json.loads(message)
                
                if data.get("type") == "connected":
                    return {
                        "passed": True,
                        "message": "WebSocket connected, received welcome message",
                        "details": data,
                    }
                else:
                    return {
                        "passed": False,
                        "message": f"Unexpected message type: {data.get('type')}",
                    }
                    
        except asyncio.TimeoutError:
            return {
                "passed": False,
                "message": "WebSocket connection timed out",
            }
        except Exception as e:
            return {
                "passed": False,
                "message": f"WebSocket error: {e}",
            }
    
    async def test_websocket_ping_pong(self) -> Dict:
        """Test WebSocket ping/pong mechanism."""
        import websockets
        import json
        
        try:
            async with websockets.connect(
                "ws://localhost:8000/api/traders/ws/alerts",
                open_timeout=5.0,
            ) as ws:
                # Receive welcome
                await asyncio.wait_for(ws.recv(), timeout=5.0)
                
                # Send ping
                await ws.send("ping")
                
                # Should receive pong
                response = await asyncio.wait_for(ws.recv(), timeout=5.0)
                data = json.loads(response)
                
                if data.get("type") == "pong":
                    return {
                        "passed": True,
                        "message": "Ping/pong working correctly",
                    }
                else:
                    return {
                        "passed": False,
                        "message": f"Expected pong, got: {data.get('type')}",
                    }
                    
        except Exception as e:
            return {
                "passed": False,
                "message": f"Ping/pong test failed: {e}",
            }
    
    # ==================== RUN ALL TESTS ====================
    
    async def run_all(self, test_filter: Optional[str] = None):
        """Run all tests or filtered subset."""
        
        print("\n" + "=" * 60)
        print("🔬 TRADER DETECTION END-TO-END TEST SUITE")
        print("=" * 60 + "\n")
        
        # Setup
        if not await self.setup():
            print("\n❌ Setup failed, cannot continue tests\n")
            return False
        
        # Define test groups
        test_groups = {
            "database": [
                ("Database Tables Exist", self.test_database_tables),
                ("Database Has Data", self.test_database_data),
                ("Trader Profiles Schema", self.test_trader_profiles_schema),
            ],
            "resolver": [
                ("TokenResolver Init", self.test_token_resolver_init),
                ("TokenResolver Lookup", self.test_token_resolver_lookup),
                ("TokenResolver Batch", self.test_token_resolver_batch),
            ],
            "alerter": [
                ("FreshWalletAlerter Init", self.test_alerter_init),
                ("Alert Evaluation", self.test_alerter_evaluation),
                ("Alert Threshold", self.test_alerter_threshold),
            ],
            "detector": [
                ("NewTraderDetector Init", self.test_detector_init),
                ("Process Mock Trade", self.test_detector_process_trade),
            ],
            "api": [
                ("API /detection/status", self.test_api_detection_status),
                ("API /profiles", self.test_api_profiles_endpoint),
                ("API /fresh-wallets", self.test_api_fresh_wallets),
            ],
            "websocket": [
                ("WebSocket Connection", self.test_websocket_connection),
                ("WebSocket Ping/Pong", self.test_websocket_ping_pong),
            ],
        }
        
        # Run tests
        for group_name, tests in test_groups.items():
            if test_filter and test_filter != group_name:
                continue
            
            print(f"\n📦 {group_name.upper()} TESTS")
            print("-" * 40)
            
            for test_name, test_func in tests:
                await self.run_test(test_name, test_func)
        
        # Summary
        await self.teardown()
        
        passed = sum(1 for r in self.results if r.passed)
        failed = sum(1 for r in self.results if not r.passed)
        total_time = sum(r.duration_ms for r in self.results)
        
        print("\n" + "=" * 60)
        print("📊 TEST SUMMARY")
        print("=" * 60)
        print(f"   Total:  {len(self.results)} tests")
        print(f"   Passed: {passed} ✅")
        print(f"   Failed: {failed} ❌")
        print(f"   Time:   {total_time:.0f}ms")
        print("=" * 60 + "\n")
        
        if failed > 0:
            print("Failed tests:")
            for r in self.results:
                if not r.passed:
                    print(f"   ❌ {r.name}: {r.message}")
            print()
        
        return failed == 0


async def main():
    parser = argparse.ArgumentParser(description="Trader Detection E2E Tests")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")
    parser.add_argument("--test", type=str, help="Run specific test group (database, resolver, alerter, detector, api, websocket)")
    args = parser.parse_args()
    
    runner = TestRunner(verbose=args.verbose)
    success = await runner.run_all(test_filter=args.test)
    
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    asyncio.run(main())
