#!/usr/bin/env python3
"""
Bootstrap: Fetch Polymarket markets and create test matches.
"""

import sys
import os
import psycopg2
import re

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))

from polytrader.data.polymarket.gamma_client import GammaClient


def main():
    """Fetch and store Polymarket markets, create test matches."""
    print("\n🚀 Bootstrapping Markets for Data Collection...")
    print("=" * 60)
    
    # Get database URL
    db_url = os.getenv('DATABASE_URL')
    if not db_url:
        print("ERROR: DATABASE_URL not set")
        return
    
    # Parse database URL
    match = re.match(r'postgresql://([^:]+):([^@]+)@([^:]+):(\d+)/(.+)', db_url)
    if not match:
        print("ERROR: Invalid DATABASE_URL format")
        return
    
    user, password, host, port, dbname = match.groups()
    
    # Connect
    print("\n📊 Connecting to database...")
    conn = psycopg2.connect(
        host=host,
        port=port,
        dbname=dbname,
        user=user,
        password=password
    )
    cur = conn.cursor()
    
    # Fetch Polymarket markets
    print("\n📊 Fetching Polymarket markets...")
    poly = GammaClient()
    markets = poly.get_markets(limit=50, status='open')
    print(f"   Found {len(markets)} markets")
    
    # Insert markets
    print("\n💾 Storing markets in database...")
    stored = 0
    
    for market in markets:
        try:
            market_id = market.get('id')
            question = market.get('question', '')[:500]  # Limit length
            
            if not market_id:
                continue
            
            cur.execute("""
                INSERT INTO markets (
                    id,
                    question,
                    status,
                    created_at
                ) VALUES (%s, %s, %s, NOW())
                ON CONFLICT (id) DO NOTHING
            """, (market_id, question, 'active'))
            
            stored += 1
            
            if stored % 10 == 0:
                print(f"   Stored {stored} markets...")
                
        except Exception as e:
            print(f"   ⚠️  Error storing market: {e}")
    
    conn.commit()
    print(f"   ✅ Stored {stored} markets")
    
    # Create test matches (no Kalshi, just placeholders)
    print("\n🔗 Creating placeholder cross-platform matches...")
    cur.execute("SELECT id, question FROM markets LIMIT 20")
    market_rows = cur.fetchall()
    
    matches_created = 0
    for market_id, question in market_rows:
        try:
            # Create a placeholder "Kalshi" match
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
                    %s,
                    'kalshi',
                    %s,
                    %s,
                    0.75,
                    0.75,
                    'verified',
                    true,
                    NOW()
                )
                ON CONFLICT DO NOTHING
            """, (market_id, f"PLACEHOLDER-{matches_created}", f"PH-{matches_created}"))
            
            matches_created += 1
            print(f"   ✓ Match {matches_created}: {question[:60]}")
            
        except Exception as e:
            print(f"   ⚠️  Error creating match: {e}")
    
    conn.commit()
    cur.close()
    conn.close()
    
    print(f"\n✅ Bootstrap complete!")
    print(f"   Markets stored: {stored}")
    print(f"   Matches created: {matches_created}")
    print("\n🚀 Ready to start data collection!")
    print("   Note: Kalshi prices will be unavailable (placeholder matches)")
    print("   Can collect Polymarket data and test the system")
    print("\n" + "=" * 60)


if __name__ == "__main__":
    main()
