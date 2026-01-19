#!/usr/bin/env python3
"""
Test resolution extraction logic from /markets endpoint.
Standalone version without polytrader imports.
"""

import json
import requests
import psycopg2
from datetime import datetime
from decimal import Decimal

# Database connection
DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'database': 'polytrader',
    'user': 'polytrader',
    'password': 'polytrader123'
}

def test_resolution_extraction():
    """Test extracting resolution data from API and matching to DB."""
    
    print("=" * 80)
    print("TESTING RESOLUTION EXTRACTION LOGIC")
    print("=" * 80)
    
    stats = {
        "api_markets_fetched": 0,
        "markets_with_resolution": 0,
        "markets_in_db": 0,
        "winners_identified": 0,
        "winners_matched_to_db": 0,
        "ready_to_backfill": 0,
    }
    
    # Step 1: Fetch closed markets from API
    print("\n1️⃣  Fetching closed markets from API...")
    
    try:
        response = requests.get(
            "https://gamma-api.polymarket.com/markets",
            params={"closed": "true", "limit": 50},
            timeout=10
        )
        
        if response.status_code != 200:
            print(f"❌ API Error: {response.status_code}")
            return
        
        markets = response.json()
        stats["api_markets_fetched"] = len(markets)
        print(f"✅ Fetched {len(markets)} closed markets")
        
    except Exception as e:
        print(f"❌ Exception: {e}")
        return
    
    # Step 2: Connect to database
    print("\n2️⃣  Connecting to database...")
    
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        cur = conn.cursor()
        print("✅ Connected to database")
    except Exception as e:
        print(f"❌ Database connection failed: {e}")
        return
    
    # Step 3: Process each market
    print("\n3️⃣  Processing markets...")
    print("-" * 80)
    
    for i, market_data in enumerate(markets[:10]):  # Test first 10
        market_id = market_data.get('id')
        question = market_data.get('question', 'Unknown')[:60]
        
        print(f"\n[{i+1}] Market: {question}...")
        print(f"    ID: {market_id}")
        
        # Extract resolution data
        closed = market_data.get('closed')
        outcomes_data = market_data.get('outcomes')
        prices_data = market_data.get('outcomePrices')
        
        if not (closed and outcomes_data and prices_data):
            print("    ⚠️  Missing resolution data")
            continue
        
        stats["markets_with_resolution"] += 1
        
        # Parse outcomes and prices
        try:
            outcomes = json.loads(outcomes_data) if isinstance(outcomes_data, str) else outcomes_data
            prices = json.loads(prices_data) if isinstance(prices_data, str) else prices_data
        except Exception as e:
            print(f"    ⚠️  Parse error: {e}")
            continue
        
        # Find winner
        winner_name = None
        winner_price = 0.0
        
        for outcome_name, price in zip(outcomes, prices):
            try:
                price_val = float(price) if isinstance(price, str) else price
                if price_val >= 0.99:
                    winner_name = outcome_name
                    winner_price = price_val
                    break
            except:
                continue
        
        if not winner_name:
            print(f"    ⚠️  No winner identified (prices: {prices})")
            continue
        
        stats["winners_identified"] += 1
        print(f"    ✅ Winner: {winner_name} (price={winner_price:.4f})")
        
        # Check if market exists in database
        cur.execute("SELECT id FROM markets WHERE id = %s", (market_id,))
        db_market = cur.fetchone()
        
        if not db_market:
            print("    ⚠️  Market not in database")
            continue
        
        stats["markets_in_db"] += 1
        
        # Check if already resolved
        cur.execute("SELECT resolved_outcome_id FROM markets WHERE id = %s", (market_id,))
        result = cur.fetchone()
        
        if result and result[0]:
            print(f"    ⚠️  Already resolved (outcome_id: {result[0]})")
            continue
        
        # Find matching outcome in database
        cur.execute(
            "SELECT id, name FROM outcomes WHERE market_id = %s",
            (market_id,)
        )
        db_outcomes = cur.fetchall()
        
        winning_outcome_id = None
        for outcome_id, outcome_name in db_outcomes:
            if outcome_name and outcome_name.lower() == winner_name.lower():
                winning_outcome_id = outcome_id
                break
        
        if not winning_outcome_id:
            print(f"    ⚠️  Winner '{winner_name}' not found in DB outcomes: {[name for _, name in db_outcomes]}")
            continue
        
        stats["winners_matched_to_db"] += 1
        print(f"    ✅ Matched to DB outcome: {winning_outcome_id}")
        
        stats["ready_to_backfill"] += 1
        print(f"    🎯 READY TO BACKFILL")
    
    # Close database connection
    cur.close()
    conn.close()
    
    # Summary
    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"API Markets Fetched:        {stats['api_markets_fetched']}")
    print(f"Markets with Resolution:    {stats['markets_with_resolution']}")
    print(f"Winners Identified:         {stats['winners_identified']}")
    print(f"Markets in Database:        {stats['markets_in_db']}")
    print(f"Winners Matched to DB:      {stats['winners_matched_to_db']}")
    print(f"✅ Ready to Backfill:       {stats['ready_to_backfill']}")
    print("=" * 80)
    
    if stats['ready_to_backfill'] > 0:
        print(f"\n🎉 SUCCESS! {stats['ready_to_backfill']} markets ready for backfill!")
        print("\nNext: Run full backfill to populate all historical resolutions")
    else:
        print("\n⚠️  No markets ready for backfill")
        print("   Possible reasons:")
        print("   - Markets not in database yet")
        print("   - Markets already resolved")
        print("   - Outcome name mismatch")
    
    print()

if __name__ == "__main__":
    test_resolution_extraction()
