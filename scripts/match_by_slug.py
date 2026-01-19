#!/usr/bin/env python3
"""
Match our database markets to API closed markets using slug field.
"""

import json
import requests
import psycopg2

# Database connection
DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'database': 'polytrader',
    'user': 'polytrader',
    'password': 'polytrader123'
}

def match_by_slug():
    """Match DB markets to API resolved markets using slug."""
    
    print("=" * 80)
    print("MATCHING MARKETS BY SLUG")
    print("=" * 80)
    
    # Connect to database
    print("\n1️⃣  Connecting to database...")
    conn = psycopg2.connect(**DB_CONFIG)
    cur = conn.cursor()
    print("✅ Connected")
    
    # Get all market slugs from database
    print("\n2️⃣  Fetching market slugs from database...")
    cur.execute("SELECT id, slug, question FROM markets WHERE slug IS NOT NULL LIMIT 1000")
    db_markets = {row[1]: {'condition_id': row[0], 'question': row[2]} for row in cur.fetchall()}
    print(f"✅ Got {len(db_markets)} markets with slugs")
    
    # Fetch closed markets from API
    print("\n3️⃣  Fetching closed markets from API...")
    response = requests.get(
        "https://gamma-api.polymarket.com/markets",
        params={"closed": "true", "limit": 1000},
        timeout=30
    )
    
    api_markets = response.json()
    print(f"✅ Got {len(api_markets)} closed markets")
    
    # Build API slug lookup
    api_by_slug = {}
    for market in api_markets:
        slug = market.get('slug')
        if slug:
            api_by_slug[slug] = market
    
    print(f"   {len(api_by_slug)} have slugs")
    
    # Find matches
    print("\n4️⃣  Finding slug matches...")
    matches = []
    
    for slug, db_data in db_markets.items():
        if slug in api_by_slug:
            api_market = api_by_slug[slug]
            
            # Check if it has resolution data
            outcomes = api_market.get('outcomes')
            prices = api_market.get('outcomePrices')
            
            if outcomes and prices:
                try:
                    outcomes_list = json.loads(outcomes) if isinstance(outcomes, str) else outcomes
                    prices_list = json.loads(prices) if isinstance(prices, str) else prices
                    
                    winner = None
                    winner_price = 0.0
                    
                    for outcome, price in zip(outcomes_list, prices_list):
                        price_val = float(price) if isinstance(price, str) else price
                        if price_val >= 0.99:
                            winner = outcome
                            winner_price = price_val
                            break
                    
                    if winner:
                        matches.append({
                            'slug': slug,
                            'condition_id': db_data['condition_id'],
                            'question': db_data['question'],
                            'winner': winner,
                            'winner_price': winner_price,
                            'api_market_id': api_market.get('id'),
                            'closed_time': api_market.get('closedTime')
                        })
                except:
                    pass
    
    print(f"✅ Found {len(matches)} resolvable matches!")
    
    # Display matches
    if matches:
        print("\n📋 RESOLVABLE MARKETS:")
        print("-" * 80)
        for i, match in enumerate(matches[:20], 1):  # Show first 20
            print(f"\n{i}. {match['question'][:65]}...")
            print(f"   Slug: {match['slug']}")
            print(f"   Condition ID: {match['condition_id'][:20]}...")
            print(f"   🎯 Winner: {match['winner']} (price={match['winner_price']:.4f})")
            print(f"   Closed: {match['closed_time']}")
        
        if len(matches) > 20:
            print(f"\n... and {len(matches) - 20} more")
    else:
        print("\n⚠️  No slug matches found")
        
        # Show sample slugs from both systems for comparison
        print("\n📝 Sample DB slugs:")
        for slug in list(db_markets.keys())[:5]:
            print(f"  - {slug}")
        
        print("\n📝 Sample API slugs:")
        for slug in list(api_by_slug.keys())[:5]:
            print(f"  - {slug}")
    
    # Summary
    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"DB Markets:           {len(db_markets)}")
    print(f"API Closed Markets:   {len(api_by_slug)}")
    print(f"✅ Resolvable Matches: {len(matches)}")
    
    if len(matches) > 0:
        print(f"\n🎉 SUCCESS! Found {len(matches)} markets ready for resolution!")
        print("\nNext: Update backfill script to match by slug")
    else:
        print("\n⚠️  No matches - our markets haven't closed yet")
        print("   Recommendation: Use price movement validation")
    
    print("=" * 80)
    
    cur.close()
    conn.close()

if __name__ == "__main__":
    match_by_slug()
