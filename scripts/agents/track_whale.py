#!/usr/bin/env python3
"""Track a specific whale trader's positions and activity."""
import asyncio
from src.polytrader.data.polymarket.subgraph_client import PolymarketSubgraphClient

async def track_whale(address: str):
    """Track a specific whale's current positions."""
    client = PolymarketSubgraphClient()
    
    print(f"\n{'='*70}")
    print(f"TRACKING WHALE: {address}")
    print(f"{'='*70}\n")
    
    # Get their positions
    positions = await client.query_whale_positions(
        min_size_usd=1000,  # $1k minimum
        limit=50
    )
    
    # Filter for this specific whale
    whale_positions = [p for p in positions if p.user.lower() == address.lower()]
    
    print(f"Found {len(whale_positions)} active positions\n")
    
    for i, pos in enumerate(whale_positions, 1):
        size_usd = float(pos.size) / 1_000_000
        print(f"{i}. Token: {pos.token_id[:16]}...")
        print(f"   Size: ${size_usd:,.2f}")
        if pos.pnl:
            pnl_usd = float(pos.pnl) / 1_000_000
            print(f"   P&L: ${pnl_usd:,.2f}")
        print()
    
    print(f"{'='*70}\n")

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python track_whale.py <wallet_address>")
        sys.exit(1)
    
    whale_address = sys.argv[1]
    asyncio.run(track_whale(whale_address))
