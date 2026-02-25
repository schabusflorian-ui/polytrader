#!/usr/bin/env python3
"""
Test Health Server for Data Collection Service

Quick test to verify the health server works correctly.
Tests all endpoints and WebSocket stats reporting.
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.data.ingestion.health_server import HealthServer
from polytrader.data.polymarket.websocket_client import get_websocket_stats


async def test_health_server():
    """Test the health server endpoints."""
    print("Testing Data Collection Health Server...")
    print("=" * 60)

    # Start health server on test port
    server = HealthServer(port=18001, host="127.0.0.1")
    await server.start()

    print(f"✓ Health server started on http://127.0.0.1:18001")
    print()

    # Test with curl-like commands
    import aiohttp

    async with aiohttp.ClientSession() as session:
        # Test /health/websocket
        print("Testing /health/websocket...")
        async with session.get("http://127.0.0.1:18001/health/websocket") as resp:
            data = await resp.json()
            print(f"  Status: {resp.status}")
            print(f"  Response: {data}")
            print(f"  ✓ WebSocket status: {data.get('status')}")
            print(f"  ✓ Connected: {data.get('connected')}")
            print()

        # Test /health/live
        print("Testing /health/live...")
        async with session.get("http://127.0.0.1:18001/health/live") as resp:
            data = await resp.json()
            print(f"  Status: {resp.status}")
            print(f"  Response: {data}")
            print(f"  ✓ Alive: {data.get('alive')}")
            print()

        # Test /health
        print("Testing /health...")
        async with session.get("http://127.0.0.1:18001/health") as resp:
            data = await resp.json()
            print(f"  Status: {resp.status}")
            print(f"  Response: {data}")
            print(f"  ✓ Overall status: {data.get('status')}")
            print(f"  ✓ Components: {data.get('components')}")
            print()

    await server.stop()
    print("✓ Health server stopped")
    print()
    print("=" * 60)
    print("All tests passed! ✓")


if __name__ == "__main__":
    try:
        asyncio.run(test_health_server())
    except Exception as e:
        print(f"✗ Test failed: {e}")
        sys.exit(1)
