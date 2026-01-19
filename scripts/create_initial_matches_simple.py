#!/usr/bin/env python3
"""
Simple script to create initial market matches without complex dependencies.
"""

import asyncio
import sys
import os
import psycopg2
from fuzzywuzzy import fuzz

sys.path.insert(0, '/Users/florianschabus/polytrader/src')

from polytrader.data.alternative.kalshi_client import KalshiClient
from polytrader.data.polymarket.gamma_client import GammaClient


async def main():
    """Create initial market matches."""
    print("\n🔍 Creating Initial Market Matches...")
    print("=" * 60)
    
    # Get database URL from environment
    db_url = os.getenv('DATABASE_URL')
    if not db_url:
        print("ERROR: DATABASE_URL not set")
        return
    
    # Parse database URL for psycopg2
    # Format: postgresql://user:pass@host:port/db
    import re
    match = re.match(r'postgresql://([^:]+):([^@]+)@([^:]+):(\d+)/(.+)', db_url)
    if not match:
        print("ERROR: Invalid DATABASE_URL format")
        return
    
    user, password, host, port, dbname = match.groups()
    
    # Connect to database
    print("\n📊 Connecting to database...")
    conn = psycopg2.connect(
        host=host,
        port=port,
        dbname=dbname,
        user=user,
        password=password
    )
    cur = conn.cursor()
    
    # Fetch Kalshi markets
    print("\n📊 Fetching Kalshi markets...")
    kalshi = KalshiClient()
    kalshi_markets = await kalshi.get_markets(limit=30, status='open')
    print(f"   Found {len(kalshi_markets)} Kalshi markets")
    
    # Fetch Polymarket markets
    print("\n📊 Fetching Polymarket markets...")
    poly = GammaClient()
    poly_markets = poly.get_markets(limit=100, status='open')
    print(f"   Found {len(poly_markets)} Polymarket markets")
    
    # Match markets
    print("\n🔗 Matching markets...")
    matches_created = 0
    
    for k_market in kalshi_markets[:15]:  # Limit to first 15
        k_title = k_market.get('title', '')
        k_ticker = k_market.get('ticker', '')
        
        if not k_title or not k_ticker:
            continue
        
        best_match = None
        best_score = 0
        
        for p_market in poly_markets:
            p_question = p_market.get('question', '')
            p_id = p_market.get('id', '')
            
            if not p_question or not p_id:
                continue
            
            # Calculate fuzzy similarity
            score = fuzz.token_sort_ratio(k_title.lower(), p_question.lower())
            
            if score > best_score and score >= 65:  # Lower threshold
                best_score = score
                best_match = p_market
        
        if best_match and best_score >= 65:
            try:
                # Insert match
                cur.execute("""
                    INSERT INTO cross_platform_markets (
                        id,
                        polymarket_market_id,
                        platform,
                        platform_market_id,
                        platform_ticker,
                        fuzzy_score,
                        ensemble_score,
                        verification_status,
                        is_active,
                        created_at
                    ) VALUES (
                        gen_random_uuid(),
                        %s, %s, %s, %s, %s, %s, %s, %s, NOW()
                    )
                    ON CONFLICT DO NOTHING
                """, (
                    best_match['id'],
                    'kalshi',
                    k_ticker,
                    k_ticker,
                    best_score / 100.0,
                    best_score / 100.0,
                    'verified',
                    True
                ))
                
                matches_created += 1
                print(f"   ✓ Match {matches_created} (score: {best_score}%)")
                print(f"     Kalshi:     {k_ticker[:50]}")
                print(f"     Polymarket: {best_match['question'][:50]}")
                
            except Exception as e:
                print(f"   ⚠️  Error creating match: {e}")
    
    # Commit
    conn.commit()
    cur.close()
    conn.close()
    
    print(f"\n✅ Created {matches_created} market matches")
    print("\n" + "=" * 60)
    print("🚀 Ready to start data collection!")


if __name__ == "__main__":
    asyncio.run(main())
