#!/usr/bin/env python3
"""
Test Polymarket /markets endpoint for resolution data.

Based on API docs: https://docs.polymarket.com/developers/gamma-markets-api/get-markets
"""

import json
import requests
from typing import Dict, Any

def test_markets_endpoint():
    """Test /markets endpoint with various filters."""
    
    base_url = "https://gamma-api.polymarket.com"
    
    print("=" * 80)
    print("TESTING POLYMARKET /MARKETS ENDPOINT FOR RESOLUTIONS")
    print("=" * 80)
    
    results = {
        "tests": [],
        "total_markets_found": 0,
        "markets_with_resolution_data": 0,
        "resolution_fields_found": set()
    }
    
    # Test 1: Query closed markets directly
    print("\n1️⃣  TEST 1: Query /markets with closed=true")
    print("-" * 80)
    
    try:
        response = requests.get(
            f"{base_url}/markets",
            params={"closed": "true", "limit": 20},
            timeout=10
        )
        
        print(f"Status: {response.status_code}")
        
        if response.status_code == 200:
            markets = response.json()
            results["total_markets_found"] += len(markets)
            
            print(f"Markets returned: {len(markets)}")
            
            # Analyze first few markets for resolution fields
            for i, market in enumerate(markets[:5]):
                print(f"\n  Market #{i+1}: {market.get('question', 'Unknown')[:60]}...")
                
                # Check all resolution-related fields
                resolution_fields = {
                    'resolvedBy': market.get('resolvedBy'),
                    'umaResolutionStatus': market.get('umaResolutionStatus'),
                    'closed': market.get('closed'),
                    'closedTime': market.get('closedTime'),
                    'automaticallyResolved': market.get('automaticallyResolved'),
                    'outcomes': market.get('outcomes'),
                    'outcomePrices': market.get('outcomePrices'),
                }
                
                has_resolution_data = False
                for field, value in resolution_fields.items():
                    if value is not None and value != '':
                        print(f"    ✓ {field}: {str(value)[:60]}")
                        results["resolution_fields_found"].add(field)
                        has_resolution_data = True
                
                if has_resolution_data:
                    results["markets_with_resolution_data"] += 1
                    
                    # Try to identify winner from outcomePrices
                    outcomes_str = market.get('outcomes')
                    prices_str = market.get('outcomePrices')
                    
                    if outcomes_str and prices_str:
                        try:
                            outcomes = json.loads(outcomes_str) if isinstance(outcomes_str, str) else outcomes_str
                            prices = json.loads(prices_str) if isinstance(prices_str, str) else prices_str
                            
                            if isinstance(outcomes, list) and isinstance(prices, list):
                                for outcome, price in zip(outcomes, prices):
                                    price_val = float(price) if isinstance(price, str) else price
                                    if price_val >= 0.99:  # Winner
                                        print(f"    🎯 WINNER: {outcome} (price={price_val})")
                        except Exception as e:
                            print(f"    ⚠️  Could not parse outcomes: {e}")
            
            results["tests"].append({
                "name": "closed=true",
                "status": "success",
                "markets_found": len(markets)
            })
        else:
            print(f"❌ Error: {response.status_code}")
            results["tests"].append({
                "name": "closed=true",
                "status": "error",
                "error": response.status_code
            })
    
    except Exception as e:
        print(f"❌ Exception: {e}")
        results["tests"].append({
            "name": "closed=true",
            "status": "exception",
            "error": str(e)
        })
    
    # Test 2: Query with UMA resolution status filter
    print("\n\n2️⃣  TEST 2: Query with uma_resolution_status filter")
    print("-" * 80)
    
    for uma_status in ['Resolved', 'Finalized', 'Settled']:
        try:
            response = requests.get(
                f"{base_url}/markets",
                params={"uma_resolution_status": uma_status, "limit": 10},
                timeout=10
            )
            
            if response.status_code == 200:
                markets = response.json()
                print(f"  {uma_status}: {len(markets)} markets")
                
                if len(markets) > 0:
                    results["total_markets_found"] += len(markets)
                    results["tests"].append({
                        "name": f"uma_resolution_status={uma_status}",
                        "status": "success",
                        "markets_found": len(markets)
                    })
                    
                    # Show first market
                    market = markets[0]
                    print(f"    Sample: {market.get('question', 'Unknown')[:60]}...")
                    print(f"    resolvedBy: {market.get('resolvedBy')}")
                    print(f"    umaResolutionStatus: {market.get('umaResolutionStatus')}")
        
        except Exception as e:
            print(f"  {uma_status}: Error - {e}")
    
    # Test 3: Query archived markets
    print("\n\n3️⃣  TEST 3: Query archived markets")
    print("-" * 80)
    
    try:
        response = requests.get(
            f"{base_url}/markets",
            params={"archived": "true", "limit": 10},
            timeout=10
        )
        
        if response.status_code == 200:
            markets = response.json()
            print(f"Archived markets: {len(markets)}")
            
            results["tests"].append({
                "name": "archived=true",
                "status": "success",
                "markets_found": len(markets)
            })
    
    except Exception as e:
        print(f"Error: {e}")
    
    # Summary
    print("\n\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"Total markets found: {results['total_markets_found']}")
    print(f"Markets with resolution data: {results['markets_with_resolution_data']}")
    print(f"\nResolution fields found: {', '.join(sorted(results['resolution_fields_found']))}")
    
    print("\n📊 Test Results:")
    for test in results["tests"]:
        status_icon = "✅" if test["status"] == "success" else "❌"
        print(f"  {status_icon} {test['name']}: {test.get('markets_found', 'N/A')} markets")
    
    print("\n" + "=" * 80)
    
    # Recommendation
    if results["markets_with_resolution_data"] > 0:
        print("\n🎉 SUCCESS! Found markets with resolution data!")
        print(f"   {results['markets_with_resolution_data']} markets have resolution fields")
        print("\n✅ Next Step: Update backfill script to use /markets endpoint")
        print("   Can extract winner from outcomePrices field")
    else:
        print("\n⚠️  No resolution data found in /markets endpoint either")
        print("   Recommendation: Use price movement validation instead")
    
    print()
    
    return results


if __name__ == "__main__":
    test_markets_endpoint()
