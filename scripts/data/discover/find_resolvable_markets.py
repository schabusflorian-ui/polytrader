#!/usr/bin/env python3
"""
Find which markets in our database have resolution data available via API.
"""

import json
import requests
import psycopg2
from datetime import datetime

# Database connection
DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'database': 'polytrader',
    'user': 'polytrader',
    'password': 'polytrader123'
}

def find_resolvable_markets():
    """Check which of our DB markets are closed/resolved in the API."""
    
    print("=" * 80)
    print("FINDING RESOLVABLE MARKETS IN OUR DATABASE")
    print("=" * 80)
    
    # Connect to database
    print("\n1️⃣  Connecting to database...")
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        cur = conn.cursor()
        print("✅ Connected")
    except Exception as e:
        print(f"❌ Failed: {e}")
        return
    
    # Get all market IDs from our database
    print("\n2️⃣  Fetching market IDs from database...")
    cur.execute("SELECT id FROM markets LIMIT 100")  # Test with first 100
    db_market_ids = [row[0] for row in cur.fetchall()]
    print(f"✅ Got {len(db_market_ids)} market IDs")
    
    # Fetch closed markets from API
    print("\n3️⃣  Fetching closed markets from API...")
    try:
        response = requests.get(
            "https://gamma-api.polymarket.com/markets",
            params={"closed": "true", "limit": 1000},  # Get more to increase match chances
            timeout=30
        )
        
        if response.status_code != 200:
            print(f"❌ API Error: {response.status_code}")
            cur.close()
            conn.close()
            return
        
        api_markets = response.json()
        print(f"✅ Got {len(api_markets)} closed markets from API")
        
    except Exception as e:
        print(f"❌ Failed: {e}")
        cur.close()
        conn.close()
        return
    
    # Build lookup of API market IDs
    api_market_ids = {str(m.get('id')) for m in api_markets}
    print(f"   API market ID range: {min(api_market_ids) if api_market_ids else 'N/A'} - {max(api_market_ids) if api_market_ids else 'N/A'}")
    
    # Check for matches
    print("\n4️⃣  Finding matches...")
    matches = []
    
    for market_id in db_market_ids:
        if market_id in api_market_ids:
            matches.append(market_id)
    
    print(f"✅ Found {len(matches)} matches!")
    
    if matches:
        print("\n📋 Matched Markets:")
        for market_id in matches[:10]:  # Show first 10
            # Get market details from DB
            cur.execute("SELECT question FROM markets WHERE id = %s", (market_id,))
            question = cur.fetchone()[0]
            
            # Get resolution from API
            api_market = next((m for m in api_markets if str(m.get('id')) == market_id), None)
            if api_market:
                outcomes = api_market.get('outcomes')
                prices = api_market.get('outcomePrices')
                
                if outcomes and prices:
                    try:
                        outcomes_list = json.loads(outcomes) if isinstance(outcomes, str) else outcomes
                        prices_list = json.loads(prices) if isinstance(prices, str) else prices
                        
                        winner = None
                        for outcome, price in zip(outcomes_list, prices_list):
                            price_val = float(price) if isinstance(price, str) else price
                            if price_val >= 0.99:
                                winner = outcome
                                break
                        
                        print(f"  • {market_id}: {question[:60]}...")
                        if winner:
                            print(f"    Winner: {winner}")
                        else:
                            print(f"    No clear winner (prices: {prices_list})")
                    except:
                        print(f"  • {market_id}: {question[:60]}... (parse error)")
    else:
        print("\n⚠️  NO MATCHES FOUND")
        print("\nThis means our database contains different markets than the closed")
        print("markets available in the API. Our markets are likely still active.")
        
        # Check a few DB markets directly via API
        print("\n5️⃣  Checking status of our markets via API...")
        for market_id in db_market_ids[:5]:
            try:
                response = requests.get(
                    f"https://gamma-api.polymarket.com/markets/{market_id}",
                    timeout=5
                )
                if response.status_code == 200:
                    market = response.json()
                    closed = market.get('closed', False)
                    status_icon = "🔴" if closed else "🟢"
                    print(f"  {status_icon} Market {market_id}: {'CLOSED' if closed else 'ACTIVE'}")
                else:
                    print(f"  ⚠️  Market {market_id}: API returned {response.status_code}")
            except:
                pass
    
    # Summary
    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"Database Markets Checked: {len(db_market_ids)}")
    print(f"API Closed Markets:       {len(api_markets)}")
    print(f"✅ Resolvable Matches:    {len(matches)}")
    
    if len(matches) > 0:
        print(f"\n🎉 Can backfill {len(matches)} markets!")
        print("   Run: python scripts/backfill_market_resolutions.py")
    else:
        print("\n⚠️  Current recommendation:")
        print("   - Our markets are still active (not resolved yet)")
        print("   - Use price movement validation for now")
        print("   - Revisit resolution backfill when markets close")
    
    print("=" * 80)
    
    cur.close()
    conn.close()

if __name__ == "__main__":
    find_resolvable_markets()
