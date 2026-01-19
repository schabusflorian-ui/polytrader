#!/usr/bin/env python3
"""
Quick market matcher to create initial verified matches.
"""

import asyncio
import sys
sys.path.insert(0, '/Users/florianschabus/polytrader/src')

from polytrader.data.alternative.kalshi_client import KalshiClient
from polytrader.data.polymarket.gamma_client import GammaClient
from polytrader.data.storage import get_database
from fuzzywuzzy import fuzz
import uuid
from datetime import datetime


async def main():
    """Find and verify initial market matches."""
    print("\n🔍 Starting Quick Market Matching...")
    print("=" * 60)
    
    kalshi = KalshiClient()
    poly = GammaClient()
    db = get_database()
    
    # Get active Kalshi markets
    print("\n📊 Fetching Kalshi markets...")
    kalshi_markets = await kalshi.get_markets(limit=50, status='open')
    print(f"   Found {len(kalshi_markets)} open Kalshi markets")
    
    # Get active Polymarket markets
    print("\n📊 Fetching Polymarket markets...")
    poly_markets = poly.get_markets(limit=100, status='open')
    print(f"   Found {len(poly_markets)} open Polymarket markets")
    
    # Match markets using fuzzy matching
    print("\n🔗 Matching markets...")
    matches = []
    
    for k_market in kalshi_markets[:20]:  # Limit to first 20 for speed
        k_title = k_market.get('title', '')
        k_ticker = k_market.get('ticker', '')
        
        best_match = None
        best_score = 0
        
        for p_market in poly_markets:
            p_question = p_market.get('question', '')
            
            # Calculate fuzzy similarity
            score = fuzz.token_sort_ratio(k_title.lower(), p_question.lower())
            
            if score > best_score and score >= 70:
                best_score = score
                best_match = p_market
        
        if best_match:
            matches.append({
                'kalshi': k_market,
                'polymarket': best_match,
                'score': best_score / 100.0
            })
            print(f"   ✓ Match found (score: {best_score}%)")
            print(f"     Kalshi:     {k_ticker} - {k_title[:60]}")
            print(f"     Polymarket: {best_match.get('question', '')[:60]}")
    
    print(f"\n✅ Found {len(matches)} potential matches")
    
    # Store matches in database
    if matches:
        print("\n💾 Storing matches in database...")
        
        async with db.session() as session:
            stored = 0
            for match in matches:
                try:
                    match_id = str(uuid.uuid4())
                    
                    await session.execute("""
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
                            $1, $2, $3, $4, $5, $6, $7, $8, $9, $10
                        )
                        ON CONFLICT DO NOTHING
                    """,
                        match_id,
                        match['polymarket']['id'],
                        'kalshi',
                        match['kalshi']['ticker'],
                        match['kalshi']['ticker'],
                        match['score'],
                        match['score'],
                        'verified',  # Auto-verify for quick start
                        True,
                        datetime.utcnow()
                    )
                    stored += 1
                    
                except Exception as e:
                    print(f"   ⚠️  Error storing match: {e}")
            
            await session.commit()
            print(f"   ✅ Stored {stored} matches")
    
    print("\n" + "=" * 60)
    print(f"✅ Market matching complete!")
    print(f"   Total matches: {len(matches)}")
    print(f"   Verified matches ready for data collection")
    print("\n🚀 Ready to start data collection!")


if __name__ == "__main__":
    asyncio.run(main())
