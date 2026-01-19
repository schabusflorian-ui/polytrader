#!/usr/bin/env python3
"""
Quick test to check if Gamma API returns resolved markets.
"""

import json
import requests

def test_api():
    """Test Gamma API for closed/resolved markets."""
    
    base_url = "https://gamma-api.polymarket.com"
    
    print("Testing Polymarket Gamma API for resolved markets...")
    print("=" * 70)
    
    # Test 1: Query for closed markets
    print("\n1. Querying for closed markets...")
    try:
        response = requests.get(
            f"{base_url}/events",
            params={"closed": "true", "limit": 10},
            timeout=10
        )
        
        print(f"   Status Code: {response.status_code}")
        
        if response.status_code == 200:
            data = response.json()
            if isinstance(data, list):
                print(f"   ✅ Returned {len(data)} events")
                
                # Check for resolved markets
                resolved_count = 0
                for event in data[:3]:  # Check first 3
                    markets = event.get('markets', [])
                    for market in markets:
                        status = market.get('status', '')
                        if status == 'resolved':
                            resolved_count += 1
                            print(f"\n   🎯 FOUND RESOLVED MARKET:")
                            print(f"      ID: {market.get('id', 'unknown')}")
                            print(f"      Question: {market.get('question', 'unknown')[:60]}...")
                            print(f"      Resolved Outcome: {market.get('resolvedOutcomeId', 'unknown')}")
                
                if resolved_count > 0:
                    print(f"\n   ✅ SUCCESS: Found {resolved_count} resolved markets in first 3 events!")
                    print(f"   📊 Estimated total: {resolved_count * (len(data) / 3):.0f}+ resolved markets")
                else:
                    print(f"\n   ⚠️  No resolved markets found in first 3 events")
                    print(f"      (But API returned {len(data)} events total)")
            else:
                print(f"   Unexpected format: {type(data)}")
        else:
            print(f"   ❌ API Error: {response.status_code}")
            print(f"   Response: {response.text[:200]}")
    
    except Exception as e:
        print(f"   ❌ Error: {e}")
    
    # Test 2: Try alternative query
    print("\n2. Querying with active=false...")
    try:
        response = requests.get(
            f"{base_url}/events",
            params={"active": "false", "limit": 10},
            timeout=10
        )
        
        print(f"   Status Code: {response.status_code}")
        
        if response.status_code == 200:
            data = response.json()
            if isinstance(data, list):
                print(f"   ✅ Returned {len(data)} events")
            else:
                print(f"   Unexpected format: {type(data)}")
    
    except Exception as e:
        print(f"   ❌ Error: {e}")
    
    print("\n" + "=" * 70)
    print("\n💡 Next Steps:")
    print("   If resolved markets found: Run full backfill")
    print("   If no resolved markets: Use price movement proxy or wait for resolutions")
    print()

if __name__ == "__main__":
    test_api()
