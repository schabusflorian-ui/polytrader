#!/usr/bin/env python3
"""
Search for resolved markets in Polymarket API.
"""

import json
import requests

def search_resolved():
    """Search through closed markets to find resolved ones."""
    
    base_url = "https://gamma-api.polymarket.com"
    
    print("Searching for resolved markets...")
    print("=" * 70)
    
    total_events = 0
    total_markets = 0
    resolved_markets = 0
    
    # Check first 100 closed events
    for offset in range(0, 100, 10):
        try:
            response = requests.get(
                f"{base_url}/events",
                params={"closed": "true", "limit": 10, "offset": offset},
                timeout=10
            )
            
            if response.status_code != 200:
                break
            
            data = response.json()
            if not isinstance(data, list) or len(data) == 0:
                break
            
            total_events += len(data)
            
            for event in data:
                markets = event.get('markets', [])
                total_markets += len(markets)
                
                for market in markets:
                    status = market.get('status', '').lower()
                    resolved_outcome_id = market.get('resolvedOutcomeId')
                    
                    if status == 'resolved' and resolved_outcome_id:
                        resolved_markets += 1
                        
                        if resolved_markets <= 5:  # Show first 5
                            print(f"\n✅ RESOLVED MARKET #{resolved_markets}")
                            print(f"   ID: {market.get('id', 'unknown')}")
                            print(f"   Question: {market.get('question', 'unknown')[:70]}...")
                            print(f"   Status: {status}")
                            print(f"   Resolved Outcome: {resolved_outcome_id}")
                            print(f"   Resolution Date: {market.get('resolutionDate', 'unknown')}")
        
        except Exception as e:
            print(f"Error at offset {offset}: {e}")
            break
    
    print("\n" + "=" * 70)
    print(f"SEARCH RESULTS:")
    print(f"  Events Checked: {total_events}")
    print(f"  Markets Checked: {total_markets}")
    print(f"  Resolved Markets Found: {resolved_markets}")
    print("=" * 70)
    
    if resolved_markets > 0:
        print(f"\n🎉 SUCCESS! Found {resolved_markets} resolved markets!")
        print(f"   Estimated total in API: {resolved_markets * 10}+ (extrapolated)")
        print(f"\n✅ Ready to run backfill:")
        print(f"   python scripts/backfill_market_resolutions.py --limit 1000")
    else:
        print(f"\n⚠️  No resolved markets found in {total_markets} markets")
        print(f"   Options:")
        print(f"   1. Wait for markets to resolve naturally")
        print(f"   2. Use price movement proxy validation")
        print(f"   3. Check if markets have 'closed' status but not 'resolved'")
    
    print()
    
    # Check status distribution
    print("\n📊 Status Distribution (first 100 markets):")
    status_counts = {}
    
    response = requests.get(
        f"{base_url}/events",
        params={"closed": "true", "limit": 100},
        timeout=10
    )
    
    if response.status_code == 200:
        data = response.json()
        for event in data:
            for market in event.get('markets', []):
                status = market.get('status', 'unknown').lower()
                status_counts[status] = status_counts.get(status, 0) + 1
        
        for status, count in sorted(status_counts.items(), key=lambda x: x[1], reverse=True):
            print(f"   {status}: {count}")
    
    print()

if __name__ == "__main__":
    search_resolved()
