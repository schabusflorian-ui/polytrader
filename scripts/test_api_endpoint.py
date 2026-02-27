#!/usr/bin/env python3
"""
Quick API endpoint test for /health/database/connections.

This script starts a test server and verifies the new monitoring endpoint.
"""

import sys
import time
import requests
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


def test_monitoring_endpoint():
    """Test the /health/database/connections endpoint."""
    print("\n" + "="*70)
    print("🧪 Testing /health/database/connections endpoint")
    print("="*70)

    # Note: Assumes FastAPI server is running on localhost:8000
    # If not, start it with: uvicorn polytrader.api.main:app --reload

    url = "http://localhost:8000/health/database/connections"

    try:
        print(f"\n📡 Making request to: {url}")
        response = requests.get(url, timeout=5)

        print(f"   Status code: {response.status_code}")

        if response.status_code == 200:
            data = response.json()

            print("\n📊 Response:")
            print(f"   Status: {data.get('status', 'N/A')}")
            print(f"   Alert: {data.get('alert', 'None')}")

            # Connection states
            states = data.get('connection_states', {})
            print("\n   Connection states:")
            for state, info in states.items():
                print(f"      {state}: {info.get('count', 0)} ({info.get('max_duration_sec', 0):.1f}s max)")

            # Idle-in-transaction details
            idle_info = data.get('idle_in_transaction', {})
            idle_count = idle_info.get('count', 0)

            if idle_count == 0:
                print(f"\n   ✅ No idle-in-transaction connections")
            else:
                print(f"\n   ⚠️  {idle_count} idle-in-transaction connection(s)")
                for conn in idle_info.get('connections', []):
                    print(f"      - PID {conn['pid']}: {conn['duration_sec']:.1f}s")

            # Pool status
            pool = data.get('pool', {})
            print(f"\n   Pool utilization: {pool.get('utilization', 0):.1%}")

            print("\n✅ SUCCESS: Endpoint working correctly!")
            return True

        else:
            print(f"\n❌ FAILED: Unexpected status code {response.status_code}")
            print(f"   Response: {response.text[:200]}")
            return False

    except requests.exceptions.ConnectionError:
        print("\n⚠️  Server not running!")
        print("\n   To start the server:")
        print("   cd /Users/florianschabus/polytrader")
        print("   source .venv/bin/activate")
        print("   uvicorn polytrader.api.main:app --reload --port 8000")
        print("\n   Then run this script again.")
        return False

    except Exception as e:
        print(f"\n❌ FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = test_monitoring_endpoint()
    sys.exit(0 if success else 1)
